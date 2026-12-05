"""Model evaluation entry point.

Scores a trained model on labelled flows and writes a Markdown report with
per-class precision/recall/F1, attack-vs-benign detection and false-positive
rates, and a confusion matrix.

Usage (from the repo root):
    python ml/test.py                          # ml/artifacts/ model + its test split
    python ml/test.py --data-dir path/to/csvs  # score on other labelled CSVs
    python ml/test.py --model Backend/model/xgb_IDS_model.json \\
                      --encoder Backend/model/label_encoder.pkl --data-dir path/to/csvs
"""

import argparse
import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import xgboost as xgb
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data import load_flows  # noqa: E402

ML_DIR = Path(__file__).resolve().parent
DEFAULT_ARTIFACTS = ML_DIR / "artifacts"
BENIGN = "Benign"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Evaluate the GANShield flow classifier.")
    p.add_argument("--artifacts", type=Path, default=DEFAULT_ARTIFACTS,
                   help="folder written by ml/train.py")
    p.add_argument("--model", type=Path, help="override the model file")
    p.add_argument("--encoder", type=Path, help="override the encoder file")
    p.add_argument("--data-dir", type=Path,
                   help="labelled CSVs to score (default: the artifacts' test_split.npz)")
    p.add_argument("--max-per-class", type=int, default=0)
    p.add_argument("--report", type=Path, default=ML_DIR / "REPORT.md")
    return p.parse_args(argv)


def decode(pred_idx: np.ndarray, classes: np.ndarray) -> np.ndarray:
    """Index -> label, naming indices the encoder lacks the way the server does."""
    return np.array([
        classes[i] if 0 <= i < len(classes) else f"Unknown (class {i})" for i in pred_idx
    ])


def evaluate(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    labels = sorted(set(y_true) | set(y_pred))
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, zero_division=0
    )
    macro = precision_recall_fscore_support(y_true, y_pred, average="macro", zero_division=0)
    weighted = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0
    )
    true_attack = y_true != BENIGN
    pred_attack = y_pred != BENIGN
    return {
        "rows": int(len(y_true)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "macro": {"precision": macro[0], "recall": macro[1], "f1": macro[2]},
        "weighted": {"precision": weighted[0], "recall": weighted[1], "f1": weighted[2]},
        "per_class": {
            label: {"precision": float(p), "recall": float(r), "f1": float(f), "support": int(s)}
            for label, p, r, f, s in zip(labels, precision, recall, f1, support)
        },
        # The IDS question: did we flag attacks at all, and how often do we cry wolf?
        "detection_rate": float(pred_attack[true_attack].mean()) if true_attack.any() else None,
        "false_positive_rate": (
            float(pred_attack[~true_attack].mean()) if (~true_attack).any() else None
        ),
        "labels": labels,
        "confusion": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }


def _pct(v):
    return "n/a" if v is None else f"{v * 100:.2f}%"


def render_report(m: dict, source: str, model_path: Path) -> str:
    lines = [
        "# GANShield IDS model report",
        "",
        f"- Model: `{model_path.as_posix()}`",
        f"- Evaluated on: {source} ({m['rows']:,} flows)",
        f"- Generated: {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by `ml/test.py`",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Accuracy | {_pct(m['accuracy'])} |",
        f"| Macro F1 | {_pct(m['macro']['f1'])} |",
        f"| Weighted F1 | {_pct(m['weighted']['f1'])} |",
        f"| Attack detection rate (any attack flagged as an attack) | {_pct(m['detection_rate'])} |",
        f"| False-positive rate (benign flagged as an attack) | {_pct(m['false_positive_rate'])} |",
        "",
        "## Per class",
        "",
        "| Class | Precision | Recall | F1 | Support |",
        "|---|---|---|---|---|",
    ]
    for label, c in m["per_class"].items():
        lines.append(
            f"| {label} | {_pct(c['precision'])} | {_pct(c['recall'])} | "
            f"{_pct(c['f1'])} | {c['support']:,} |"
        )
    labels = m["labels"]
    lines += [
        "",
        "## Confusion matrix",
        "",
        "Rows are the true class, columns the predicted class (in the same order).",
        "",
        "| True \\ Predicted | " + " | ".join(str(i) for i in range(len(labels))) + " |",
        "|---|" + "---|" * len(labels),
    ]
    for i, (label, row) in enumerate(zip(labels, m["confusion"])):
        lines.append(f"| {i}. {label} | " + " | ".join(f"{v:,}" for v in row) + " |")
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> dict:
    args = parse_args(argv)
    model_path = args.model or args.artifacts / "xgb_IDS_model.json"
    encoder_path = args.encoder or args.artifacts / "label_encoder.pkl"

    model = xgb.XGBClassifier()
    model.load_model(str(model_path))
    # The encoder is a trusted artefact written by ml/train.py (or bundled
    # with the repo); never point --encoder at a pickle you didn't produce.
    with open(encoder_path, "rb") as f:
        encoder = pickle.load(f)

    if args.data_dir:
        X, y_true, _ = load_flows(args.data_dir, args.max_per_class)
        source = f"CSVs in `{args.data_dir.as_posix()}`"
    else:
        split = np.load(args.artifacts / "test_split.npz")
        X, y_true = split["X"], split["y"]
        source = "the held-out test split from `ml/train.py`"

    y_pred = decode(model.predict(X).astype(int), encoder.classes_)
    metrics = evaluate(np.asarray(y_true, dtype=str), y_pred)

    args.report.write_text(render_report(metrics, source, model_path), encoding="utf-8")
    (args.report.with_suffix(".json")).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"Accuracy {_pct(metrics['accuracy'])}, macro F1 {_pct(metrics['macro']['f1'])}, "
          f"detection {_pct(metrics['detection_rate'])}, "
          f"false positives {_pct(metrics['false_positive_rate'])}")
    print(f"Wrote {args.report} and {args.report.with_suffix('.json')}")
    return metrics


if __name__ == "__main__":
    main()
