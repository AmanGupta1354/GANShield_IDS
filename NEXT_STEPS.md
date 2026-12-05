# GANShield IDS — remaining work and handoff

A prioritized to-do list for the next person (or the next Claude Code session)
to take this project from "working demo" to "solid project". Each item says
**what**, **why**, **where** (files), and **how to start**. Read
[FULL_DETAIL.md](FULL_DETAIL.md) first for how the whole system fits together,
and [DEMO_ATTACK.md](DEMO_ATTACK.md) for the attack-demo lab.

Status as of this handoff: UI redesigned, core bugs fixed. On the
`next-steps-hardening` branch: all of Priority 0 is done, plus
`ml/check_model.py`, `test_geo.py`, frontend unit tests and CI. 53 backend
tests and 16 frontend tests pass. Items marked **✅ Done** below are complete.

> **Fixed: the model/encoder mismatch.** The bundled model has 15 output
> classes, but the shipped `label_encoder.pkl` named only 12 (including
> SFTP-BruteForce, which isn't a CSE-CIC-IDS2018 label), so most attack
> verdicts were mislabelled; classes 12–14 used to crash whole batches.
> `ml/rebuild_encoder.py` rebuilt the encoder from the 15 CSE-CIC-IDS2018
> labels in `LabelEncoder` order, after checking the order against the model
> itself: a port-22 change boosts class 14 (SSH-Bruteforce), port 21 boosts
> 9/11 (SlowHTTPTest/FTP-BruteForce, identical in that dataset), and UDP
> boosts class 5 (LOIC-UDP). CI re-runs these checks. Confirm with real
> metrics once the dataset is available (`ml/test.py --model Backend/model/...`).

---

## How to start (every session)

```powershell
cd C:\IPD\GANShield_IDS
```
```powershell
git checkout main; git pull
```
```powershell
npm install
```

Run the two servers (two terminals). The backend **must** start from inside
`Backend/`:

```powershell
cd C:\IPD\GANShield_IDS\Backend; conda activate ipd; python -m uvicorn main:app --host 127.0.0.1 --port 8000
```
```powershell
cd C:\IPD\GANShield_IDS; npm run dev
```

Checks before and after any change:

```powershell
cd C:\IPD\GANShield_IDS\Backend; conda activate ipd; python -m pytest tests -q
```
```powershell
cd C:\IPD\GANShield_IDS; npm run lint; npm run build
```

Work on a branch, not `main`. If Vite shows "Outdated Optimize Dep", delete
`node_modules\.vite` and restart the dev server.

---

## Priority 0 — correctness and safety (do these first)

### 0.1 Protect or remove the open ingest endpoints — ✅ Done
- **Done:** both routes now require a JWT; batches are capped at 1000 flows.
- **What:** `/predict/live` and `/predict/live/batch` require no auth, so
  anyone who can reach the API can insert fake flow rows into the DB.
- **Why:** it lets an attacker poison the very data the dashboard shows. Fine
  on loopback, not fine the moment you bind `0.0.0.0` (which the attack demo
  and any real deployment do).
- **Where:** `Backend/main.py` (the two `predict_live*` routes). The live
  pipeline calls `pipeline.ingest_rows()` **in-process** now, so these HTTP
  routes aren't needed by capture at all — check `pcap_watcher.py` and confirm
  nothing else posts to them, then either delete them or add
  `Depends(get_current_user)` / an internal API key.
- **How to start:** `grep -rn "predict/live" src Backend` to confirm no caller
  depends on them, then gate or remove.

### 0.2 Enforce log retention (`REQUEST_LOG_MAX_ROWS` is dead code) — ✅ Done
- **Done:** `request_logs` is trimmed to `REQUEST_LOG_MAX_ROWS` every 100
  inserts (successful requests go before errors). `flow_logs` has separate
  caps, `FLOW_LOG_MAX_BENIGN_ROWS` and `FLOW_LOG_MAX_ATTACK_ROWS`, applied after each ingest.
- **What:** `settings.REQUEST_LOG_MAX_ROWS` (default 5000) is defined but
  **never used** — `request_logs` grows forever, and `flow_logs` only ever
  shrinks via the manual `DELETE /logs/benign`.
- **Why:** on a long demo or any real run the SQLite file grows without bound
  and `/stats` / `/logs` slow down.
- **Where:** `Backend/config.py:46`, `Backend/main.py` (`_persist_request_log`),
  `Backend/database.py`.
- **How to start:** after inserting a `RequestLog`, trim oldest rows beyond the
  cap (a periodic `DELETE ... WHERE id NOT IN (SELECT id ... ORDER BY id DESC
  LIMIT N)`), and add a `flow_logs` retention policy (age- or count-based).
  Add a test.

### 0.3 Require a real `SECRET_KEY` outside local dev — ✅ Done
- **Done:** startup fails when `SECRET_KEY` is the default and `DEBUG=false`.
  See `Backend/.env.example`.
- **What:** the JWT signing key defaults to a public constant
  (`DEFAULT_SECRET_KEY`). There's a startup warning now, but it still runs.
- **Why:** anyone with the repo can forge a login token.
- **Where:** `Backend/config.py`, `Backend/auth.py`, `Backend/main.py`.
- **How to start:** refuse to start (or require an explicit `DEBUG=true`) when
  `SECRET_KEY == DEFAULT_SECRET_KEY` and `DEBUG` is false. Document putting a
  real key in `Backend/.env`.

### 0.4 Add a LICENSE file — ✅ Done
- **Done:** MIT `LICENSE` added (holder: "The GANShield IDS authors"; edit if
  you want named authors).
- **What:** the README shows an MIT badge, but there is no `LICENSE` file.
- **Why:** "open source" with no license file is legally "all rights reserved".
- **How to start:** add an MIT `LICENSE` with the authors/year, or change the
  badge to match whatever license you actually want.

---

## Priority 1 — the machine-learning story (this is a research project)

### 1.1 Fill in the training/eval scripts (currently placeholders)
- **What:** `ml/train.py`, `ml/test.py`, `ml/check_model.py` just print "not
  configured yet". There is no reproducible way to rebuild the model.
- **Why:** for a research project the model has to be reproducible, and a mentor
  will ask "how was it trained and how good is it?"
- **Where:** `ml/`. The model contract is fixed by `FEATURE_COLUMNS` in
  `Backend/predictor.py` (78 features, exact order) and the class
  `LabelEncoder` (see the mismatch note at the top).
- **Progress:** ✅ scripts done. `ml/train.py` (chunked CSV loading,
  per-class downsampling, stratified split, early stopping) and `ml/test.py`
  (per-class metrics, detection/false-positive rate, confusion matrix ->
  `ml/REPORT.md`) are implemented and tested end to end on synthetic CSVs
  (`ml/tests/`). **Remaining:** download CSE-CIC-IDS2018 and actually run
  `python ml/train.py --data-dir <csvs>` then `python ml/test.py` (see 1.2).
- **How to start:** `check_model.py` is the easy win — load
  `Backend/model/xgb_IDS_model.json` + `label_encoder.pkl` and print the
  classes, feature count, and basic tree stats. Then `train.py`: document where
  to get CSE-CIC-IDS2018, the preprocessing to the 78 columns, the train/test
  split, and `model.save_model(...)` + pickled encoder. `test.py`: a
  classification report + confusion matrix on a held-out split. These scripts
  need pandas/scikit-learn/xgboost (heavier than the server `requirements.txt`)
  — give `ml/` its own `requirements.txt`.

### 1.2 Report real model metrics
- **Ready to run:** once the dataset is downloaded:
  `python ml/train.py --data-dir <csvs>` -> `python ml/test.py` writes
  `ml/REPORT.md`. To score the *bundled* model instead:
  `python ml/test.py --model Backend/model/xgb_IDS_model.json --encoder Backend/model/label_encoder.pkl --data-dir <csvs>`
  (that also reveals whether the bundled encoder's labels are right).
- **What:** there are no published accuracy/precision/recall/F1 numbers per
  class.
- **Why:** "it detects attacks" means nothing without a confusion matrix.
- **How to start:** once 1.1 runs, save a `ml/REPORT.md` with per-class metrics
  and the confusion matrix, and link it from the README / About page.

### 1.3 Handle the train/live domain gap — option (b) ✅ done
- **Done:** attack verdicts below `SUSPICIOUS_CONFIDENCE` (default 0.6) get
  `is_suspicious=true` (new `flow_logs` column, added automatically to old
  databases) and are shown as `Suspicious (<class>)`. The stored label stays
  the plain class, so stats group them with confident hits; they still count
  as attacks. Tune the
  threshold once you see real confidence values. Option (a), fine-tuning on
  your own labelled lab captures, is the real fix: `ml/train.py` accepts any
  labelled CICFlowMeter CSVs, including `Backend/flow_output/` files you label.
- **What:** the model was trained on CSE-CIC-IDS2018, a different network than
  your loopback/LAN. Live floods may be mislabelled (wrong class or Benign),
  and normal traffic may false-positive. (You'll see this in the attack demo.)
- **Why:** it's the single biggest "why didn't it detect it correctly" risk.
- **How to start (options, pick one):** (a) capture your own labelled benign +
  attack flows from the DEMO_ATTACK lab and fine-tune / recalibrate; (b) add a
  confidence threshold so low-confidence attack calls show as "suspicious"
  rather than a hard label; (c) at minimum, document the gap honestly on the
  About page (partly done).

---

## Priority 2 — testing

### 2.1 Add frontend tests — ✅ Done (helpers)
- **Done:** `npm test` runs `src/lib/__tests__/*.test.js` with Node's built-in
  runner (no extra deps) and covers `format.js`, `errors.js` (`describeError`)
  and `traffic.js` (`buildTraffic`). Component tests would still need
  Vitest + Testing Library + jsdom.
- **What:** no Vitest/Jest/Testing-Library setup; `package.json` has no `test`
  script.
- **Why:** the whole UI is untested; regressions in parsing/formatting will go
  unnoticed.
- **Where:** start with pure logic — `src/lib/format.js` (`parseTs`, `fmtPct`,
  `fmtNum`), `src/services/api.js` (`describeError`), and the dashboard's
  `buildTraffic` bucketing.
- **How to start:** `npm i -D vitest @testing-library/react @testing-library/jest-dom jsdom`,
  add `"test": "vitest"` to `package.json`, and write a few `*.test.js` for the
  helpers before touching components.

### 2.2 Grow backend coverage — ✅ Done
- **Done:** `test_geo.py`, `test_retention.py`, `test_predictor.py`,
  `test_packet_capture.py` (`resolve_interface`), `test_pcap_watcher.py`
  (rotation, attack archival, conversion errors) and `test_auth.py` (expired,
  forged, subject-less and unknown-user tokens, wrong password, >72-byte
  passwords). 76 backend tests.
- **What:** 19 tests exist (good), but gaps remain: `geo.py` (private-IP
  detection, API fallback), `packet_capture.resolve_interface`, the file
  rotation/archival in `pcap_watcher.py`, and auth edge cases (expired token,
  wrong password).
- **Where:** `Backend/tests/`. Pattern is set in `conftest.py` (temp SQLite,
  real model).
- **How to start:** add `test_geo.py` first — it's pure and needs no capture.

### 2.3 Continuous integration — ✅ Done
- **Done:** `.github/workflows/ci.yml` runs backend pytest, frontend
  lint/test/build, and `check_model.py` (non-blocking until the encoder is fixed).
- **What:** no `.github/workflows/`. Nothing runs tests/lint on push.
- **Why:** CI is what keeps the above from rotting.
- **How to start:** one workflow with two jobs — backend (`pip install -r
  Backend/requirements.txt`, `pytest`) and frontend (`npm ci`, `npm run lint`,
  `npm run build`). Pin Python 3.11.

---

## Priority 3 — backend robustness

### 3.1 Capture resilience and status surfacing — ✅ Done
- **Done:** `/capture/status` returns `last_error` and the dashboard shows it
  under the status line (including when capture stopped itself).
- **What:** capture stops itself after 5 consecutive sniff errors
  (`packet_capture.py`) but the dashboard won't say *why* it stopped.
- **How to start:** expose the last capture error in `/capture/status` and show
  it in the status line.

### 3.2 WebSocket auth and backpressure — ✅ Done
- **Done:** clients must send `{"type":"auth","token":…}` first (closed
  with 1008 otherwise); each client has a bounded queue that drops its oldest
  messages, so a slow client can't stall the broadcast.
- **What:** `/ws/live` is unauthenticated and broadcasts to everyone; under a
  heavy flood the broadcast loop can fall behind.
- **How to start:** require a token on connect; drop/coalesce messages when a
  client is slow.

### 3.3 Config hardening — ✅ Done
- **Done:** origins come from `CORS_ORIGINS` in settings, and
  `PUT /capture/ports` (dashboard "Ports" field) changes the monitored ports
  while capture is stopped. Runtime only; set `MONITORED_PORTS` in `.env` to
  persist.
- **What:** CORS origins are hardcoded in `main.py`; `MONITORED_PORTS` and the
  capture interface are only settable via `.env`/restart.
- **How to start:** move CORS origins to settings; consider a settings endpoint
  (auth-only) to change monitored ports without a restart.

---

## Priority 4 — frontend polish

### 4.1 Accessibility pass on the new UI — ✅ Code-level pass done
- **Done:** WCAG AA contrast fixes for `ink-faint`, attack/benign badges
  (computed from the tokens, both themes); a `--focus` token so focus rings
  reach 3:1 in light mode; keyboard-operable flow-log rows; a text summary on
  the traffic chart. Already fine: labels, `scope="col"`, icon-button names,
  reduced motion (CSS + build intro). Still worth a manual screen-reader and
  axe run in a browser.
- **What:** the redesign hasn't had a full a11y check (contrast on glass panels,
  focus order, the canvas logo and 3D cylinder for keyboard/reduced-motion,
  chart/table semantics).
- **How to start:** run the `design:accessibility-review` skill (or axe
  DevTools) against each page; the cylinder already has arrow-key support and
  the logo already respects reduced motion — verify and fill gaps.

### 4.2 GT Super font
- **What:** GT Super is licensed and not bundled; everyone without it sees
  Fraunces (the fallback, which is fine).
- **How to start:** if you buy the web licence, drop the `.woff2` files in
  `public/fonts/` and add a `url(...)` src to the `@font-face` rule at the top
  of `src/index.css`. Otherwise leave it — Fraunces looks good.

### 4.3 Dashboard data volume — ✅ Done
- **Done:** `/logs?after_id=N` returns only newer rows (limit capped at
  5000); the dashboard polls incrementally and merges into a 5000-row window,
  doing a full reload only on first load and Refresh / Clear benign.
- **What:** `useLiveDetection` polls `/logs?limit=5000` every 10 s and keeps all
  of it in memory; fine for a demo, heavy as the DB grows.
- **How to start:** paginate the flow log, or cap/scroll it server-side; pairs
  well with the retention work in 0.2.

### 4.4 Geolocation provider — ✅ Done
- **Done:** `GEO_PROVIDER` = `ip-api` (default) | `maxmind` (local GeoLite2
  `.mmdb` at `GEOIP_DB_PATH`, `pip install geoip2`) | `none`. Get the free
  GeoLite2-City database from maxmind.com (free account).
- **What:** `geo.py` uses the free `ip-api.com` over HTTP (rate-limited, no
  key). Fine for a demo, not for volume.
- **How to start:** make the provider configurable; consider a local MaxMind
  GeoLite2 database for offline/rate-limit-free lookups.

---

## Priority 5 — deployment and docs

### 5.1 Dockerize — ✅ Done (built in CI)
- **Done:** `Backend/Dockerfile` (non-root, SQLite on `/data`), root
  `Dockerfile` (Vite build -> nginx), `docker-compose.yml`, and
  `docker-compose.capture.yml` for Linux hosts. The images were not built
  locally (Docker Desktop wasn't running); the CI `docker` job builds both.
- **What:** no `Dockerfile` / `docker-compose.yml`. Setup is manual.
- **How to start:** one container for the backend (note: packet capture needs
  host networking + `NET_RAW`, so capture may be limited in a container — the
  REST/ML/API parts containerize cleanly), one static build for the frontend,
  and a compose file. Document the capture caveat.

### 5.2 Production frontend config — ✅ Documented
- **Done:** README "Docker" section covers the build-time API URL and
  `CORS_ORIGINS`.
- **What:** `VITE_API_URL`/`VITE_WS_URL` are baked at build time; CORS is
  hardcoded. A deployed frontend needs its real API origin.
- **How to start:** document the prod build (`npm run build` → serve `dist/`)
  and the matching backend CORS entry.

---

## Quick wins (an hour or less each)

- Add the `LICENSE` file (0.4).
- Implement `ml/check_model.py` (1.1, first half).
- Add `test_geo.py` (2.2).
- Enforce `REQUEST_LOG_MAX_ROWS` (0.2, request_logs half).
- Add the CI workflow (2.3).

## Suggested order

1. Priority 0 (safety) — small, high impact.
2. The ML quick wins (`check_model.py`, then `train.py`/`test.py` + a metrics
   report) — this is the heart of a research project.
3. Frontend test harness + CI, so everything after is guarded.
4. Backend robustness and frontend polish as time allows.
5. Dockerize / deployment last.

---

## Gotchas the next session should know

- **Start the backend from `Backend/`.** It uses flat imports and reads `.env`
  from the current directory; starting from the repo root crashes on the
  frontend's `VITE_*` vars.
- **Use the `ipd` conda env (Python 3.11).** The pinned numpy/pydantic have no
  Python 3.13 wheels.
- **Loopback vs real adapter.** Capture defaults to the Npcap Loopback adapter
  (sees only same-machine traffic). To see other devices, pick a physical
  adapter on the dashboard — see DEMO_ATTACK.md.
- **Runtime output is git-ignored.** `Backend/ganshield.db`,
  `Backend/pcap_output/`, `Backend/flow_output/`, `Backend/attack_log/` are
  recreated by the app; don't commit them.
- **Slow attacks lag.** Flows only count once they complete, so Slowloris looks
  quiet until connections close (lower `PCAP_FLUSH_INTERVAL_S` to help).
