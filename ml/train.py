"""Model training entry point.

Trains the XGBoost flow classifier the server uses, from CSE-CIC-IDS2018.

Data: download the "Processed Traffic Data for ML Algorithms" CSVs from
https://www.unb.ca/cic/datasets/ids-2018.html (AWS bucket
s3://cse-cic-ids2018/Processed Traffic Data for ML Algorithms/) into one
folder. Any CSV with the same CICFlowMeter headers and a `Label` column
works, so flows you capture and label yourself can be added too.

Usage (from the repo root):
    python ml/train.py --data-dir path/to/csvs
    python ml/train.py --data-dir path/to/csvs --max-per-class 200000 --install

Writes to --out (default ml/artifacts/):
    xgb_IDS_model.json   model, native XGBoost format (what the server loads)
    label_encoder.pkl    LabelEncoder whose classes match the model's outputs
    test_split.npz       held-out rows for ml/test.py
    metadata.json        data counts, parameters and feature order
--install also copies the model and encoder into Backend/model/.
"""

import argparse
import json
import pickle
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import sklearn
import xgboost as xgb
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.utils.class_weight import compute_sample_weight

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data import BACKEND_DIR, load_csv_headers, load_feature_columns, load_flows  # noqa: E402

DEFAULT_OUT = Path(__file__).resolve().parent / "artifacts"
MODEL_NAME = "xgb_IDS_model.json"
ENCODER_NAME = "label_encoder.pkl"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Train the GANShield XGBoost flow classifier.")
    p.add_argument("--data-dir", type=Path, required=True, help="folder of labelled CSVs")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--max-per-class", type=int, default=200_000,
                   help="cap rows per label (0 = keep everything)")
    p.add_argument("--min-class-count", type=int, default=20,
                   help="drop labels with fewer rows than this")
    p.add_argument("--test-size", type=float, default=0.2)
    p.add_argument("--val-size", type=float, default=0.1,
                   help="fraction of the training rows used for early stopping")
    p.add_argument("--n-estimators", type=int, default=300)
    p.add_argument("--max-depth", type=int, default=8)
    p.add_argument("--learning-rate", type=float, default=0.1)
    p.add_argument("--early-stopping", type=int, default=20)
    p.add_argument("--balance", action="store_true",
                   help="weight samples so every class counts equally")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--install", action="store_true",
                   help="copy the trained model and encoder into Backend/model/")
    return p.parse_args(argv)


def main(argv=None) -> dict:
    args = parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    print(f"Loading CSVs from {args.data_dir}")
    X, y, counts = load_flows(args.data_dir, args.max_per_class, args.seed)
    print(f"Loaded {len(y):,} rows (of {sum(counts.values()):,} seen)")

    labels, sizes = np.unique(y, return_counts=True)
    dropped = [str(l) for l, n in zip(labels, sizes) if n < args.min_class_count]
    if dropped:
        print(f"Dropping labels with < {args.min_class_count} rows: {dropped}")
        keep = ~np.isin(y, dropped)
        X, y = X[keep], y[keep]

    encoder = LabelEncoder().fit(y)
    y_idx = encoder.transform(y)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y_idx, test_size=args.test_size, stratify=y_idx, random_state=args.seed
    )
    X_fit, X_val, y_fit, y_val = train_test_split(
        X_train, y_train, test_size=args.val_size, stratify=y_train, random_state=args.seed
    )

    model = xgb.XGBClassifier(
        objective="multi:softprob",
        n_estimators=args.n_estimators,
        max_depth=args.max_depth,
        learning_rate=args.learning_rate,
        tree_method="hist",
        eval_metric="mlogloss",
        early_stopping_rounds=args.early_stopping,
        random_state=args.seed,
        n_jobs=-1,
    )
    weights = compute_sample_weight("balanced", y_fit) if args.balance else None
    print(f"Training on {len(y_fit):,} rows, {len(encoder.classes_)} classes")
    model.fit(X_fit, y_fit, sample_weight=weights, eval_set=[(X_val, y_val)], verbose=25)
    # Name features with the CICFlowMeter headers, like the original model.
    model.get_booster().feature_names = load_csv_headers()

    test_acc = float((model.predict(X_test) == y_test).mean())
    print(f"Held-out accuracy: {test_acc:.4f} (run ml/test.py for the full report)")

    model.save_model(str(args.out / MODEL_NAME))
    with open(args.out / ENCODER_NAME, "wb") as f:
        pickle.dump(encoder, f)
    np.savez_compressed(
        args.out / "test_split.npz",
        X=X_test,
        y=np.asarray(encoder.inverse_transform(y_test), dtype=str),  # no pickle needed to load
    )
    metadata = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "data_dir": str(args.data_dir),
        "rows_seen_per_label": counts,
        "dropped_labels": dropped,
        "classes": [str(c) for c in encoder.classes_],
        "rows": {"fit": len(y_fit), "validation": len(y_val), "test": len(y_test)},
        "best_iteration": int(model.best_iteration),
        "holdout_accuracy": test_acc,
        "feature_keys": load_feature_columns(),
        "params": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
        "versions": {"xgboost": xgb.__version__, "scikit-learn": sklearn.__version__,
                     "numpy": np.__version__},
    }
    (args.out / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Saved model, encoder, test split and metadata to {args.out}")

    if args.install:
        dest = BACKEND_DIR / "model"
        shutil.copy2(args.out / MODEL_NAME, dest / MODEL_NAME)
        shutil.copy2(args.out / ENCODER_NAME, dest / ENCODER_NAME)
        print(f"Installed model and encoder into {dest} (restart the server)")
    return metadata


if __name__ == "__main__":
    main()
