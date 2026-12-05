import numpy as np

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


def test_bundled_encoder_matches_model_classes():
    n_model = predictor.model.predict_proba(np.zeros((1, len(FEATURE_COLUMNS)))).shape[1]
    assert len(predictor.encoder.classes_) == n_model == 15
    assert predictor.encoder.classes_[14] == "SSH-Bruteforce"
