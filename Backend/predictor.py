import numpy as np
import pickle
import xgboost as xgb
from pathlib import Path
from typing import Tuple
from config import settings
import logging

logger = logging.getLogger(__name__)

FEATURE_COLUMNS = [
    "dst_port", "protocol", "flow_duration", "tot_fwd_pkts", "tot_bwd_pkts",
    "totlen_fwd_pkts", "totlen_bwd_pkts", "fwd_pkt_len_max", "fwd_pkt_len_min",
    "fwd_pkt_len_mean", "fwd_pkt_len_std", "bwd_pkt_len_max", "bwd_pkt_len_min",
    "bwd_pkt_len_mean", "bwd_pkt_len_std", "flow_byts_s", "flow_pkts_s",
    "flow_iat_mean", "flow_iat_std", "flow_iat_max", "flow_iat_min",
    "fwd_iat_tot", "fwd_iat_mean", "fwd_iat_std", "fwd_iat_max", "fwd_iat_min",
    "bwd_iat_tot", "bwd_iat_mean", "bwd_iat_std", "bwd_iat_max", "bwd_iat_min",
    "fwd_psh_flags", "bwd_psh_flags", "fwd_urg_flags", "bwd_urg_flags",
    "fwd_header_len", "bwd_header_len", "fwd_pkts_s", "bwd_pkts_s",
    "pkt_len_min", "pkt_len_max", "pkt_len_mean", "pkt_len_std", "pkt_len_var",
    "fin_flag_cnt", "syn_flag_cnt", "rst_flag_cnt", "psh_flag_cnt", "ack_flag_cnt",
    "urg_flag_cnt", "cwe_flag_count", "ece_flag_cnt", "down_up_ratio",
    "pkt_size_avg", "fwd_seg_size_avg", "bwd_seg_size_avg",
    "fwd_byts_b_avg", "fwd_pkts_b_avg", "fwd_blk_rate_avg",
    "bwd_byts_b_avg", "bwd_pkts_b_avg", "bwd_blk_rate_avg",
    "subflow_fwd_pkts", "subflow_fwd_byts", "subflow_bwd_pkts", "subflow_bwd_byts",
    "init_fwd_win_byts", "init_bwd_win_byts", "fwd_act_data_pkts", "fwd_seg_size_min",
    "active_mean", "active_std", "active_max", "active_min",
    "idle_mean", "idle_std", "idle_max", "idle_min",
]

BENIGN_LABEL = "Benign"


def _load_artifacts(model_path: Path, encoder_path: Path):
    """Load an XGBoost model (.json native, or .pkl/.joblib wrapper) and its
    LabelEncoder. Both files are the repo's own artefacts."""
    if not model_path.exists():
        raise FileNotFoundError(f"Model file not found: {model_path}")
    if not encoder_path.exists():
        raise FileNotFoundError(f"Encoder file not found: {encoder_path}")
    if model_path.suffix.lower() in (".pkl", ".joblib"):
        import joblib
        model = joblib.load(str(model_path))
    else:
        model = xgb.XGBClassifier()
        model.load_model(str(model_path))
    with open(encoder_path, "rb") as f:
        encoder = pickle.load(f)
    return model, encoder


class IDSPredictor:
    """Primary classifier, plus an optional specialist model.

    The primary model (trained on the GANShield GAN project's data) has no
    FTP/SSH brute-force classes. The specialist (the original CSE-CIC-IDS2018
    model) has seen those attacks; when it names one of SPECIALIST_CLASSES
    with at least SPECIALIST_MIN_CONFIDENCE, its verdict replaces the
    primary's. It never overrides with any other class."""

    def __init__(self):
        self.model = None
        self.encoder = None
        self.specialist = None
        self.specialist_encoder = None
        self._warned_classes = set()
        self._load()

    def _load(self):
        try:
            self.model, self.encoder = _load_artifacts(
                Path(settings.MODEL_PATH), Path(settings.ENCODER_PATH))
            logger.info(
                f"✅ Model loaded — {len(self.encoder.classes_)} classes: "
                f"{list(self.encoder.classes_)}"
            )
        except Exception as e:
            logger.warning(
                f"⚠️  Model load failed: {e}\n"
                f"    MODEL_PATH   = {settings.MODEL_PATH}\n"
                f"    ENCODER_PATH = {settings.ENCODER_PATH}"
            )
            self.model = None
            self.encoder = None
            return
        if not settings.SPECIALIST_CLASSES:
            return
        try:
            self.specialist, self.specialist_encoder = _load_artifacts(
                Path(settings.SPECIALIST_MODEL_PATH), Path(settings.SPECIALIST_ENCODER_PATH))
            logger.info(f"✅ Specialist model loaded for {settings.SPECIALIST_CLASSES}")
        except Exception as e:
            logger.warning(f"⚠️  Specialist model not loaded ({e}); "
                           f"{settings.SPECIALIST_CLASSES} won't be detected")
            self.specialist = None
            self.specialist_encoder = None

    @staticmethod
    def _matrix(features_list: list) -> np.ndarray:
        x = np.array(
            [[features.get(col, 0.0) for col in FEATURE_COLUMNS] for features in features_list],
            dtype=np.float64,
        )
        # Replace NaN / Inf that CICFlowMeter sometimes produces
        return np.nan_to_num(x, nan=0.0, posinf=1e9, neginf=-1e9)

    def _classify(self, x: np.ndarray) -> list:
        """(label, confidence, is_attack) per row."""
        probas = self.model.predict_proba(x)
        out = []
        for row in probas:
            pred_class = int(np.argmax(row))
            label, is_attack = self._decode(pred_class)
            out.append((label, float(row[pred_class]), is_attack))
        if self.specialist is not None:
            self._apply_specialist(x, out)
        return out

    def _apply_specialist(self, x: np.ndarray, out: list):
        classes = list(self.specialist_encoder.classes_)
        watch = [classes.index(c) for c in settings.SPECIALIST_CLASSES if c in classes]
        if not watch:
            return
        probas = self.specialist.predict_proba(x)
        for i, row in enumerate(probas):
            top = int(np.argmax(row))
            if top in watch and row[top] >= settings.SPECIALIST_MIN_CONFIDENCE:
                out[i] = (classes[top], float(row[top]), True)

    def predict(self, features: dict) -> Tuple[str, float, bool]:
        if self.model is None or self.encoder is None:
            raise RuntimeError(
                "ML model is not loaded. "
                "Check MODEL_PATH and ENCODER_PATH in config.py."
            )
        return self._classify(self._matrix([features]))[0]

    @staticmethod
    def is_suspicious(confidence: float, is_attack: bool) -> bool:
        """A low-confidence attack call: still an attack, but the UI shows it
        as "Suspicious (<label>)". The label itself stays the canonical class
        so stats group low- and high-confidence hits together."""
        return is_attack and confidence < settings.SUSPICIOUS_CONFIDENCE

    def _decode(self, pred_class: int) -> Tuple[str, bool]:
        """Map a model class index to (label, is_attack). An index the
        encoder can't name (a model/encoder mismatch) is reported as an
        unnamed non-benign verdict instead of raising, which would drop the
        whole batch."""
        if 0 <= pred_class < len(self.encoder.classes_):
            label = self.encoder.inverse_transform([pred_class])[0]
            return label, label.lower() != BENIGN_LABEL.lower()
        if pred_class not in self._warned_classes:
            self._warned_classes.add(pred_class)
            logger.warning(
                "Model predicted class %d, which the label encoder (%d classes) "
                "cannot name — reporting it as 'Unknown (class %d)'.",
                pred_class, len(self.encoder.classes_), pred_class,
            )
        return f"Unknown (class {pred_class})", True

    def predict_batch(self, features_list: list) -> list:
        if not features_list:
            return []
        if self.model is None or self.encoder is None:
            raise RuntimeError("ML model is not loaded. Check MODEL_PATH and ENCODER_PATH in config.py.")
        return [
            {
                "label": label,
                "confidence": confidence,
                "is_attack": is_attack,
                "suspicious": self.is_suspicious(confidence, is_attack),
            }
            for label, confidence, is_attack in self._classify(self._matrix(features_list))
        ]

    @property
    def is_ready(self) -> bool:
        return self.model is not None and self.encoder is not None


# Singleton
predictor = IDSPredictor()
