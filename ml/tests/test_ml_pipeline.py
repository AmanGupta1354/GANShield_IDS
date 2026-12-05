"""End-to-end check of ml/train.py and ml/test.py on small synthetic
CICFlowMeter CSVs (the real dataset is ~6 GB, so CI can't use it)."""

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xgboost as xgb

ML_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ML_DIR))

import check_model  # noqa: E402
import data  # noqa: E402
import test as evaluate_script  # noqa: E402
import train  # noqa: E402

LABELS = ["Benign", "DoS attacks-Hulk", "SSH-Bruteforce"]


def _write_csvs(folder: Path, rows_per_label=120, seed=0):
    """Three separable classes split over two files, with the quirks of the
    real dataset: an extra Timestamp column, a repeated header row,
    'Infinity'/NaN cells and stray whitespace in headers."""
    rng = np.random.default_rng(seed)
    headers = data.load_csv_headers()
    frames = []
    for i, label in enumerate(LABELS):
        values = rng.normal(loc=i * 50.0, scale=1.0, size=(rows_per_label, len(headers)))
        frame = pd.DataFrame(values, columns=headers)
        frame["Label"] = label
        frames.append(frame)
    full = pd.concat(frames, ignore_index=True).sample(frac=1, random_state=seed)
    full.insert(2, "Timestamp", "02/03/2018 08:47:38")
    full = full.astype(object)
    full.iloc[0, 5] = "Infinity"
    full.iloc[1, 6] = "NaN"
    half = len(full) // 2
    first, second = full.iloc[:half], full.iloc[half:]
    first.rename(columns={"Dst Port": " Dst Port"}).to_csv(folder / "a.csv", index=False)
    header_row = pd.DataFrame([second.columns], columns=second.columns)
    pd.concat([second.iloc[:5], header_row, second.iloc[5:]]).to_csv(
        folder / "b.csv", index=False
    )


@pytest.fixture
def csv_dir(tmp_path):
    folder = tmp_path / "csvs"
    folder.mkdir()
    _write_csvs(folder)
    return folder


def test_csv_headers_match_bundled_model_feature_names():
    model = xgb.XGBClassifier()
    model.load_model(str(data.BACKEND_DIR / "model" / "xgb_IDS_model.json"))
    assert data.load_csv_headers() == model.get_booster().feature_names


def test_clean_features_matches_live_pipeline():
    frame = pd.DataFrame({"a": ["1.5", "Infinity", "-inf", "NaN", "junk"]})
    assert data.clean_features(frame, ["a"]).ravel().tolist() == [1.5, 0, 0, 0, 0]


def test_load_flows_skips_repeated_headers_and_caps_per_class(csv_dir):
    X, y, counts = data.load_flows(csv_dir)
    assert X.shape == (360, 78) and X.dtype == np.float32
    assert counts == {label: 120 for label in LABELS}
    assert np.isfinite(X).all()

    X_cap, y_cap, counts_cap = data.load_flows(csv_dir, max_per_class=30, chunksize=50)
    assert len(y_cap) == 90
    assert {label: int((y_cap == label).sum()) for label in LABELS} == dict.fromkeys(LABELS, 30)
    assert counts_cap == counts


def test_train_then_test_end_to_end(csv_dir, tmp_path):
    out = tmp_path / "artifacts"
    meta = train.main([
        "--data-dir", str(csv_dir), "--out", str(out),
        "--n-estimators", "20", "--early-stopping", "5", "--max-depth", "3",
    ])
    assert meta["classes"] == LABELS
    for name in ["xgb_IDS_model.json", "label_encoder.pkl", "test_split.npz", "metadata.json"]:
        assert (out / name).exists()

    # The artefacts satisfy the serving contract (78 features, class counts match).
    assert check_model.inspect(out / "xgb_IDS_model.json", out / "label_encoder.pkl") == []
    with open(out / "label_encoder.pkl", "rb") as f:
        assert list(pickle.load(f).classes_) == LABELS

    report = tmp_path / "REPORT.md"
    metrics = evaluate_script.main(["--artifacts", str(out), "--report", str(report)])
    assert metrics["accuracy"] == 1.0
    assert metrics["detection_rate"] == 1.0 and metrics["false_positive_rate"] == 0.0
    text = report.read_text(encoding="utf-8")
    assert "## Per class" in text and "SSH-Bruteforce" in text
    assert json.loads(report.with_suffix(".json").read_text())["rows"] == 72

    # Scoring fresh CSVs works too.
    metrics = evaluate_script.main([
        "--artifacts", str(out), "--data-dir", str(csv_dir), "--report", str(report),
    ])
    assert metrics["rows"] == 360


def test_evaluate_names_out_of_range_classes_like_the_server():
    classes = np.array(["Benign", "Bot"])
    assert evaluate_script.decode(np.array([0, 1, 5]), classes).tolist() == [
        "Benign", "Bot", "Unknown (class 5)",
    ]
    m = evaluate_script.evaluate(np.array(["Benign", "Bot"]), np.array(["Bot", "Bot"]))
    assert m["detection_rate"] == 1.0 and m["false_positive_rate"] == 1.0
