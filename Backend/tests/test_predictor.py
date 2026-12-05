import numpy as np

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
