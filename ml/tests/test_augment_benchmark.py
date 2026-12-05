"""End-to-end check of ml/augment_benchmark.py on a tiny fake copy of the
GANShield GAN project's folder layout (the real one is ~1.6 GB)."""

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ML_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ML_DIR))

import augment_benchmark as ab  # noqa: E402
import check_model  # noqa: E402
import data  # noqa: E402

SUBSET_CLASSES = ["Bot", "DDoS", "Brute Force Web", "Brute Force XSS", "SQL Injection"]
FOCUS = ["Brute Force Web", "Brute Force XSS", "SQL Injection"]
RAW_NAMES = {"Brute Force Web": "Brute Force -Web", "Brute Force XSS": "Brute Force -XSS",
             "SQL Injection": "SQL Injection", "Benign": "Benign"}


def _rows(label, n, rng, offset):
    headers = data.load_csv_headers()
    frame = pd.DataFrame(rng.normal(offset, 1.0, size=(n, len(headers))).round(3), columns=headers)
    frame["Dst Port"] = 80
    frame["Label"] = label
    return frame


def _make_gan_dir(root: Path):
    rng = np.random.default_rng(0)
    processed, raw = root / "data" / "processed", root / "data" / "raw"
    processed.mkdir(parents=True)
    raw.mkdir(parents=True)
    offsets = {c: 20.0 * (i + 1) for i, c in enumerate(SUBSET_CLASSES)}
    offsets["Benign"] = 0.0

    subset = pd.concat([_rows(c, 60, rng, offsets[c]) for c in SUBSET_CLASSES])
    subset.to_csv(processed / "streaming_training_subset.csv", index=False)
    synth = pd.concat([_rows(c, 30, rng, offsets[c]) for c in FOCUS])
    aug = pd.concat([subset.assign(is_synthetic=False), synth.assign(is_synthetic=True)])
    aug.to_csv(processed / "augmented_ctgan_fixed_e300.csv", index=False)

    for day in ["Friday-23-02-2018", "Thursday-22-02-2018"]:
        frames = [_rows("Benign", 400, rng, 0.0)] + [_rows(RAW_NAMES[c], 15, rng, offsets[c]) for c in FOCUS]
        df = pd.concat(frames)
        df.insert(2, "Timestamp", "22/02/2018 08:00:00")
        df = df.astype(object)
        header = pd.DataFrame([df.columns], columns=df.columns)  # repeated header row
        pd.concat([df.iloc[:10], header, df.iloc[10:]]).to_csv(
            raw / f"{day}_TrafficForML_CICFlowMeter.csv", index=False)


def test_benchmark_and_final_model(tmp_path):
    gan_dir = tmp_path / "ganshield_gan_wip"
    _make_gan_dir(gan_dir)
    out = tmp_path / "out"
    common = ["--gan-dir", str(gan_dir), "--out", str(out), "--device", "cpu",
              "--benign-train", "300", "--benign-test", "300", "--seeds", "0"]

    ab.main(common + ["--arms", "real", "ctgan_e300", "ros", "smote"])

    rows = json.loads((out / "results.json").read_text())
    cross = {r["arm"]: r for r in rows if r["protocol"] == "cross_day"}
    split = {r["arm"] for r in rows if r["protocol"] == "split"}
    assert set(cross) == {"real", "ctgan_e300", "ros", "smote"}
    assert split == {"real", "ros", "smote"}  # GAN CSV arms are excluded: leakage
    for r in cross.values():
        # Thursday test: Benign + the three web classes, separable here.
        assert set(r["per_class"]) == {"Benign", *FOCUS}
        assert r["focus_f1"] > 0.9 and r["benign_fpr"] < 0.05
    report = (out / "REPORT.md").read_text(encoding="utf-8")
    assert "## Cross-day" in report and "## In-distribution" in report

    ab.main(common + ["--final", "ctgan_e300"])

    final = out / "final"
    meta = json.loads((final / "metadata.json").read_text())
    assert meta["augmentation"] == "ctgan_e300"
    assert meta["classes"] == sorted(SUBSET_CLASSES + ["Benign"])
    # Training data: subset + Thursday web attacks + Friday/Thursday Benign + synthetic.
    assert meta["train_rows_per_class"]["SQL Injection"] == 60 + 15 + 30
    assert meta["train_rows_per_class"]["Benign"] == 600
    with open(final / "label_encoder.pkl", "rb") as f:
        assert list(pickle.load(f).classes_) == meta["classes"]
    # The saved artefacts satisfy the serving contract.
    assert check_model.inspect(final / "xgb_IDS_model.json", final / "label_encoder.pkl") == []


def test_drop_labels_removes_a_class_everywhere(tmp_path):
    gan_dir = tmp_path / "ganshield_gan_wip"
    _make_gan_dir(gan_dir)
    out = tmp_path / "out"
    ab.main(["--gan-dir", str(gan_dir), "--out", str(out), "--device", "cpu",
             "--benign-train", "300", "--benign-test", "300",
             "--final", "ctgan_e300", "--drop-labels", "Bot", "SQL Injection"])
    meta = json.loads((out / "final" / "metadata.json").read_text())
    assert meta["dropped_labels"] == ["Bot", "SQL Injection"]
    assert "Bot" not in meta["classes"] and "SQL Injection" not in meta["classes"]
    assert "SQL Injection" not in meta["train_rows_per_class"]  # synthetic rows dropped too
