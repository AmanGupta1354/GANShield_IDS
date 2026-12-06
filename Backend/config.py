from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path
from typing import List, Optional

BASE_DIR = Path(__file__).parent
DEFAULT_SECRET_KEY = "ganshield-super-secret-key-change-in-prod"

class Settings(BaseSettings):
    # App
    APP_NAME: str = "GANShield IDS"
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # JWT
    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours

    # Accounts. The first account to sign up becomes the admin; after that,
    # sign-up needs INVITE_CODE (if set) unless ALLOW_OPEN_REGISTRATION is on.
    # Only admins can control capture, change ports, ingest or delete flows.
    ALLOW_OPEN_REGISTRATION: bool = False
    INVITE_CODE: str = ""

    # Failed logins allowed per client IP within the window before it is
    # blocked (HTTP 429) until the oldest failure ages out.
    LOGIN_MAX_FAILURES: int = 10
    LOGIN_WINDOW_S: int = 15 * 60

    # Model paths
    MODEL_PATH: str = str(BASE_DIR / "model" / "xgb_IDS_model.json")
    ENCODER_PATH: str = str(BASE_DIR / "model" / "label_encoder.pkl")

    # Specialist model (the original CSE-CIC-IDS2018 model), consulted only
    # for classes the primary model lacks. Its verdict replaces the primary
    # one when it names one of SPECIALIST_CLASSES with at least this
    # confidence. An empty SPECIALIST_CLASSES disables it.
    SPECIALIST_MODEL_PATH: str = str(BASE_DIR / "model" / "specialist" / "xgb_IDS_model.json")
    SPECIALIST_ENCODER_PATH: str = str(BASE_DIR / "model" / "specialist" / "label_encoder.pkl")
    SPECIALIST_CLASSES: List[str] = ["FTP-BruteForce", "SSH-Bruteforce"]
    SPECIALIST_MIN_CONFIDENCE: float = 0.9

    # CICFlowMeter (Python package – no Java JAR needed)
    FLOW_OUTPUT_DIR: str = str(BASE_DIR / "flow_output")
    FLOW_CSV_FILENAME: str = "flow_output.csv"

    # Packet Capture (Windows/Npcap: use Scapy-friendly name, not raw GUID)
    # Local development runs the dashboard and API on this machine, so the
    # Npcap loopback device is the correct default. Select a physical adapter
    # in the dashboard when capturing requests arriving from other machines.
    CAPTURE_INTERFACE: str = "Loopback"
    CAPTURE_PCAP_DIR: str = str(BASE_DIR / "pcap_output")

    # Traffic scope: instead of sniffing the whole NIC, capture is scoped to
    # traffic entering/leaving OUR application's own port(s) via a BPF filter.
    # This preserves the Scapy -> flow-features -> XGBoost pipeline unchanged
    # (flow-level stats like size/timing/TCP flags are visible on the wire
    # regardless of TLS) while narrowing "network monitoring" down to
    # "monitor traffic hitting this website/app".
    MONITORED_PORTS: List[int] = [8000]
    PCAP_FLUSH_INTERVAL_S: int = 10

    # Application-layer request logging (HTTP-level visibility, separate
    # from the ML flow classifier — see RequestLog / middleware in main.py)
    REQUEST_LOG_MAX_ROWS: int = 5000

    # Retention caps for classified flows, one per verdict so a flood of
    # one kind can't evict the other. Oldest rows go first; 0 disables.
    FLOW_LOG_MAX_BENIGN_ROWS: int = 100000
    FLOW_LOG_MAX_ATTACK_ROWS: int = 100000

    # Attack verdicts below this confidence are labelled "Suspicious (<class>)"
    # instead of a hard class: the model was trained on CSE-CIC-IDS2018, not
    # this network, so low-confidence calls on live traffic are unreliable.
    # They still count as attacks. 0 disables.
    SUSPICIOUS_CONFIDENCE: float = 0.6

    # IP geolocation for the dashboard map:
    #   "ip-api"  free ip-api.com over HTTP (rate-limited, sends IPs to a third party)
    #   "maxmind" local GeoLite2-City .mmdb at GEOIP_DB_PATH (offline; needs `pip install geoip2`)
    #   "none"    no lookups; public IPs show as "Unknown"
    GEO_PROVIDER: str = "ip-api"
    GEOIP_DB_PATH: str = ""

    # Where this IDS is installed. When SITE_LAT and SITE_LON are set,
    # private, loopback and LAN addresses (which no geolocation service can
    # place) are shown on the map at this site, labelled "<SITE_NAME> (local
    # network)", instead of being left off it.
    SITE_NAME: str = ""
    SITE_CITY: str = ""
    SITE_COUNTRY: str = ""
    SITE_COUNTRY_CODE: str = ""
    SITE_LAT: Optional[float] = None
    SITE_LON: Optional[float] = None

    # Browser origins allowed to call the API (add a deployed frontend's
    # origin here, e.g. CORS_ORIGINS=["https://ids.example.org"] in .env).
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:3000", "http://127.0.0.1:3000",
        "http://localhost:5174", "http://127.0.0.1:5174",
    ]

    # Database
    DATABASE_URL: str = f"sqlite:///{BASE_DIR}/ganshield.db"

    model_config = SettingsConfigDict(env_file=".env")

    @property
    def CAPTURE_BPF_FILTER(self) -> str:
        """BPF filter string scoping capture to the app's own port(s)."""
        ports = self.MONITORED_PORTS or [self.PORT]
        return " or ".join(f"tcp port {p}" for p in ports)


def check_secret_key(cfg: "Settings") -> None:
    """Refuse to run with the public default JWT key unless DEBUG is on —
    anyone with the repo could otherwise forge a login token."""
    if cfg.SECRET_KEY == DEFAULT_SECRET_KEY and not cfg.DEBUG:
        raise RuntimeError(
            "SECRET_KEY is the built-in development key and DEBUG is false. "
            "Set a real SECRET_KEY in Backend/.env (for example the output of "
            "`python -c \"import secrets; print(secrets.token_urlsafe(48))\"`), "
            "or set DEBUG=true for local development."
        )


settings = Settings()
