"""Replay recorded CSE-CIC-IDS2018 flows into a running GANShield server.

For demonstrations: it sends a mix of real attack and benign flows from the
dataset through the admin-only /predict/live/batch route, so the live model
classifies them and the dashboard fills in exactly as it would for captured
traffic. The processed dataset CSVs carry no IP addresses, so each attack
class is given its own "attacker" address in the lab subnet 192.168.50.0/24
(benign flows get random addresses in the same subnet). With SITE_LAT /
SITE_LON set in Backend/.env, the map places that subnet at the site.

Every replayed flow uses that subnet, so it can be removed afterwards with
--purge, leaving real captured flows untouched.

Usage (backend running, an admin account):
    python ml/replay_attacks.py --email you@example.com
    python ml/replay_attacks.py --per-class 40 --benign 200 --interval 2
    python ml/replay_attacks.py --purge
"""

import argparse
import getpass
import os
import random
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data import (  # noqa: E402
    BACKEND_DIR, REPO_ROOT, clean_features, load_csv_headers, load_feature_columns,
)

LAB_SUBNET = "192.168.50."
SERVER_IP = LAB_SUBNET + "1"
DEFAULT_DATA_DIR = REPO_ROOT.parent / "ganshield_gan_wip" / "data"

# Classes the deployed model serves, and the file each is drawn from.
# Thursday-22-02 is the day the model never trained on (web attacks + Benign);
# the other attacks come from the streaming training subset.
STREAMING_CLASSES = ["Bot", "DDoS", "DoS GoldenEye", "DoS Hulk",
                     "DoS SlowHTTPTest", "DoS Slowloris"]
THURSDAY_RENAME = {"Brute Force -Web": "Brute Force Web",
                   "Brute Force -XSS": "Brute Force XSS",
                   "SQL Injection": "SQL Injection"}


def load_samples(data_dir: Path, per_class: int, benign: int, seed: int) -> pd.DataFrame:
    headers = load_csv_headers()
    cols = headers + ["Label"]
    parts = []

    streaming = data_dir / "processed" / "streaming_training_subset.csv"
    print(f"Reading {streaming.name} ...")
    df = pd.read_csv(streaming, usecols=cols, low_memory=False)
    for label in STREAMING_CLASSES:
        rows = df[df["Label"] == label]
        parts.append(rows.sample(min(per_class, len(rows)), random_state=seed))

    thursday = data_dir / "raw" / "Thursday-22-02-2018_TrafficForML_CICFlowMeter.csv"
    print(f"Reading {thursday.name} (large, takes a little while) ...")
    web, ben = [], []
    for chunk in pd.read_csv(thursday, usecols=cols, chunksize=200_000, low_memory=False):
        chunk = chunk[chunk["Label"] != "Label"]  # repeated header lines in the raw file
        web.append(chunk[chunk["Label"].isin(THURSDAY_RENAME)])
        ben.append(chunk[chunk["Label"] == "Benign"].sample(frac=0.002, random_state=seed))
    web = pd.concat(web).replace({"Label": THURSDAY_RENAME})
    for label in THURSDAY_RENAME.values():
        rows = web[web["Label"] == label]
        parts.append(rows.sample(min(per_class, len(rows)), random_state=seed))
    ben = pd.concat(ben)
    parts.append(ben.sample(min(benign, len(ben)), random_state=seed))

    return pd.concat(parts).sample(frac=1, random_state=seed).reset_index(drop=True)


def to_payloads(df: pd.DataFrame, seed: int) -> tuple:
    """Build /predict/live/batch payloads, cleaned like the live pipeline."""
    matrix = clean_features(df, load_csv_headers())
    keys = load_feature_columns()
    rng = random.Random(seed)
    labels = sorted(set(df["Label"]) - {"Benign"})
    attacker_ip = {label: f"{LAB_SUBNET}{10 + i}" for i, label in enumerate(labels)}

    payloads = []
    for label, values in zip(df["Label"], matrix):
        features = dict(zip(keys, map(float, values)))
        payloads.append({
            "features": features,
            "src_ip": attacker_ip.get(label) or f"{LAB_SUBNET}{rng.randint(100, 199)}",
            "dst_ip": SERVER_IP,
            "src_port": rng.randint(49152, 65535),
            "dst_port_info": int(features["dst_port"]),
            "protocol": str(int(features["protocol"])),
        })
    return payloads, attacker_ip


def login(api: str, email: str, password: str) -> str:
    resp = requests.post(f"{api}/auth/login", data={"username": email, "password": password}, timeout=10)
    if resp.status_code != 200:
        sys.exit(f"Login failed ({resp.status_code}): {resp.text}")
    return resp.json()["access_token"]


def purge(db_path: Path) -> None:
    with sqlite3.connect(db_path) as conn:
        n = conn.execute("DELETE FROM flow_logs WHERE src_ip LIKE ?", (LAB_SUBNET + "%",)).rowcount
    print(f"Removed {n} replayed flows ({LAB_SUBNET}0/24) from {db_path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--email", default=os.environ.get("GANSHIELD_EMAIL"))
    ap.add_argument("--password", default=os.environ.get("GANSHIELD_PASSWORD"),
                    help="admin password (prompted if omitted)")
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    ap.add_argument("--per-class", type=int, default=20, help="flows per attack class")
    ap.add_argument("--benign", type=int, default=100, help="benign flows")
    ap.add_argument("--batch-size", type=int, default=15, help="flows per request")
    ap.add_argument("--interval", type=float, default=3.0, help="seconds between requests")
    ap.add_argument("--seed", type=int, default=None,
                    help="sample seed (default: a new random sample every run)")
    ap.add_argument("--purge", action="store_true", help="delete previously replayed flows and exit")
    ap.add_argument("--db", type=Path, default=BACKEND_DIR / "ganshield.db")
    args = ap.parse_args()

    if args.purge:
        purge(args.db)
        return

    email = args.email or input("Admin email: ")
    password = args.password or getpass.getpass("Admin password: ")
    token = login(args.api, email, password)

    if args.seed is None:
        args.seed = random.randrange(1_000_000)
    print(f"Sample seed {args.seed} (rerun with --seed {args.seed} to send the same flows)")
    df = load_samples(args.data_dir, args.per_class, args.benign, args.seed)
    payloads, attacker_ip = to_payloads(df, args.seed)
    print("\nLab attacker addresses:")
    for label, ip in attacker_ip.items():
        print(f"  {ip:<16} {label}")
    print(f"\nReplaying {len(payloads)} flows to {args.api} "
          f"({args.batch_size} every {args.interval:g}s) ...")

    headers = {"Authorization": f"Bearer {token}"}
    sent = 0
    for i in range(0, len(payloads), args.batch_size):
        batch = payloads[i:i + args.batch_size]
        resp = requests.post(f"{args.api}/predict/live/batch", json=batch, headers=headers, timeout=30)
        if resp.status_code != 200:
            sys.exit(f"Ingest failed ({resp.status_code}): {resp.text}")
        sent += resp.json().get("processed", 0)
        print(f"  {sent}/{len(payloads)} sent", end="\r")
        if i + args.batch_size < len(payloads):
            time.sleep(args.interval)
    print(f"\nDone: {sent} flows classified. Remove them later with: python ml/replay_attacks.py --purge")


if __name__ == "__main__":
    main()
