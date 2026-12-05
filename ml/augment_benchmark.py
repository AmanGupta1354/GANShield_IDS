"""Benchmark GAN augmentation for the IDS, and train the final model.

Uses the GANShield GAN project's outputs (ganshield_gan_wip/): the streaming
training subset (real attack flows), the two raw CSE-CIC-IDS2018 days
(Benign + web attacks) and the CTGAN / TableGAN augmented CSVs. Every arm is
the same production-style XGBoost; only the training data differs.

Protocols (both leak-free):
  cross_day  train on the subset (+ synthetic rows) + Friday-23-02 Benign;
             test on Thursday-22-02 (Benign + Brute Force Web / XSS / SQL
             Injection), a day the GANs never saw.
  split      stratified 70/30 split of the real data, all classes. Only arms
             built from the training fold (real, ros, smote) are scored: the
             existing GAN CSVs were fit on every real row, so their samples
             near-copy split test rows.

Arms: real; + rows from each augmented CSV; + random oversampling (ros) and
SMOTE adding the same number of rows per class as the GANs.

Usage (from the repo root):
    python ml/augment_benchmark.py --gan-dir ../ganshield_gan_wip
    python ml/augment_benchmark.py --gan-dir ../ganshield_gan_wip --final ctgan_e300
"""

import argparse
import json
import pickle
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import precision_recall_fscore_support
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data import clean_features, load_csv_headers  # noqa: E402

ML_DIR = Path(__file__).resolve().parent
BENIGN = "Benign"
# Raw CSE-CIC-IDS2018 label -> the canonical names the GAN project uses.
RAW_TO_CANONICAL = {
    "Benign": "Benign",
    "Brute Force -Web": "Brute Force Web",
    "Brute Force -XSS": "Brute Force XSS",
    "SQL Injection": "SQL Injection",
}
GAN_SETS = {
    "ctgan_e300": "augmented_ctgan_fixed_e300.csv",
    "ctgan_e150": "augmented_ctgan_fixed_e150.csv",
    "tablegan_e300": "augmented_tablegan_fixed_e300.csv",
}
WEB_CLASSES = ["Brute Force Web", "Brute Force XSS", "SQL Injection"]


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ── Data ───────────────────────────────────────────────────────────────────────

class Data:
    """Real and synthetic flows as float32 matrices in serving column order."""

    def __init__(self, gan_dir: Path, benign_train: int, benign_test: int, seed: int = 42,
                 drop_labels=()):
        self.headers = load_csv_headers()
        self.drop_labels = tuple(drop_labels)
        self.port_col = self.headers.index("Dst Port")
        processed, raw = gan_dir / "data" / "processed", gan_dir / "data" / "raw"
        rng = np.random.default_rng(seed)

        sub = pd.read_csv(processed / "streaming_training_subset.csv")
        sub = sub[~sub["Label"].isin(drop_labels)]
        self.X_sub, self.y_sub = self._prep(sub), sub["Label"].astype(str).to_numpy()
        # The subset was winsorised by the GAN project's preprocessing. Clip
        # every other real row to its per-column range so processing
        # differences can't become a shortcut feature. For tree models this
        # matches serving: split thresholds lie inside this range.
        self.lo, self.hi = self.X_sub.min(axis=0), self.X_sub.max(axis=0)

        fri = self._read_day(raw / "Friday-23-02-2018_TrafficForML_CICFlowMeter.csv")
        thu = self._read_day(raw / "Thursday-22-02-2018_TrafficForML_CICFlowMeter.csv")
        fri_b, thu_b = fri[fri.Label == BENIGN], thu[thu.Label == BENIGN]
        pick = lambda df, n: df.iloc[rng.choice(len(df), min(n, len(df)), replace=False)]  # noqa: E731
        self.X_ben_fri = self._prep(pick(fri_b, benign_train), clip=True)
        self.X_ben_thu = self._prep(pick(thu_b, benign_test), clip=True)
        thu_web = thu[thu.Label != BENIGN]
        thu_web = thu_web[~thu_web["Label"].map(RAW_TO_CANONICAL).isin(drop_labels)]
        self.X_thu_web = self._prep(thu_web, clip=True)
        self.y_thu_web = thu_web["Label"].map(RAW_TO_CANONICAL).to_numpy()

        self.synth = {}
        for name, fname in GAN_SETS.items():
            path = processed / fname
            if not path.exists():
                continue
            df = pd.read_csv(path)
            df = df[df["is_synthetic"].astype(bool) & ~df["Label"].isin(drop_labels)]
            self.synth[name] = (self._prep(df), df["Label"].astype(str).to_numpy())

        first = next(iter(self.synth.values()), None)
        labels, counts = np.unique(first[1], return_counts=True) if first else ([], [])
        self.extra_per_class = dict(zip(labels, (int(c) for c in counts)))
        self.classes = sorted(set(self.y_sub) | {BENIGN})
        log(f"subset {len(self.y_sub):,} rows, {len(self.classes)} classes; "
            f"Benign train {len(self.X_ben_fri):,}, test {len(self.X_ben_thu):,}; "
            f"Thursday web attacks {len(self.y_thu_web)}; synthetic sets {list(self.synth)}")

    def _read_day(self, path: Path) -> pd.DataFrame:
        df = pd.read_csv(path, usecols=self.headers + ["Label"], dtype=str)
        df = df[df.Label != "Label"]  # repeated header rows
        return df[df.Label.isin(RAW_TO_CANONICAL)]

    def _prep(self, df: pd.DataFrame, clip: bool = False) -> np.ndarray:
        X = clean_features(df, self.headers)  # NaN/Inf/junk -> 0, as served
        X[:, self.port_col] = np.round(X[:, self.port_col])
        if clip:
            X = np.clip(X, self.lo, self.hi)
        return X


# ── Augmentation arms ──────────────────────────────────────────────────────────

def augment(arm: str, X: np.ndarray, y: np.ndarray, data: Data, seed: int):
    """Return (X, y) for the training fold plus that arm's extra rows."""
    if arm == "real":
        return X, y
    if arm in data.synth:
        Xs, ys = data.synth[arm]
        return np.vstack([X, Xs]), np.concatenate([y, ys])
    rng = np.random.default_rng(seed)
    if arm == "ros":
        parts_X, parts_y = [X], [y]
        for label, extra in data.extra_per_class.items():
            idx = np.flatnonzero(y == label)
            if len(idx):
                take = rng.choice(idx, extra, replace=True)
                parts_X.append(X[take])
                parts_y.append(y[take])
        return np.vstack(parts_X), np.concatenate(parts_y)
    if arm == "smote":
        from imblearn.over_sampling import SMOTE
        present = {lbl: int((y == lbl).sum()) for lbl in data.extra_per_class}
        present = {lbl: n for lbl, n in present.items() if n >= 2}
        target = {lbl: n + data.extra_per_class[lbl] for lbl, n in present.items()}
        k = max(1, min(5, min(present.values()) - 1))
        Xr, yr = SMOTE(sampling_strategy=target, k_neighbors=k, random_state=seed).fit_resample(X, y)
        return Xr.astype(np.float32), yr
    raise ValueError(f"unknown arm {arm}")


# ── Model and metrics ──────────────────────────────────────────────────────────

def make_model(n_classes: int, seed: int, device: str) -> xgb.XGBClassifier:
    return xgb.XGBClassifier(
        objective="multi:softprob", num_class=n_classes, n_estimators=300, max_depth=8,
        learning_rate=0.1, subsample=0.9, colsample_bytree=0.9, tree_method="hist",
        device=device, random_state=seed, eval_metric="mlogloss",
    )


def fit_predict(Xtr, ytr, Xte, encoder, seed, device):
    model = make_model(len(encoder.classes_), seed, device)
    model.fit(Xtr, encoder.transform(ytr))
    return encoder.inverse_transform(model.predict(Xte).astype(int)), model


def scores(y_true, y_pred, focus):
    labels = sorted(set(y_true))
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, zero_division=0)
    per = {lbl: {"precision": pi, "recall": ri, "f1": fi, "support": int(si)}
           for lbl, pi, ri, fi, si in zip(labels, p, r, f, s)}
    focus = [c for c in focus if c in per]
    true_atk, pred_atk = y_true != BENIGN, y_pred != BENIGN
    return {
        "macro_f1": float(np.mean([per[c]["f1"] for c in labels])),
        "focus_f1": float(np.mean([per[c]["f1"] for c in focus])) if focus else float("nan"),
        "focus_recall": float(np.mean([per[c]["recall"] for c in focus])) if focus else float("nan"),
        "detection_rate": float(pred_atk[true_atk].mean()) if true_atk.any() else float("nan"),
        "benign_fpr": float(pred_atk[~true_atk].mean()) if (~true_atk).any() else float("nan"),
        "per_class": per,
    }


# ── Protocols ──────────────────────────────────────────────────────────────────

def run_cross_day(data, arms, seeds, device, encoder):
    X_real = np.vstack([data.X_sub, data.X_ben_fri])
    y_real = np.concatenate([data.y_sub, np.full(len(data.X_ben_fri), BENIGN)])
    X_te = np.vstack([data.X_ben_thu, data.X_thu_web])
    y_te = np.concatenate([np.full(len(data.X_ben_thu), BENIGN), data.y_thu_web])
    rows = []
    for arm in arms:
        for seed in seeds:
            Xtr, ytr = augment(arm, X_real, y_real, data, seed)
            pred, _ = fit_predict(Xtr, ytr, X_te, encoder, seed, device)
            s = scores(y_te, pred, WEB_CLASSES)
            log(f"cross_day {arm:14} seed {seed}: web F1 {s['focus_f1']:.3f} "
                f"recall {s['focus_recall']:.3f} benign FPR {s['benign_fpr']:.4f}")
            rows.append({"protocol": "cross_day", "arm": arm, "seed": seed, **s})
    return rows


def run_split(data, arms, seeds, device, encoder):
    X_real = np.vstack([data.X_sub, data.X_ben_fri])
    y_real = np.concatenate([data.y_sub, np.full(len(data.X_ben_fri), BENIGN)])
    focus = sorted(data.extra_per_class)
    rows = []
    for seed in seeds:
        Xtr, Xte, ytr, yte = train_test_split(
            X_real, y_real, test_size=0.3, stratify=y_real, random_state=seed)
        for arm in arms:
            Xa, ya = augment(arm, Xtr, ytr, data, seed)
            pred, _ = fit_predict(Xa, ya, Xte, encoder, seed, device)
            s = scores(yte, pred, focus)
            log(f"split     {arm:14} seed {seed}: macro F1 {s['macro_f1']:.4f} "
                f"focus F1 {s['focus_f1']:.4f}")
            rows.append({"protocol": "split", "arm": arm, "seed": seed, **s})
    return rows


# ── Report ─────────────────────────────────────────────────────────────────────

def summarise(rows):
    flat = pd.DataFrame([{k: v for k, v in r.items() if k != "per_class"} for r in rows])
    metrics = ["macro_f1", "focus_f1", "focus_recall", "detection_rate", "benign_fpr"]
    return flat.groupby(["protocol", "arm"])[metrics].agg(["mean", "std"])


def per_class_table(rows, protocol):
    out = {}
    for r in rows:
        if r["protocol"] != protocol:
            continue
        for label, m in r["per_class"].items():
            out.setdefault((r["arm"], label), []).append(m["f1"])
    df = pd.Series({k: np.mean(v) for k, v in out.items()}).unstack(level=1)
    return df


def write_report(rows, path: Path, data: Data):
    summ = summarise(rows)
    fmt = lambda m, s: f"{m:.4f} ± {0 if np.isnan(s) else s:.4f}"  # noqa: E731
    lines = [
        "# IDS augmentation benchmark",
        "",
        f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by `ml/augment_benchmark.py`.",
        "Same XGBoost (300 trees, depth 8) in every arm; mean ± std over seeds.",
        f"Synthetic rows added per class (every non-real arm): {data.extra_per_class}.",
        "",
    ]
    titles = {
        "cross_day": "## Cross-day (train Fri-23-02 + subset, test Thu-22-02; GANs never saw this day)",
        "split": "## In-distribution 70/30 split (all classes; GAN CSV arms excluded: leakage)",
    }
    for protocol in ["cross_day", "split"]:
        if protocol not in summ.index.get_level_values(0):
            continue
        sub = summ.loc[protocol]
        lines += [titles[protocol], "",
                  "| arm | macro F1 | focus F1 | focus recall | attack detection | benign FPR |",
                  "|---|---|---|---|---|---|"]
        for arm in sub.index:
            r = sub.loc[arm]
            lines.append("| " + " | ".join([arm] + [fmt(r[(m, "mean")], r[(m, "std")]) for m in
                         ["macro_f1", "focus_f1", "focus_recall", "detection_rate", "benign_fpr"]]) + " |")
        pc = per_class_table(rows, protocol)
        lines += ["", "Per-class F1 (mean over seeds):", "",
                  "| arm | " + " | ".join(pc.columns) + " |", "|---|" + "---|" * len(pc.columns)]
        for arm in pc.index:
            lines.append(f"| {arm} | " + " | ".join(f"{v:.3f}" for v in pc.loc[arm]) + " |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# ── Final model ────────────────────────────────────────────────────────────────

def train_final(data, arm, out: Path, device, encoder, seed=0):
    """Train on all real data (subset, both days' web attacks and Benign) plus
    the chosen arm's synthetic rows, and save serving artefacts."""
    X_real = np.vstack([data.X_sub, data.X_thu_web, data.X_ben_fri, data.X_ben_thu])
    y_real = np.concatenate([data.y_sub, data.y_thu_web,
                             np.full(len(data.X_ben_fri) + len(data.X_ben_thu), BENIGN)])
    Xtr, ytr = augment(arm, X_real, y_real, data, seed)
    log(f"final model: {arm}, {len(ytr):,} rows")
    model = make_model(len(encoder.classes_), seed, device)
    model.fit(Xtr, encoder.transform(ytr))
    model.set_params(device="cpu")  # the server predicts on CPU
    model.get_booster().feature_names = data.headers
    out.mkdir(parents=True, exist_ok=True)
    model.save_model(str(out / "xgb_IDS_model.json"))
    with open(out / "label_encoder.pkl", "wb") as f:
        pickle.dump(encoder, f)
    labels, counts = np.unique(ytr, return_counts=True)
    meta = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "augmentation": arm,
        "dropped_labels": list(data.drop_labels),
        "classes": [str(c) for c in encoder.classes_],
        "train_rows_per_class": {str(k): int(v) for k, v in zip(labels, counts)},
        "feature_headers": data.headers,
        "clip_range": {"lo": data.lo.tolist(), "hi": data.hi.tolist()},
        "params": make_model(len(encoder.classes_), seed, "cpu").get_params(),
        "versions": {"xgboost": xgb.__version__},
    }
    (out / "metadata.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
    log(f"saved model, encoder and metadata to {out}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--gan-dir", type=Path, required=True, help="path to ganshield_gan_wip")
    p.add_argument("--out", type=Path, default=ML_DIR / "artifacts" / "augment")
    p.add_argument("--protocols", nargs="+", default=["cross_day", "split"])
    p.add_argument("--arms", nargs="+", default=["real", "ctgan_e300", "ctgan_e150",
                                                 "tablegan_e300", "ros", "smote"])
    p.add_argument("--seeds", nargs="+", type=int, default=[0, 1, 2])
    p.add_argument("--benign-train", type=int, default=200_000)
    p.add_argument("--benign-test", type=int, default=100_000)
    p.add_argument("--device", default="cuda", help="cuda or cpu")
    p.add_argument("--final", help="train the final model with this arm instead of benchmarking")
    p.add_argument("--drop-labels", nargs="*", default=[],
                   help="leave these classes out entirely (e.g. Infiltration)")
    args = p.parse_args(argv)

    data = Data(args.gan_dir, args.benign_train, args.benign_test, drop_labels=args.drop_labels)
    encoder = LabelEncoder().fit(data.classes)
    args.out.mkdir(parents=True, exist_ok=True)

    if args.final:
        train_final(data, args.final, args.out / "final", args.device, encoder)
        return

    rows = []
    if "cross_day" in args.protocols:
        rows += run_cross_day(data, args.arms, args.seeds, args.device, encoder)
    if "split" in args.protocols:
        split_arms = [a for a in args.arms if a not in data.synth]
        rows += run_split(data, split_arms, args.seeds, args.device, encoder)
    (args.out / "results.json").write_text(json.dumps(rows, indent=1, default=float), encoding="utf-8")
    write_report(rows, args.out / "REPORT.md", data)
    log(f"wrote {args.out / 'REPORT.md'}")


if __name__ == "__main__":
    main()
