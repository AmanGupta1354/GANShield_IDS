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
    n_model = 15
    proba = np.zeros((2, n_model))
    proba[0, 0] = 1.0
    proba[1, n] = 0.8
    monkeypatch.setattr(predictor.model, "predict", lambda x: np.array([0, n]))
    monkeypatch.setattr(predictor.model, "predict_proba", lambda x: proba)

    results = predictor.predict_batch([{}, {}])

    assert results[0] == {"label": "Benign", "confidence": 1.0, "is_attack": False}
    assert results[1]["label"] == f"Unknown (class {n})"
    assert results[1]["is_attack"] is True


def _fake_model(monkeypatch, classes, probas):
    proba = np.array(probas, dtype=float)
    monkeypatch.setattr(predictor.model, "predict", lambda x: np.array(classes))
    monkeypatch.setattr(predictor.model, "predict_proba", lambda x: proba)


def test_low_confidence_attack_is_marked_suspicious(monkeypatch):
    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.6)
    bot = predictor.encoder.classes_[1]
    row_sure, row_unsure, row_benign = np.zeros(15), np.zeros(15), np.zeros(15)
    row_sure[1], row_unsure[1], row_benign[0] = 0.9, 0.4, 0.3
    _fake_model(monkeypatch, [1, 1, 0], [row_sure, row_unsure, row_benign])

    sure, unsure, benign = predictor.predict_batch([{}, {}, {}])

    assert sure == {"label": bot, "confidence": 0.9, "is_attack": True}
    assert unsure == {"label": f"Suspicious ({bot})", "confidence": 0.4, "is_attack": True}
    # Low-confidence benign stays plain Benign.
    assert benign == {"label": "Benign", "confidence": 0.3, "is_attack": False}


def test_single_predict_applies_threshold_and_can_be_disabled(monkeypatch):
    bot = predictor.encoder.classes_[1]
    row = np.zeros(15)
    row[1] = 0.4
    _fake_model(monkeypatch, [1], [row])

    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.6)
    assert predictor.predict({}) == (f"Suspicious ({bot})", 0.4, True)
    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.0)
    assert predictor.predict({}) == (bot, 0.4, True)
