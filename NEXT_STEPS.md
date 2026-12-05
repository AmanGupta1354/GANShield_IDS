# GANShield IDS: what's left

Everything from the original handoff list is done except the items below.
For how the system fits together, see [README.md](README.md); for the
attack-demo lab, see [DEMO_ATTACK.md](DEMO_ATTACK.md).

---

## How to start (every session)

From the repo root:

```powershell
git checkout main; git pull; npm install
```

Backend (Python 3.11, from inside `Backend/`; see the gotchas below):

```powershell
cd Backend; conda activate ipd; python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Frontend (second terminal, repo root):

```powershell
npm run dev
```

Checks before and after any change (CI runs the same on every push):

```powershell
cd Backend; python -m pytest tests -q
```
```powershell
npm run lint; npm test; npm run build
```
```powershell
python -m pytest ml/tests -q; python ml/check_model.py
```

Work on a branch, not `main`.

---

## 1. Model work (paused on purpose)

The tooling is ready; what's missing is running it on real data.

### 1.1 Measure the bundled model
- **What:** there are no real per-class accuracy numbers yet.
- **How:** download CSE-CIC-IDS2018 ("Processed Traffic Data for ML
  Algorithms" CSVs, from https://www.unb.ca/cic/datasets/ids-2018.html), then:
  `python ml/test.py --model Backend/model/xgb_IDS_model.json --encoder Backend/model/label_encoder.pkl --data-dir <csvs>`
  That writes `ml/REPORT.md` (per-class precision/recall/F1, attack detection
  and false-positive rates, confusion matrix). Link it from the README and
  About page.
- **Why it also matters:** it confirms the rebuilt 15-class label encoder.
  The original encoder named only 12 classes and was wrong. The new mapping
  was inferred from the model's own behaviour (`ml/rebuild_encoder.py`
  re-checks it in CI), which is strong evidence but not proof.

### 1.2 Retrain reproducibly (optional)
- `python ml/train.py --data-dir <csvs>` trains with the server's exact
  feature order and cleaning, writes `ml/artifacts/`, and `--install` copies
  the model and encoder into `Backend/model/`. Then run `ml/test.py`.

### 1.3 Close the train/live domain gap
- The model learned CSE-CIC-IDS2018's network, not yours, so live traffic can
  be mislabelled. Low-confidence attack calls are already flagged as
  "Suspicious" (`SUSPICIOUS_CONFIDENCE`, default 0.6).
- The real fix: capture labelled benign and attack flows in the DEMO_ATTACK
  lab (`Backend/flow_output/*.csv` have the right columns; add a `Label`
  column), add them to the training CSVs, retrain, and tune the threshold
  from real confidence values.

---

## 2. Other things to do

### 2.1 Check the recent UI changes in a browser
These are covered by tests and lint but haven't been clicked through:
the sign-up invite-code field and view-only dashboard for non-admins, the
Ports field, keyboard navigation of flow-log rows (Tab, Enter), and the
"Suspicious (…)" labels.

### 2.2 Browser accessibility check
The code-level pass is done (contrast, focus rings, keyboard rows, chart
summary). Still worth running axe DevTools and a screen reader (NVDA) over
each page.

### 2.3 Run the Docker setup once locally
CI builds both images, but they haven't been run end to end:
`SECRET_KEY=... docker compose up --build`, then sign up at
http://localhost:8080 and confirm the dashboard loads.

### 2.4 Update or remove `CLAUDE.md` (local only)
The untracked `CLAUDE.md` (the old `FULL_DETAIL.md`) is out of date: it still
says 77 features, 12 classes, open sign-up and unauthenticated ingest. Either
refresh it from the README or delete it, and decide whether the
`FULL_DETAIL.md` deletion should be committed.

### 2.5 GT Super font (only if licensed)
Fraunces is the free fallback and looks fine. If you buy the GT Super web
licence, put the `.woff2` files in `public/fonts/` and add a `url(...)` src
to the `@font-face` rule at the top of `src/index.css`.

### 2.6 Keep dependencies current
`.github/workflows/audit.yml` runs `pip-audit` and `npm audit` every Monday
and on dependency changes. When it fails, bump the flagged package, run the
checks above and push. (Last cleared: Dec 2026, which moved FastAPI to
0.165 / Starlette 1.10, pydantic to 2.14, and python-jose to PyJWT.)

### 2.7 Known limits (no action planned)
- Accounts: the first sign-up is the admin; later sign-ups need
  `INVITE_CODE` and are view-only. There's no UI to promote users; do it in
  SQLite (`UPDATE users SET is_admin = 1 WHERE email = '...'`).
- The login rate limit and monitored-port changes are in memory: they reset
  when the server restarts (set `MONITORED_PORTS` in `Backend/.env` to keep
  ports).
- Flow statistics can't see payloads, so content attacks (an SQL injection
  string in a POST body) are invisible to the model by design.

---

## Gotchas

- **Start the backend from `Backend/`.** It uses flat imports and reads
  `.env` from the current directory; starting from the repo root crashes on
  the frontend's `VITE_*` variables.
- **Use Python 3.11** (the `ipd` conda env). The pinned numpy/pydantic have no
  Python 3.13 wheels.
- **`SECRET_KEY`:** with `DEBUG=false` the server refuses to start on the
  built-in key. Copy `Backend/.env.example` to `Backend/.env` and set one.
- **Loopback vs real adapter.** Capture defaults to the Npcap Loopback adapter
  (same-machine traffic only). To see other devices, pick a physical adapter on
  the dashboard. See DEMO_ATTACK.md.
- **Runtime output is git-ignored.** `Backend/ganshield.db`,
  `Backend/pcap_output/`, `Backend/flow_output/`, `Backend/attack_log/` and
  `ml/artifacts/` are recreated as needed; don't commit them.
- **Old databases** gain new columns (`is_suspicious`, `is_admin`)
  automatically at startup, and the oldest account becomes the admin. Rows
  stored before the encoder fix keep their old (wrong) labels; clear them for a
  clean start.
- **Slow attacks lag.** Flows only count once they complete, so Slowloris
  looks quiet until connections close (lower `PCAP_FLUSH_INTERVAL_S` to help).
- **Vite "Outdated Optimize Dep":** delete `node_modules\.vite` and restart
  the dev server.
