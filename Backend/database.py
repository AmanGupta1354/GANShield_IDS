from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, Text
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
from config import settings
import logging

logger = logging.getLogger(__name__)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False}  # SQLite only
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, nullable=False, default=False, server_default="0")


class FlowLog(Base):
    __tablename__ = "flow_logs"
    id = Column(Integer, primary_key=True, index=True)
    # Indexed: /stats and /logs filter/sort on these for every request.
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    label = Column(String, nullable=False, index=True)
    confidence = Column(Float, nullable=False)
    is_attack = Column(Boolean, nullable=False, index=True)
    # Low-confidence attack verdict (see predictor.is_suspicious).
    is_suspicious = Column(Boolean, nullable=False, default=False, server_default="0")
    src_ip = Column(String, nullable=True)
    dst_ip = Column(String, nullable=True)
    src_port = Column(Integer, nullable=True)
    dst_port = Column(Integer, nullable=True)
    protocol = Column(String, nullable=True)
    raw_features = Column(Text, nullable=True)  # JSON string


class RequestLog(Base):
    """Application-layer visibility: one row per HTTP request that hit this
    app (see the ASGI middleware in main.py). Independent of the ML flow
    classifier — this is raw request metadata, not a prediction."""
    __tablename__ = "request_logs"
    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    method = Column(String, nullable=False)
    path = Column(String, nullable=False)
    status_code = Column(Integer, nullable=False)
    duration_ms = Column(Float, nullable=False)
    client_ip = Column(String, nullable=True)
    user_agent = Column(String, nullable=True)
    content_length = Column(Integer, nullable=True)


def trim_request_logs(db, max_rows: int) -> int:
    """Keep request_logs at or below max_rows. Successful requests
    (status < 400) go first so failed logins and other errors — the rows
    that matter forensically — are kept longest. Returns rows deleted."""
    if max_rows <= 0:
        return 0
    excess = db.query(RequestLog.id).count() - max_rows
    if excess <= 0:
        return 0
    deleted = _delete_oldest(db, RequestLog, excess, RequestLog.status_code < 400)
    if deleted < excess:
        deleted += _delete_oldest(db, RequestLog, excess - deleted)
    db.commit()
    return deleted


def trim_flow_logs(db, max_benign_rows: int, max_attack_rows: int) -> int:
    """Bound flow_logs with independent caps per verdict, oldest rows first,
    so a flood of one kind can never evict the other's history. A cap of 0
    disables that pass. Returns rows deleted."""
    deleted = 0
    for is_attack, cap in ((False, max_benign_rows), (True, max_attack_rows)):
        if cap <= 0:
            continue
        excess = db.query(FlowLog.id).filter(FlowLog.is_attack == is_attack).count() - cap
        if excess > 0:
            n = _delete_oldest(db, FlowLog, excess, FlowLog.is_attack == is_attack)
            deleted += n
            if is_attack and n:
                # Attack captures stay archived in attack_log/; record the eviction.
                logger.warning("retention: evicted %d oldest attack flow rows (cap %d)", n, cap)
    if deleted:
        db.commit()
    return deleted


def _delete_oldest(db, model, n: int, *criteria) -> int:
    ids = db.query(model.id).filter(*criteria).order_by(model.id).limit(n).subquery()
    return db.query(model).filter(model.id.in_(ids.select())).delete(synchronize_session=False)


def init_db():
    Base.metadata.create_all(bind=engine)
    _add_missing_columns()
    _ensure_admin()


def _add_missing_columns():
    """create_all() never alters existing tables, so add columns introduced
    after a database was first created (SQLite ADD COLUMN is cheap)."""
    added = {
        "flow_logs": {"is_suspicious": "BOOLEAN NOT NULL DEFAULT 0"},
        "users": {"is_admin": "BOOLEAN NOT NULL DEFAULT 0"},
    }
    with engine.begin() as conn:
        for table, columns in added.items():
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            for name, ddl in columns.items():
                if name not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def _ensure_admin():
    """Databases created before the admin role existed have no admin; make
    the oldest account the admin so someone can still control capture."""
    db = SessionLocal()
    try:
        if db.query(User).filter(User.is_admin == True).first() is None:  # noqa: E712
            oldest = db.query(User).order_by(User.id).first()
            if oldest is not None:
                oldest.is_admin = True
                db.commit()
                logger.warning("No admin account found; promoted %s to admin", oldest.email)
    finally:
        db.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()