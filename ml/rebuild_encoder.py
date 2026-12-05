"""Rebuild the label encoder for the original model (Backend/model/specialist/).

The bundled xgb_IDS_model.json has 15 output classes, but the encoder that
shipped with it named only 12 (and included SFTP-BruteForce, which is not a
CSE-CIC-IDS2018 label), so most attack verdicts were mislabelled. The model
matches a LabelEncoder fitted on the 15 CSE-CIC-IDS2018 labels, which sorts
them in Python string order (uppercase before lowercase, so "DDOS" < "DDoS").

This script first checks that claim against the model itself, using features
whose meaning is unambiguous, then writes the encoder. Exits non-zero (and
writes nothing) if any check fails.

Usage (from the repo root):
    python ml/rebuild_encoder.py            # verify and write
    python ml/rebuild_encoder.py --check    # verify only
"""

import argparse
import pickle
import sys
from pathlib import Path

import numpy as np
import xgboost as xgb
from sklearn.preprocessing import LabelEncoder

# The original model now serves as the SSH/FTP specialist.
MODEL_DIR = Path(__file__).resolve().parent.parent / "Backend" / "model" / "specialist"

CIC_IDS2018_LABELS = [
    "Benign", "Bot", "Brute Force -Web", "Brute Force -XSS",
    "DDOS attack-HOIC", "DDOS attack-LOIC-UDP", "DDoS attacks-LOIC-HTTP",
    "DoS attacks-GoldenEye", "DoS attacks-Hulk", "DoS attacks-SlowHTTPTest",
    "DoS attacks-Slowloris", "FTP-BruteForce", "Infilteration", "SQL Injection",
    "SSH-Bruteforce",
]

# (description, feature, from, to, labels that must be the top gainers)
PROBES = [
    ("Dst Port 80 -> 22 (SSH)", "Dst Port", 80, 22, {"SSH-Bruteforce"}),
    # In the processed CIC-IDS2018 CSVs, SlowHTTPTest and FTP-BruteForce rows
    # both target port 21 and are near-identical, so they tie.
    ("Dst Port 80 -> 21 (FTP)", "Dst Port", 80, 21,
     {"FTP-BruteForce", "DoS attacks-SlowHTTPTest"}),
    ("Protocol TCP -> UDP", "Protocol", 6, 17, {"DDOS attack-LOIC-UDP"}),
]


def probe(booster, feature, before, after, n=3000, seed=1):
    """Mean per-class margin change when `feature` goes from before to after,
    over many random TCP flows."""
    names = booster.feature_names
    col = names.index(feature)
    rng = np.random.default_rng(seed)
    scale = rng.choice([0, 1, 10, 100, 1e3, 1e4, 1e5], size=(n, len(names)))
    base = np.abs(rng.standard_normal((n, len(names)))) * scale
    base[:, names.index("Protocol")] = 6
    a, b = base.copy(), base.copy()
    a[:, col], b[:, col] = before, after

    def margins(x):
        return booster.predict(xgb.DMatrix(x, feature_names=names), output_margin=True)

    return (margins(b) - margins(a)).mean(axis=0)


def verify(model_path: Path) -> list:
    model = xgb.XGBClassifier()
    model.load_model(str(model_path))
    booster = model.get_booster()
    failures = []
    n_classes = model.predict_proba(np.zeros((1, booster.num_features()))).shape[1]
    if n_classes != len(CIC_IDS2018_LABELS):
        failures.append(f"model has {n_classes} classes, expected {len(CIC_IDS2018_LABELS)}")
        return failures
    for desc, feature, before, after, expected in PROBES:
        delta = probe(booster, feature, before, after)
        top = [CIC_IDS2018_LABELS[i] for i in np.argsort(-delta)[: len(expected)]]
        ok = set(top) == expected and delta[np.argsort(-delta)[0]] > 0
        print(f"  {'ok  ' if ok else 'FAIL'} {desc}: top gainers {top}")
        if not ok:
            failures.append(f"{desc}: expected {sorted(expected)}, got {top}")
    return failures


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", type=Path, default=MODEL_DIR / "xgb_IDS_model.json")
    parser.add_argument("--out", type=Path, default=MODEL_DIR / "label_encoder.pkl")
    parser.add_argument("--check", action="store_true", help="verify only, write nothing")
    args = parser.parse_args(argv)

    print(f"Checking {args.model} against the CSE-CIC-IDS2018 label order:")
    failures = verify(args.model)
    if failures:
        print("Not writing the encoder:")
        for msg in failures:
            print(f"  - {msg}")
        sys.exit(1)
    if args.check:
        return

    encoder = LabelEncoder().fit(CIC_IDS2018_LABELS)
    assert list(encoder.classes_) == CIC_IDS2018_LABELS  # fit() sorts; order must hold
    with open(args.out, "wb") as f:
        pickle.dump(encoder, f)
    print(f"Wrote {args.out} ({len(encoder.classes_)} classes)")


if __name__ == "__main__":
    main()
