import threading
import time
from collections import deque
from datetime import datetime, timedelta
from typing import Optional
import jwt
from jwt import PyJWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from database import get_db, User
from models import TokenData
from config import settings

# FIXED: explicitly use bcrypt backend; passlib 1.7.4 + bcrypt==3.2.2 are compatible
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def hash_password(password: str) -> str:
    # FIXED: bcrypt hard limit is 72 bytes — truncate explicitly to avoid
    # silent truncation and future version breakage
    password_bytes = password.encode("utf-8")[:72]
    return pwd_context.hash(password_bytes.decode("utf-8", errors="ignore"))


def verify_password(plain: str, hashed: str) -> bool:
    # FIXED: apply same truncation so verify matches hash
    plain_bytes = plain.encode("utf-8")[:72]
    return pwd_context.verify(plain_bytes.decode("utf-8", errors="ignore"), hashed)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email).first()


def authenticate_user(db: Session, email: str, password: str) -> Optional[User]:
    user = get_user_by_email(db, email)
    if not user or not verify_password(password, user.hashed_password):
        return None
    return user


def user_from_token(db: Session, token: Optional[str]) -> Optional[User]:
    """Return the user a valid, unexpired JWT belongs to, else None."""
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except PyJWTError:
        return None
    email = payload.get("sub")
    if not isinstance(email, str):
        return None
    return get_user_by_email(db, TokenData(email=email).email)


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    user = user_from_token(db, token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    """Like get_current_user, but only for accounts with the admin role."""
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an admin can do this",
        )
    return current_user


class LoginRateLimiter:
    """Counts failed logins per key (client IP) in a sliding window. In-memory,
    so it resets on restart and is per process — enough to stop a single
    client from guessing passwords at full speed."""

    MAX_KEYS = 10_000

    def __init__(self):
        self._failures = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> deque:
        q = self._failures.get(key)
        if q is None:
            return deque()
        while q and now - q[0] >= settings.LOGIN_WINDOW_S:
            q.popleft()
        if not q:
            del self._failures[key]
        return q

    def retry_after(self, key: str) -> int:
        """Seconds until key may try again, or 0 if it is not blocked."""
        if settings.LOGIN_MAX_FAILURES <= 0:
            return 0
        now = time.monotonic()
        with self._lock:
            q = self._recent(key, now)
            if len(q) < settings.LOGIN_MAX_FAILURES:
                return 0
            return max(1, int(settings.LOGIN_WINDOW_S - (now - q[0])) + 1)

    def record_failure(self, key: str):
        now = time.monotonic()
        with self._lock:
            if key not in self._failures and len(self._failures) >= self.MAX_KEYS:
                self._failures.pop(next(iter(self._failures)))
            self._failures.setdefault(key, deque()).append(now)

    def reset(self, key: str = None):
        with self._lock:
            if key is None:
                self._failures.clear()
            else:
                self._failures.pop(key, None)


login_limiter = LoginRateLimiter()
