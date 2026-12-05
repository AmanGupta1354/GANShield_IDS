"""Model inspection utility.

Loads the bundled XGBoost model and LabelEncoder, prints what they contain,
and checks them against the serving contract in Backend/predictor.py
(FEATURE_COLUMNS order and the class labels). Exits non-zero if a check fails.

Usage (from the repo root):
    python ml/check_model.py
    python ml/check_model.py --model path/to/model.json --encoder path/to/enc.pkl
"""

import argparse
import ast
import json
import pickle
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import xgboost as xgb

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "Backend"
DEFAULT_MODEL = BACKEND_DIR / "model" / "xgb_IDS_model.json"
DEFAULT_ENCODER = BACKEND_DIR / "model" / "label_encoder.pkl"


def load_feature_columns(predictor_path: Path = BACKEND_DIR / "predictor.py") -> list:
    """Read FEATURE_COLUMNS from predictor.py without importing it (importing
    pulls in Backend/config.py, which reads .env from the working directory)."""
    tree = ast.parse(predictor_path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "FEATURE_COLUMNS" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise ValueError(f"FEATURE_COLUMNS not found in {predictor_path}")


def _norm(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def inspect(model_path: Path, encoder_path: Path) -> list:
    """Print a report and return a list of failed-check messages."""
    failures = []

    model = xgb.XGBClassifier()
    model.load_model(str(model_path))
    booster = model.get_booster()
    # The encoder is the repo's own artefact (the server loads it the same
    # way). Don't point --encoder at a pickle you didn't produce.
    with open(encoder_path, "rb") as f:
        encoder = pickle.load(f)

    config = json.loads(booster.save_config())
    learner = config["learner"]
    num_class = int(learner["learner_model_param"].get("num_class", 0))
    raw = json.loads(booster.save_raw("json").decode())
    gbtree = raw["learner"]["gradient_booster"]["model"]
    tree_class = gbtree["tree_info"]
    tree_nodes = [int(t["tree_param"]["num_nodes"]) for t in gbtree["trees"]]

    print(f"Model:      {model_path}")
    print(f"Encoder:    {encoder_path}")
    print(f"XGBoost:    {xgb.__version__}")
    print(f"Objective:  {learner['objective']['name']}")
    print(f"Classes:    {num_class} in model, {len(encoder.classes_)} in encoder")
    print(f"Features:   {booster.num_features()}")
    print(f"Rounds:     {booster.num_boosted_rounds()}")
    print(f"Trees:      {len(tree_nodes)} "
          f"(nodes per tree: mean {np.mean(tree_nodes):.1f}, max {max(tree_nodes)})")

    print("\nClass index -> label (avg nodes per tree for that class):")
    nodes_by_class = Counter()
    trees_by_class = Counter(tree_class)
    for cls, n in zip(tree_class, tree_nodes):
        nodes_by_class[cls] += n
    for idx in range(max(num_class, len(encoder.classes_))):
        label = encoder.classes_[idx] if idx < len(encoder.classes_) else "<no label>"
        avg = nodes_by_class[idx] / trees_by_class[idx] if trees_by_class[idx] else 0
        print(f"  {idx:>2}  {label:<28} {avg:6.1f}")

    # Contract checks against the serving code.
    features = load_feature_columns()
    names = booster.feature_names or []
    print(f"\npredictor.FEATURE_COLUMNS: {len(features)} columns")
    if len(features) != booster.num_features():
        failures.append(
            f"FEATURE_COLUMNS has {len(features)} columns, model expects {booster.num_features()}"
        )
    elif names:
        mismatched = [
            (i, f, n) for i, (f, n) in enumerate(zip(features, names)) if _norm(f) != _norm(n)
        ]
        for i, f, n in mismatched:
            failures.append(f"feature {i}: predictor has '{f}', model has '{n}'")
        if not mismatched:
            print("  order matches the model's feature names")

    if num_class != len(encoder.classes_):
        failures.append(
            f"model outputs {num_class} classes but the encoder names "
            f"{len(encoder.classes_)}; indices {len(encoder.classes_)}-{num_class - 1} "
            f"are served as 'Unknown (class N)' and the other indices may be "
            f"mislabelled if the encoder is not the one used in training"
        )

    # Smoke test: an all-zero flow must predict without error.
    proba = model.predict_proba(np.zeros((1, booster.num_features())))
    print(f"\nZero-vector smoke test: class {int(proba.argmax())}, p={proba.max():.3f}")

    return failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--encoder", type=Path, default=DEFAULT_ENCODER)
    args = parser.parse_args()

    failures = inspect(args.model, args.encoder)
    if failures:
        print("\nCHECKS FAILED:")
        for msg in failures:
            print(f"  - {msg}")
        sys.exit(1)
    print("\nAll checks passed.")


if __name__ == "__main__":
    main()
