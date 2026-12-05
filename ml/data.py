"""Shared data loading for ml/train.py and ml/test.py.

Reads CSE-CIC-IDS2018 "Processed Traffic Data for ML Algorithms" CSVs (or any
CSV with the same CICFlowMeter headers plus a `Label` column) into a float32
feature matrix in the exact order the server feeds the model, cleaned the
same way the live pipeline cleans captured flows.
"""

import ast
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "Backend"
LABEL_COLUMN = "Label"


def _module_constant(path: Path, name: str):
    """Read a literal constant from a Backend module without importing it
    (importing pulls in Backend/config.py, which reads .env from the cwd)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise ValueError(f"{name} not found in {path}")


def load_feature_columns() -> list:
    """Model feature keys, in serving order (predictor.FEATURE_COLUMNS)."""
    return _module_constant(BACKEND_DIR / "predictor.py", "FEATURE_COLUMNS")


def load_csv_headers() -> list:
    """CICFlowMeter CSV headers matching load_feature_columns(), same order,
    taken from the live pipeline's COLUMN_MAP so training and serving agree."""
    column_map = _module_constant(BACKEND_DIR / "pipeline.py", "COLUMN_MAP")
    by_key = {key: header for header, key in column_map.items() if not key.startswith("_")}
    return [by_key[key] for key in load_feature_columns()]


def clean_features(frame: pd.DataFrame, headers: list) -> np.ndarray:
    """Coerce to numbers and zero out NaN/±Inf/junk — exactly what
    pipeline.safe_float does to live flows before prediction."""
    values = frame[headers].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=np.float64)
    values[~np.isfinite(values)] = 0.0
    return values.astype(np.float32)


def find_csvs(data_dir: Path) -> list:
    files = sorted(Path(data_dir).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No .csv files in {data_dir}")
    return files


def load_flows(
    data_dir: Path,
    max_per_class: int = 0,
    seed: int = 42,
    chunksize: int = 250_000,
    log=print,
):
    """Load every CSV in data_dir. Returns (X float32 [n, 78], y str [n], counts).

    max_per_class > 0 keeps a uniform random sample of at most that many rows
    per label (bottom-k on a random key), so memory stays bounded even for the
    ~13M benign rows in CIC-IDS2018. counts holds the full per-label totals.
    """
    headers = load_csv_headers()
    usecols = set(headers) | {LABEL_COLUMN}
    rng = np.random.default_rng(seed)
    kept = {}    # label -> DataFrame of kept rows (features as float32 + _key)
    counts = {}  # label -> rows seen

    for path in find_csvs(data_dir):
        header = pd.read_csv(path, nrows=0).columns.str.strip()
        missing = [c for c in usecols if c not in set(header)]
        if missing:
            raise ValueError(f"{path.name} is missing columns: {sorted(missing)}")
        log(f"  reading {path.name}")
        reader = pd.read_csv(
            path,
            usecols=lambda c: c.strip() in usecols,
            chunksize=chunksize,
            dtype=str,
        )
        for chunk in reader:
            chunk.columns = chunk.columns.str.strip()
            labels = chunk[LABEL_COLUMN].astype(str).str.strip()
            # Some CIC-IDS2018 files repeat the header row mid-file.
            chunk = chunk[labels != LABEL_COLUMN]
            labels = labels[labels != LABEL_COLUMN]
            if chunk.empty:
                continue
            part = pd.DataFrame(clean_features(chunk, headers), columns=headers)
            part[LABEL_COLUMN] = labels.to_numpy()
            part["_key"] = rng.random(len(part))
            for label, group in part.groupby(LABEL_COLUMN, sort=False):
                counts[label] = counts.get(label, 0) + len(group)
                merged = pd.concat([kept[label], group]) if label in kept else group
                if max_per_class and len(merged) > max_per_class:
                    merged = merged.nsmallest(max_per_class, "_key")
                kept[label] = merged

    if not kept:
        raise ValueError(f"No labelled rows found in {data_dir}")
    data = pd.concat(kept.values(), ignore_index=True).sort_values("_key", kind="stable")
    X = data[headers].to_numpy(dtype=np.float32)
    y = data[LABEL_COLUMN].to_numpy(dtype=str)
    return X, y, dict(sorted(counts.items()))
