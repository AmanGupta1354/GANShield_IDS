import numpy as np
import pytest

from config import settings
from predictor import FEATURE_COLUMNS, predictor


def test_feature_columns_match_model_order():
    names = predictor.model.get_booster().feature_names
    norm = lambda s: "".join(ch for ch in s.lower() if ch.isalnum())  # noqa: E731
    assert [norm(c) for c in FEATURE_COLUMNS] == [norm(n) for n in names]


def test_decode_known_class():
    assert predictor._decode(0) == ("Benign", False)
    label, is_attack = predictor._decode(1)
    assert label == predictor.encoder.classes_[1]
    assert is_attack


def test_decode_class_beyond_encoder_does_not_raise():
    n = len(predictor.encoder.classes_)
    assert predictor._decode(n) == (f"Unknown (class {n})", True)


def test_predict_batch_survives_out_of_range_class(monkeypatch):
    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.0)
    n = len(predictor.encoder.classes_)
    proba = np.zeros((2, n + 1))
    proba[0, 0] = 1.0
    proba[1, n] = 0.8
    monkeypatch.setattr(predictor.model, "predict", lambda x: np.array([0, n]))
    monkeypatch.setattr(predictor.model, "predict_proba", lambda x: proba)

    results = predictor.predict_batch([{}, {}])

    assert results[0] == {"label": "Benign", "confidence": 1.0, "is_attack": False,
                          "suspicious": False}
    assert results[1]["label"] == f"Unknown (class {n})"
    assert results[1]["is_attack"] is True


def _fake_model(monkeypatch, classes, probas):
    proba = np.array(probas, dtype=float)
    monkeypatch.setattr(predictor.model, "predict", lambda x: np.array(classes))
    monkeypatch.setattr(predictor.model, "predict_proba", lambda x: proba)


def test_low_confidence_attack_is_flagged_suspicious_with_canonical_label(monkeypatch):
    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.6)
    bot = predictor.encoder.classes_[1]
    row_sure, row_unsure, row_benign = np.zeros(len(predictor.encoder.classes_)), np.zeros(len(predictor.encoder.classes_)), np.zeros(len(predictor.encoder.classes_))
    row_sure[1], row_unsure[1], row_benign[0] = 0.9, 0.4, 0.3
    _fake_model(monkeypatch, [1, 1, 0], [row_sure, row_unsure, row_benign])

    sure, unsure, benign = predictor.predict_batch([{}, {}, {}])

    assert sure == {"label": bot, "confidence": 0.9, "is_attack": True, "suspicious": False}
    assert unsure == {"label": bot, "confidence": 0.4, "is_attack": True, "suspicious": True}
    # Low-confidence benign is never suspicious.
    assert benign == {"label": "Benign", "confidence": 0.3, "is_attack": False,
                      "suspicious": False}


def test_is_suspicious_threshold_can_be_disabled(monkeypatch):
    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.6)
    assert predictor.is_suspicious(0.4, True)
    assert not predictor.is_suspicious(0.4, False)
    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.0)
    assert not predictor.is_suspicious(0.4, True)


def test_bundled_models_match_their_encoders():
    zero = np.zeros((1, len(FEATURE_COLUMNS)))
    # Primary: trained on the GAN project's data, 10 classes (no Infiltration).
    assert len(predictor.encoder.classes_) == predictor.model.predict_proba(zero).shape[1] == 10
    assert "Infiltration" not in predictor.encoder.classes_
    assert "SSH-Bruteforce" not in predictor.encoder.classes_
    # Specialist: the original 15-class CSE-CIC-IDS2018 model.
    assert predictor.specialist is not None
    assert len(predictor.specialist_encoder.classes_) == predictor.specialist.predict_proba(zero).shape[1] == 15
    assert {"FTP-BruteForce", "SSH-Bruteforce"} <= set(predictor.specialist_encoder.classes_)


# ── Specialist override (FTP/SSH brute force) ─────────────────────────────────

class _FakeModel:
    def __init__(self, probas):
        self.probas = np.array(probas, dtype=float)

    def predict_proba(self, x):
        return self.probas[: len(x)]


class _FakeEncoder:
    def __init__(self, classes):
        self.classes_ = np.array(classes)

    def inverse_transform(self, idx):
        return self.classes_[np.asarray(idx)]


@pytest.fixture
def fake_pair(monkeypatch):
    """Primary knows Benign/Bot; the specialist also knows SSH and FTP."""
    monkeypatch.setattr(predictor, "encoder", _FakeEncoder(["Benign", "Bot"]))
    monkeypatch.setattr(predictor, "specialist_encoder",
                        _FakeEncoder(["Benign", "Bot", "FTP-BruteForce", "SSH-Bruteforce"]))
    monkeypatch.setattr(settings, "SPECIALIST_CLASSES", ["FTP-BruteForce", "SSH-Bruteforce"])
    monkeypatch.setattr(settings, "SPECIALIST_MIN_CONFIDENCE", 0.9)
    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.0)

    def install(primary, specialist):
        monkeypatch.setattr(predictor, "model", _FakeModel(primary))
        monkeypatch.setattr(predictor, "specialist",
                            None if specialist is None else _FakeModel(specialist))
    return install


def test_specialist_overrides_only_with_its_classes_when_confident(fake_pair):
    fake_pair(
        primary=[[0.95, 0.05]] * 4,
        specialist=[
            [0.02, 0.0, 0.0, 0.98],   # confident SSH -> override
            [0.10, 0.0, 0.0, 0.90],   # exactly at the bar -> override
            [0.20, 0.0, 0.0, 0.80],   # SSH but not confident -> keep primary
            [0.01, 0.99, 0.0, 0.0],   # confident Bot: not a specialist class -> keep primary
        ],
    )
    labels = [r["label"] for r in predictor.predict_batch([{}] * 4)]
    assert labels == ["SSH-Bruteforce", "SSH-Bruteforce", "Benign", "Benign"]


def test_specialist_verdict_is_an_attack_with_its_confidence(fake_pair):
    fake_pair(primary=[[0.9, 0.1]], specialist=[[0.0, 0.0, 0.97, 0.03]])
    assert predictor.predict({}) == ("FTP-BruteForce", 0.97, True)


def test_without_specialist_primary_verdict_stands(fake_pair):
    fake_pair(primary=[[0.2, 0.8]], specialist=None)
    assert predictor.predict({}) == ("Bot", 0.8, True)


def test_specialist_disabled_by_empty_class_list(fake_pair, monkeypatch):
    fake_pair(primary=[[0.95, 0.05]], specialist=[[0.0, 0.0, 0.0, 1.0]])
    monkeypatch.setattr(settings, "SPECIALIST_CLASSES", [])
    assert predictor.predict({})[0] == "Benign"
