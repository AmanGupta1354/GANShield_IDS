# GANShield IDS: Full Project Study and Run Guide

> A complete walkthrough of what GANShield IDS is, how every part works, and how to run it on your own machine.
> First written after reading the whole codebase and running it end to end on localhost (Windows 11, 4 Dec 2026).
> Updated 5 Dec 2026 for the hardening work (accounts and roles, retention, Docker, CI, dependency upgrades) and the new GAN-augmented model.
> What is still to do lives in [NEXT_STEPS.md](NEXT_STEPS.md).

Repository: https://github.com/AmanGupta1354/GANShield_IDS

---

## Table of contents

1. [What the project is](#1-what-the-project-is)
2. [Quick start (the short version)](#2-quick-start-the-short-version)
3. [Architecture at a glance](#3-architecture-at-a-glance)
4. [Technology stack](#4-technology-stack)
5. [Folder structure](#5-folder-structure)
6. [Backend in depth](#6-backend-in-depth)
7. [Machine-learning model](#7-machine-learning-model)
8. [Frontend in depth](#8-frontend-in-depth)
9. [Data flow, step by step](#9-data-flow-step-by-step)
10. [Database schema](#10-database-schema)
11. [REST and WebSocket API reference](#11-rest-and-websocket-api-reference)
12. [Configuration](#12-configuration)
13. [Detailed setup and run guide](#13-detailed-setup-and-run-guide)
14. [Using the application](#14-using-the-application)
15. [Testing and CI](#15-testing-and-ci)
16. [Troubleshooting](#16-troubleshooting)
17. [Known limitations](#17-known-limitations)
18. [Which network is being monitored](#18-which-network-is-being-monitored)
19. [Glossary](#19-glossary)

---

## 1. What the project is

**GANShield IDS** is a full-stack, AI-powered **Intrusion Detection System** built as part of the GANShield research project at DJSCE (Mumbai University).

It watches the network traffic that reaches **this application's own port(s)** (by default, TCP port 8000, where the backend API runs). It then:

1. **Captures** raw packets with Scapy (through Npcap on Windows).
2. **Groups** the packets into network *flows* and computes **78 statistical features** per flow, the same features that CICFlowMeter produces for the CSE-CIC-IDS2018 dataset.
3. **Classifies** each flow with two **XGBoost** models into one of **12 classes**: Benign, or one of 11 attack types. A primary model (trained with TableGAN-augmented data) decides every verdict; the original model is consulted only for FTP/SSH brute force. Low-confidence attack calls are flagged as *Suspicious*.
4. **Stores** every result in a SQLite database (with retention caps).
5. **Streams** the results live over an authenticated **WebSocket** to a **React dashboard**, which shows counters, charts, a world map of source IPs, and a searchable flow log table.

A second, independent channel logs every **HTTP request** that reaches the API (method, path, status, latency, client IP). This gives application-layer visibility next to the flow-level ML verdicts.

### Attack classes the models know

| Class | Detected by | Meaning |
|---|---|---|
| Benign | primary | Normal traffic |
| Bot | primary | Botnet command-and-control traffic |
| Brute Force Web | primary | Repeated logins against a web application |
| Brute Force XSS | primary | Automated cross-site scripting payloads |
| DDoS | primary | Floods from many sources (LOIC-HTTP, LOIC-UDP and HOIC merged) |
| DoS GoldenEye | primary | GoldenEye HTTP DoS |
| DoS Hulk | primary | Hulk HTTP DoS |
| DoS SlowHTTPTest | primary | Slow-body / slow-read HTTP DoS |
| DoS Slowloris | primary | Slow-header HTTP DoS |
| FTP-BruteForce | specialist | Password guessing on FTP |
| SQL Injection | primary | SQLi attack traffic |
| SSH-Bruteforce | specialist | Password guessing on SSH |

How the primary model was trained and how well it does: [ml/REPORT.md](ml/REPORT.md) and [Section 7](#7-machine-learning-model).

---

## 2. Quick start (the short version)

You need **two terminals**: one for the backend, one for the frontend.

**Terminal 1: backend (FastAPI, port 8000)**

```powershell
conda activate ipd
```

```powershell
cd Backend
```

```powershell
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

**Terminal 2: frontend (Vite + React, port 5173)**, from the repo root:

```powershell
npx vite dev -- --host 0.0.0.0
```

Then open **http://localhost:5173**, click **Create account**, and sign up. **The first account on a new database becomes the admin.** Later sign-ups need an invite code (see [Section 12](#12-configuration)) and are view-only. On the dashboard, click **Start capture** to begin live detection.

> On a fresh machine, follow [Section 13](#13-detailed-setup-and-run-guide) first. With Docker installed, `SECRET_KEY=<random> docker compose up --build` runs everything at http://localhost:8080 (no live capture there; see 13.8).

Useful URLs once running:

| URL | What it is |
|---|---|
| http://localhost:5173 | React web app (landing page, login, dashboard) |
| http://localhost:8000/health | Backend health check (`model_loaded` should be `true`) |
| http://localhost:8000/docs | Auto-generated Swagger UI for every API endpoint |
| ws://localhost:8000/ws/live | Live WebSocket stream (requires an auth message first) |

---

## 3. Architecture at a glance

Everything on the backend runs in **one Python process** (Uvicorn/FastAPI). Packet capture and file watching run on background threads inside that process.

```
                     ┌───────────────────────────── FastAPI process (port 8000) ─────────────────────────────┐
                     │                                                                                        │
 NIC / Npcap         │  packet_capture.py            pcap_watcher.py              pipeline.py                 │
 loopback   ──────►  │  Scapy sniff()        ──►     watchdog sees new    ──►     map columns ──► predictor   │
 (BPF filter:        │  every 10 s writes            .pcap, runs                  predict_batch() (XGBoost)   │
 "tcp port 8000")    │  pcap_output/*.pcap           pcap_to_csv.pcap_to_flows()        │                     │
                     │                               (+ writes flow_output/*.csv)       ▼                     │
                     │                                                         SQLite: flow_logs table        │
                     │                                                         (+ retention trim)             │
                     │  request_logging_middleware ──► SQLite: request_logs             │                     │
                     │  (every HTTP request)       ──► ConnectionManager.broadcast() ◄──┘                     │
                     │                                 (per-client bounded queues)                            │
                     └─────────────────────────────────────────┼──────────────────────────────────────────────┘
                                                               │  WebSocket /ws/live (auth first) + REST (JWT)
                                                               ▼
                                         React dashboard (Vite dev server :5173, or nginx :8080 in Docker)
```

Key design decisions found in the code:

- **Scoped capture.** A BPF filter (`tcp port 8000`) means only traffic to and from this app is captured, not everything on the network card. The ports can be changed at runtime.
- **No Java/CICFlowMeter dependency.** Flow features are computed in pure Python (`pcap_to_csv.py`), so it works on Windows without tcpdump or Java.
- **Single process.** `pcap_watcher` calls `pipeline.ingest_rows()` directly. `watcher.py` survives only as a manual backfill tool.
- **Thread-to-async bridge.** Background capture threads hand WebSocket broadcasts to FastAPI's event loop with `asyncio.run_coroutine_threadsafe`.
- **Roles.** Any signed-in account can view; only admins can change state (capture, ports, ingest, deleting flows).

---

## 4. Technology stack

### Frontend
| Area | Library |
|---|---|
| UI framework | React 19 |
| Build tool / dev server | Vite 7 |
| Styling | Tailwind CSS v4 (`@tailwindcss/vite`) |
| Animation | Framer Motion / `motion` |
| Routing | React Router DOM v7 |
| Charts | Recharts v3 |
| Map | Leaflet + React-Leaflet v5 |
| Icons | lucide-react |
| Font | GT Super if installed, otherwise Fraunces (free serif); one family for all text |
| World map data | world-atlas + topojson-client (bundled country outlines, no tile server) |
| Tests | Node's built-in test runner (`node --test`) for the helpers in `src/lib/` |

### Backend
| Area | Library (pinned version) |
|---|---|
| Web framework | FastAPI 0.165.1 (Starlette 1.10) on Uvicorn 0.30.6 |
| Settings / validation | pydantic 2.14.4, pydantic-settings 2.16.4, email-validator 2.3.0 |
| ORM / DB | SQLAlchemy 2.0.30 on SQLite |
| Auth | PyJWT 2.15.1 (HS256), passlib 1.7.4 + bcrypt 3.2.2 |
| Forms | python-multipart 0.0.31 |
| Packet capture | Scapy 2.8.0 (needs **Npcap** on Windows) |
| File watching | watchdog 4.0.1 |
| ML inference | xgboost 2.0.3, scikit-learn 1.5.0, numpy 1.26.4, joblib |
| Geo-IP | requests → `ip-api.com` (default), or an offline MaxMind GeoLite2 database |
| Tests | pytest 9.0.3, pytest-cov, httpx |

The ML scripts in `ml/` have their own `ml/requirements.txt` (adds pandas).

### Deployment and CI
| Area | Tool |
|---|---|
| Containers | `Backend/Dockerfile` (python:3.11-slim, non-root), root `Dockerfile` (Vite build → nginx 1.27) |
| Orchestration | `docker-compose.yml`, `docker-compose.capture.yml` (Linux live capture) |
| CI | `.github/workflows/ci.yml` (tests, lint, build, model checks, Docker build + header check) |
| Dependency audit | `.github/workflows/audit.yml` (`pip-audit` + `npm audit`, weekly) |

---

## 5. Folder structure

```
GANShield_IDS/
├── index.html                 # Vite HTML entry (loads public/theme-init.js)
├── package.json               # Frontend deps and npm scripts (dev, build, lint, test)
├── vite.config.js             # React + Tailwind plugins, "@" alias → src/
├── eslint.config.js
├── Dockerfile                 # Frontend image: Vite build served by nginx
├── docker-compose.yml         # Backend + frontend containers
├── docker-compose.capture.yml # Opt-in host networking + NET_RAW for capture (Linux)
├── deploy/nginx.conf.template # nginx site config with security headers (CSP etc.)
├── .github/workflows/         # ci.yml, audit.yml
├── .env                       # VITE_API_URL, VITE_WS_URL (frontend, not committed)
├── README.md                  # Project README
├── CLAUDE.md                  # ← this document
├── NEXT_STEPS.md              # What is left to do
├── DEMO_ATTACK.md             # Lab guide for demonstrating a real attack
├── AI_System_Context.txt      # Architecture notes written for AI assistants
├── LICENSE                    # MIT
│
├── public/                    # favicon.svg, icons.svg, theme-init.js
├── src/
│   ├── main.jsx               # React root, wrapped in ThemeProvider
│   ├── App.jsx                # Router, ProtectedRoute, AuthRedirect
│   ├── index.css              # Design tokens (dark + light), font, shared classes
│   ├── pages/
│   │   ├── LandingPage.jsx    # Particle logo hero, feature cylinder, pipeline, attack classes
│   │   ├── HowItWorksPage.jsx # The six pipeline steps, what it can and cannot see
│   │   ├── AboutPage.jsx      # Project facts and monitoring scope
│   │   ├── AuthPage.jsx       # Sign in / create account (with invite code)
│   │   └── Dashboard.jsx      # Live monitor
│   ├── components/
│   │   ├── Logo.jsx, ParticleLogo.jsx, FeatureCylinder.jsx, Navbar.jsx, Footer.jsx, AuthForm.jsx
│   │   └── dashboard/
│   │       ├── BuildIntro.jsx      # Cursor "agents" that build the layout
│   │       ├── FlowLogsTable.jsx   # Searchable, keyboard-operable flow log
│   │       └── ThreatWorldMap.jsx  # Leaflet map of source IPs
│   ├── hooks/
│   │   ├── useWebSocket.js       # Subscribes to /ws/live
│   │   ├── useLiveDetection.js   # Polls stats / logs (incrementally) / capture status + live events
│   │   └── useIpGeolocation.js   # Calls /geo/batch for the map
│   ├── services/
│   │   ├── api.js             # All REST calls, JWT in localStorage
│   │   └── websocket.js       # WS client: auth message, ping, auto-reconnect
│   └── lib/                   # theme.jsx, content.js (page copy), format.js, errors.js,
│       │                      # traffic.js, logs.js, ports.js
│       └── __tests__/         # Node test-runner tests for the lib helpers
│
├── Backend/
│   ├── main.py                # FastAPI app: routes, middleware, WebSocket, lifespan
│   ├── config.py              # Settings (ports, paths, JWT, accounts, retention, geo, CORS)
│   ├── database.py            # SQLAlchemy models, column migrations, retention helpers
│   ├── models.py              # Pydantic request/response schemas
│   ├── auth.py                # bcrypt, JWT, current user/admin, login rate limiter
│   ├── predictor.py           # Loads XGBoost + LabelEncoder, predict / predict_batch
│   ├── pipeline.py            # CSV-column → feature mapping, predict, persist, broadcast
│   ├── packet_capture.py      # Scapy sniff loop, writes PCAP every N seconds
│   ├── pcap_to_csv.py         # Pure-Python PCAP → 78-feature flow rows
│   ├── pcap_watcher.py        # Watches pcap_output/, converts, ingests, rotates files
│   ├── watcher.py             # Manual CLI: re-ingest archived CSVs
│   ├── geo.py                 # IP → country/city/lat/lon (ip-api / MaxMind / none), cached
│   ├── requirements.txt       # Runtime + test deps
│   ├── Dockerfile, .dockerignore
│   ├── .env.example           # Every setting worth changing, documented
│   ├── model/
│   │   ├── xgb_IDS_model.json # Primary XGBoost classifier (10 classes, 78 features, TableGAN-augmented)
│   │   ├── label_encoder.pkl  # Its LabelEncoder
│   │   ├── metadata.json      # Training rows per class, parameters, feature order
│   │   └── specialist/        # Original 15-class model + encoder, used for FTP/SSH only
│   ├── pcap_output/, flow_output/, attack_log/   # Runtime output (git-ignored)
│   └── tests/                 # pytest suite (109 tests)
│
└── ml/
    ├── augment_benchmark.py   # Benchmark GAN/SMOTE/oversampling arms and train the deployed model
    ├── REPORT.md              # How the deployed model was chosen, with real metrics
    ├── data.py                # Shared CSV loading, cleaning identical to the live pipeline
    ├── train.py               # Train the classifier from CSE-CIC-IDS2018 CSVs
    ├── test.py                # Evaluate → ml/REPORT.md (per-class metrics, confusion matrix)
    ├── check_model.py         # Inspect the bundled model, check it against the serving code
    ├── rebuild_encoder.py     # Verify and rebuild the original (specialist) model's encoder
    ├── requirements.txt
    └── tests/                 # End-to-end tests on synthetic CSVs
```

---

## 6. Backend in depth

### 6.1 `main.py`: the FastAPI application

- **Lifespan (startup/shutdown).** On startup it refuses to run with the default `SECRET_KEY` when `DEBUG=false`, warns about keys shorter than 32 bytes, creates or migrates the DB tables (`init_db()`), logs whether the ML model loaded, and calls `pipeline.bind(loop, manager.broadcast)` so background threads can push WebSocket messages. On shutdown it stops capture and the watcher.
- **CORS.** Origins come from the `CORS_ORIGINS` setting (default: `localhost`/`127.0.0.1` on ports 5173, 5174 and 3000).
- **`request_logging_middleware`.** For every HTTP request except `/health` and `/ws/live`, it records method, path, status, duration, client IP, user agent and content length into `request_logs`, and broadcasts `{"type": "request", ...}`. Every 100 inserts it trims the table to `REQUEST_LOG_MAX_ROWS` (successful requests go before errors).
- **Exception handlers.** Unhandled errors return a generic `{"detail": "Internal server error"}` (details only in the server log). `HTTPException`s return `{"detail": ...}`.
- **`ConnectionManager`.** Each authenticated WebSocket client gets a bounded queue (200 messages) drained by its own sender task. A slow client loses its oldest messages instead of stalling everyone else.
- **Routes:** auth, predictions, stats, logs, geo, capture control, WebSocket and health (full table in [Section 11](#11-rest-and-websocket-api-reference)).

### 6.2 `config.py`: settings

A `pydantic-settings` class reads values from `Backend/.env` (relative to the **current working directory**, which is why you must start Uvicorn from inside `Backend/`). The important derived property is:

```python
CAPTURE_BPF_FILTER = " or ".join(f"tcp port {p}" for p in MONITORED_PORTS)  # → "tcp port 8000"
```

`check_secret_key()` enforces a real key outside debug mode. All settings are listed in [Section 12](#12-configuration).

### 6.3 `auth.py`: authentication and roles

- Passwords are hashed with **bcrypt** via passlib, truncated to 72 bytes (bcrypt's limit). The server requires 6–128 characters.
- JWTs are signed with HS256 (PyJWT) using `SECRET_KEY` and expire after 24 hours. `user_from_token()` is shared by HTTP routes and the WebSocket.
- `get_current_user` reads `Authorization: Bearer <token>`; `get_current_admin` additionally requires `users.is_admin` (403 otherwise).
- **Accounts.** The first account to sign up becomes the admin. Later sign-ups need `INVITE_CODE` and are view-only, unless `ALLOW_OPEN_REGISTRATION=true`. With no invite code set, sign-up is closed.
- **`LoginRateLimiter`.** Failed logins are counted per client IP. After `LOGIN_MAX_FAILURES` within `LOGIN_WINDOW_S` (10 in 15 minutes by default), login returns **429** with `Retry-After`. A successful login clears the count. It is in memory, so it resets on restart.
- bcrypt is deliberately pinned to `3.2.2` because passlib 1.7.4 breaks with bcrypt ≥ 4.1.

### 6.4 `packet_capture.py`: packet capture

- `resolve_interface()` maps a friendly name ("Loopback", "Wi-Fi (192.168.x.x)") to the Scapy/Npcap device key.
- `PacketCapture._capture_loop()` runs on a daemon thread. It calls `scapy.sniff(iface, filter="tcp port 8000", timeout=10)` repeatedly. After each 10-second window it writes the buffered packets to `pcap_output/capture_<UTC timestamp>.pcap`.
- Errors are retried with exponential backoff. After 5 consecutive failures the capture stops itself. The last error is kept in `last_error` and shown by `/capture/status` and the dashboard (full exception text only when `DEBUG=true`).
- `get_interfaces()` lists the adapters (with IPs) that the dashboard shows in its dropdown.

**Why 10 seconds?** A flow only becomes a row when it is complete (FIN/RST seen or timed out). Very short windows would cut most flows off before they finish.

### 6.5 `pcap_to_csv.py`: flow feature extraction

A pure-Python re-implementation of CICFlowMeter:

- Reads packets with Scapy's `PcapReader` and keeps only IPv4/IPv6 TCP/UDP packets on the monitored ports.
- Groups packets into bidirectional flows keyed by `(src_ip, dst_ip, src_port, dst_port, protocol)`, always oriented client to server so `Dst Port` is the app's port as in CSE-CIC-IDS2018.
- Uses a 120-second flow timeout and a 5-second active/idle threshold.
- For each flow it computes the **78 CICFlowMeter features**: packet counts and lengths per direction, bytes/s and packets/s, inter-arrival times, TCP flag counts, header lengths, initial window sizes, down/up ratio, segment-size averages, bulk and sub-flow stats, and active/idle statistics.
- `write_flows_csv()` saves the rows using CICFlowMeter-style column names ("Dst Port", "Flow Byts/s", …).

### 6.6 `pcap_watcher.py`: the glue

- A `watchdog` observer watches `pcap_output/`. When a `.pcap` appears it starts a thread that:
  1. Calls `pcap_to_flows()` to get rows in memory.
  2. Writes them to `flow_output/<same name>.csv` for auditing.
  3. Calls `pipeline.ingest_rows(rows)`.
  4. Rotates files. If the batch contained **any attack**, the PCAP+CSV pair is **moved to `attack_log/`** permanently. Otherwise only the **last 5** pairs are kept.
- On start it also processes any `.pcap` files already in the folder.

### 6.7 `pipeline.py`: predict, persist, broadcast

- `COLUMN_MAP` translates CSV headers ("Flow IAT Mean") into model feature names (`flow_iat_mean`). `ml/data.py` reads the same map, so training and serving agree.
- `safe_float()` turns NaN, ±Inf and junk into `0.0`.
- `ingest_payloads()`:
  1. Calls `predictor.predict_batch()`.
  2. Inserts one `FlowLog` row per flow (raw features as JSON, `is_suspicious` flag).
  3. Trims `flow_logs` to the per-verdict caps (`FLOW_LOG_MAX_BENIGN_ROWS`, `FLOW_LOG_MAX_ATTACK_ROWS`, oldest first; a warning is logged when attack rows are evicted).
  4. Broadcasts `{"type": "prediction", "data": {...}}` for each flow.
  5. Returns `{"status", "processed", "has_attack"}`.
- The admin-only endpoints `/predict/live` and `/predict/live/batch` (max 1000 flows) go through this same function.

### 6.8 `predictor.py`: the inference engine

- Loads the **primary** model (`model/xgb_IDS_model.json` + `label_encoder.pkl`, 10 classes) and, if present, the **specialist** (`model/specialist/`, the original 15-class model).
- `FEATURE_COLUMNS` fixes the order of the **78** features. Missing features default to `0.0`.
- Every flow is classified by the primary model. If the specialist names one of `SPECIALIST_CLASSES` (FTP-BruteForce, SSH-Bruteforce) with at least `SPECIALIST_MIN_CONFIDENCE` (0.9), its verdict replaces the primary's. It never overrides with any other class. Across 2.35M non-SSH/FTP flows it fired 0.01% of the time (see ml/REPORT.md).
- `predict()` and `predict_batch()` return `label`, `confidence` and `is_attack` (`label != "Benign"`); batch results also carry `suspicious` (an attack verdict below `SUSPICIOUS_CONFIDENCE`, 0.6 by default). The label stays the plain class name, so stats group confident and unsure hits together.
- If a model ever outputs a class its encoder can't name, it is reported as `Unknown (class N)` instead of crashing the batch.
- If the primary files are missing, the server still starts, but prediction endpoints return HTTP 503. A missing specialist only logs a warning.

### 6.9 `geo.py`: IP geolocation

- `lookup_ip()` returns "Local / Private" for private, loopback and reserved addresses. Public IPs go to the provider chosen by `GEO_PROVIDER`: `ip-api` (default, free, online), `maxmind` (local GeoLite2-City database at `GEOIP_DB_PATH`, needs `pip install geoip2`), or `none`. Any provider error gives "Unknown". Results are cached (LRU, 1024 entries).
- `lookup_ips()` de-duplicates and caps a batch at 150 IPs. Used by the dashboard map.

### 6.10 `watcher.py`: manual backfill CLI

```powershell
cd Backend
```

```powershell
python watcher.py attack_log
```

This re-ingests every CSV in a folder through the same pipeline. It is **not** needed for live detection.

---

## 7. Machine-learning model

| Item | Primary model | Specialist model |
|---|---|---|
| Algorithm | XGBoost (`XGBClassifier`), 300 trees, depth 8 | XGBoost, 150 rounds |
| Training data | GANShield GAN project: streaming subset (10 attack classes), Friday-23-02 and Thursday-22-02 (Benign + web attacks), + TableGAN rows for the 5 scarce classes; 2.39M rows | All of CSE-CIC-IDS2018 (original training code not available) |
| Classes | 10 (see Section 1; Infiltration left out) | 15; only FTP-BruteForce and SSH-Bruteforce are used |
| Files | `Backend/model/xgb_IDS_model.json`, `label_encoder.pkl`, `metadata.json` | `Backend/model/specialist/` |

Both read the same 78 features in the order of `FEATURE_COLUMNS`. Confidence is the predicted class's probability.

**How the primary model was chosen** (`ml/augment_benchmark.py`, full results in [ml/REPORT.md](ml/REPORT.md)). Six arms trained the same XGBoost on different data: real only, + CTGAN rows (150 and 300 epochs), + TableGAN rows (300 epochs), + random oversampling, + SMOTE. The main, leak-free test trains on Friday-23-02 and scores Thursday-22-02, a day the GANs never saw:

| Arm (no Infiltration) | Web-attack F1 | Attack detection | Benign false alarms |
|---|---|---|---|
| Real only | 0.840 | 99.5% | 0.01% |
| **TableGAN (deployed)** | **0.845** | **96.0%** | **0.00%** |
| CTGAN 300 epochs | 0.852 | 94.9% | 0.01% |
| Random oversampling | 0.855 | 99.6% | 0.02% |
| SMOTE | 0.843 | 100% | 0.05% |

What mattered most: (1) training with ~1M Benign rows (not 50k) cut false alarms on a new day from 16% to 0.2%; (2) dropping CSE-CIC-IDS2018's Infiltration class, whose flows are mostly normal traffic, removed the rest: with it, 14 of 80 normal loopback requests were flagged as Infiltration; without it, all 187 in a live capture were Benign (98.3% confidence). The GAN gain is modest; random oversampling scored slightly higher, but TableGAN was chosen for the project. On the same Thursday test the original model scored web-attack F1 0.756 with 72.9% detection.

**The original model's labels.** It has 15 outputs, but the encoder shipped with it named only 12, so most attacks were shown under the wrong name. The correct order (the 15 CSE-CIC-IDS2018 labels, sorted) was inferred from the model and is re-checked by `ml/rebuild_encoder.py --check` in CI; its correct naming of real Thursday web attacks confirms it.

**Scripts.**

| Script | What it does |
|---|---|
| `ml/augment_benchmark.py --gan-dir <ganshield_gan_wip>` | Benchmarks the augmentation arms (cross-day + split); `--final <arm>` trains the deployed model |
| `ml/check_model.py` | Prints classes, feature count and tree stats; fails if model, encoder and `FEATURE_COLUMNS` disagree (CI runs it for both models) |
| `ml/rebuild_encoder.py` | Verifies the specialist's label order against the model and writes its encoder |
| `ml/train.py`, `ml/test.py` | Generic training / evaluation on any labelled CICFlowMeter CSVs |

**Why CSE-CIC-IDS2018 features work on live traffic.** The models read only flow *statistics* (sizes, timings, flags), which are visible even when the payload is encrypted. The flip side is that they cannot see request contents, such as an SQL injection string inside a POST body. They were also trained on a different network, so live traffic can be mislabelled; that is what the *Suspicious* flag softens.

---

## 8. Frontend in depth

### 8.1 Routing (`App.jsx`)

| Path | Page | Access |
|---|---|---|
| `/` | LandingPage: particle logo hero, feature cylinder, pipeline, attack classes | Public |
| `/how-it-works` | HowItWorksPage: explains the pipeline | Public |
| `/about` | AboutPage | Public |
| `/auth` | AuthPage: sign in, or create an account with `?mode=signup` (optional invite code) | Redirects to `/dashboard` if already logged in |
| `/dashboard` | Dashboard | **Protected**: redirects to `/auth` if there is no token |

Pages are lazy-loaded with `React.lazy` + `Suspense`. The JWT lives in `localStorage` under the key `ganshield_token`.

### 8.2 Services and hooks

- **`services/api.js`**: wraps `fetch` for every endpoint, adds the `Authorization` header, and stores the token on login/register. Base URL comes from `VITE_API_URL` (default `http://localhost:8000`). Error messages are made readable by `lib/errors.js`.
- **`services/websocket.js`**: connects to `VITE_WS_URL`, sends `{"type":"auth","token":…}` as its first message (never in the URL), waits for `auth_ok`, pings every 20 s, and reconnects with growing delays. If the server rejects the token (close code 1008) it stops retrying.
- **`hooks/useWebSocket.js`**: exposes the connection `status` and `latestEvent`.
- **`hooks/useLiveDetection.js`**: the dashboard's brain. It polls `/stats`, `/capture/status` and **only new** flow rows (`/logs?after_id=N`) every 10 s, keeping a 5000-row window; first load and Refresh do a full reload. It also buffers up to 200 live WebSocket events.
- **`hooks/useIpGeolocation.js`**: batches unique IPs to `/geo/batch` for the map.

### 8.3 Dashboard (`pages/Dashboard.jsx`)

Titled **Live monitor**. It contains:

- **Status line**: whether capture is running and exactly what it watches (for example `tcp port 8000 on Loopback`), the live-stream state, and the last capture error if there was one.
- **Controls (admins only)**: an interface picker (Loopback by default, or a Wi-Fi/Ethernet adapter), a **Ports** field (applied when capture starts), **Start capture / Stop capture**, and **Clear benign flows**. View-only accounts see "View-only account. An admin controls capture." Refresh is available to everyone.
- **Four stats**: flows classified, attacks detected, benign share, and average confidence of the live verdicts.
- **Traffic**: area chart of flows and attacks, last hour (per minute) or last 24 hours (per hour), with a text summary for screen readers.
- **Most frequent attacks**: the top 5 attack labels as bars.
- **Traffic sources**: Leaflet map of public source IPs. Country outlines ship with the app, so the map works offline. Private and loopback addresses are not mapped.
- **Latest verdicts** and **Flow log** (`FlowLogsTable.jsx`): label (shown as `Suspicious (<class>)` for low-confidence attacks), source, destination port, confidence and time. The log is searchable, has an "Attacks only" filter, and rows can be selected with the mouse or keyboard (Tab, then Enter or Space) to highlight them on the map.

**Agentic build intro** (`components/dashboard/BuildIntro.jsx`). On the first dashboard visit in a browser session, three labelled cursors fly in and drag out a frame for each panel. It takes about 4 seconds, has a **Skip intro** button, and does not play for users who prefer reduced motion.

### 8.4 Design system

- **Palette** (`src/index.css`, tuned to meet WCAG AA contrast in both themes):
  | Name | Hex | Used for |
  |---|---|---|
  | Deep sea blue | `#012438` | Dark-theme background, light-theme text |
  | Foam white | `#DBF4FC` | Dark-theme text, light-theme background |
  | Sunset orange | `#F16F1B` | Used sparingly: logo packets, the primary button, links, step numbers, dark-theme focus ring |
  | Attack red | `#FF7D8D` dark / `#C42235` light | Attack verdicts only |
  | Benign teal | `#5FE0C8` dark / `#0D7564` light | Benign verdicts only |
- **Focus**: a `--focus` token (orange in dark mode, darker `#B2470A` in light mode) keeps focus rings at 3:1 or better.
- **Glassmorphism**: panels, the navbar, inputs and secondary buttons are frosted glass over a slow ocean-depth gradient.
- **Font**: one family everywhere, `"GT Super", "Fraunces", Georgia, serif`. GT Super is commercial and not bundled; Fraunces (Google Fonts) is the fallback.
- **Dark and light themes**: toggle in the navbar, saved in `localStorage` (`ganshield_theme`) and applied before render by `public/theme-init.js`. The first visit follows the operating system.
- **Logo, particle logo and feature cylinder**: as before. The particle logo respects reduced motion; the cylinder supports arrow keys.

---

## 9. Data flow, step by step

Here is what happens to one HTTP request against the app while capture is on:

1. Your browser opens a TCP connection to `127.0.0.1:8000`.
2. **Npcap loopback** sees the packets. Scapy's BPF filter `tcp port 8000` accepts them, and `_packet_handler` buffers them.
3. After 10 s, `_flush_pcap()` writes `pcap_output/capture_YYYYMMDD_HHMMSS.pcap`.
4. **watchdog** fires, and `_convert_pcap()` → `pcap_to_flows()` builds flow rows with 78 features each.
5. The rows are saved to `flow_output/*.csv`, then `pipeline.ingest_rows()` → `predictor.predict_batch()` runs.
6. Each flow becomes a `FlowLog` row in SQLite and a `{"type":"prediction"}` WebSocket message to every authenticated client. Old rows beyond the retention caps are trimmed.
7. The dashboard receives the message (live confidence and counters update), and its 10 s poll fetches only the new `/logs` rows plus `/stats`.
8. Separately, the HTTP request itself was logged by the middleware into `request_logs` and broadcast as `{"type":"request"}`.
9. File rotation: if any flow was an attack, the PCAP/CSV pair moves to `attack_log/`. Otherwise only the newest 5 pairs are kept.

---

## 10. Database schema

SQLite file: `Backend/ganshield.db` (created automatically on first start). Columns added after a database was created (`is_suspicious`, `is_admin`) are added automatically at startup, and if no admin exists the oldest account is promoted.

**`users`**
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| name | TEXT | |
| email | TEXT UNIQUE, indexed | Login username |
| hashed_password | TEXT | bcrypt |
| created_at | DATETIME | |
| is_active | BOOLEAN | |
| is_admin | BOOLEAN | First account, or promoted |

**`flow_logs`**: one row per classified flow
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | Used for incremental polling (`after_id`) |
| timestamp | DATETIME, indexed | UTC time of ingestion |
| label | TEXT, indexed | Predicted class (plain name) |
| confidence | FLOAT | 0–1 |
| is_attack | BOOLEAN, indexed | |
| is_suspicious | BOOLEAN | Attack verdict below `SUSPICIOUS_CONFIDENCE` |
| src_ip, dst_ip | TEXT | |
| src_port, dst_port | INTEGER | |
| protocol | TEXT | 6 = TCP, 17 = UDP |
| raw_features | TEXT | JSON of all 78 features |

**`request_logs`**: one row per HTTP request
| Column | Type |
|---|---|
| id, timestamp, method, path, status_code, duration_ms, client_ip, user_agent, content_length | … |

To promote another account to admin (there is no UI for it yet):

```powershell
python -c "import sqlite3;c=sqlite3.connect(r'Backend\ganshield.db');c.execute(\"update users set is_admin=1 where email='someone@example.com'\");c.commit()"
```

---

## 11. REST and WebSocket API reference

Base URL: `http://localhost:8000`. Interactive docs: **http://localhost:8000/docs**.
Auth column: – = public, JWT = any signed-in account, Admin = admin account only.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/register` | – | JSON `{name, email, password, invite_code?}` → `{access_token}`. First account = admin; later ones need the invite code unless registration is open |
| POST | `/auth/login` | – | Form `username=<email>&password=…` → `{access_token}`. 429 after too many failures |
| GET | `/auth/me` | JWT | `{name, email, is_admin}` |
| POST | `/predict/live` | Admin | One flow (features + IPs) → predict, store, broadcast |
| POST | `/predict/live/batch` | Admin | Up to 1000 flows → same as above |
| POST | `/predict/single` | JWT | Predict one feature vector (not stored); includes `suspicious` |
| POST | `/predict/batch` | JWT | Predict up to 1000 feature vectors (not stored) |
| GET | `/stats` | JWT | Totals, attack rate, top 5 attacks, 20 latest alerts |
| GET | `/logs?limit=100&attack_only=false&after_id=0` | JWT | Flow history, newest first; `limit` ≤ 5000; `after_id` returns only newer rows |
| DELETE | `/logs/benign` | Admin | Delete all benign flow rows |
| GET | `/requests/logs?limit=100` | JWT | HTTP request log (max 1000) |
| GET | `/geo/ip/{ip}` | JWT | Geolocate one IP |
| POST | `/geo/batch` | JWT | `{ips:[…]}` → map of IP → geo info |
| POST | `/capture/start?interface=Loopback` | Admin | Start capture + watcher |
| POST | `/capture/stop` | Admin | Stop capture + watcher |
| PUT | `/capture/ports` | Admin | `{ports:[…]}` (1–20 ports) → new BPF filter; capture must be stopped (409 otherwise) |
| GET | `/capture/status` | JWT | Running flags, interface, available interfaces, BPF filter, ports, `last_error` |
| GET | `/health` | – | `{status, model_loaded, timestamp}` |
| WS | `/ws/live` | JWT (first message) | Send `{"type":"auth","token":"<JWT>"}` first (closed with 1008 otherwise). Server pushes `auth_ok`, then `prediction` / `request` messages. Client may send `"ping"` → `{"type":"pong"}` |

Example from PowerShell:

```powershell
$t = (Invoke-RestMethod -Method Post http://localhost:8000/auth/login -Body @{username='you@example.com';password='yourpassword'}).access_token
```

```powershell
Invoke-RestMethod http://localhost:8000/capture/status -Headers @{Authorization="Bearer $t"}
```

---

## 12. Configuration

### Frontend: `.env` in the project root
```
VITE_API_URL=http://localhost:8000
VITE_WS_URL=ws://localhost:8000/ws/live
```

### Backend: `Backend/.env` (start from `Backend/.env.example`)
| Variable | Default | Meaning |
|---|---|---|
| `DEBUG` | `true` | With `false`, the default `SECRET_KEY` is refused and error details are hidden |
| `SECRET_KEY` | built-in dev key | JWT signing key. **Required (32+ bytes) whenever `DEBUG=false`** |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 1440 | JWT lifetime |
| `ALLOW_OPEN_REGISTRATION` | `false` | Let anyone sign up (as view-only) |
| `INVITE_CODE` | empty | Code required for sign-ups after the first; empty = sign-up closed |
| `LOGIN_MAX_FAILURES` / `LOGIN_WINDOW_S` | 10 / 900 | Failed logins per IP before a temporary 429 |
| `PORT` | 8000 | Fallback monitored port |
| `MONITORED_PORTS` | `[8000]` | Ports captured at startup; becomes the BPF filter |
| `PCAP_FLUSH_INTERVAL_S` | 10 | Seconds per capture file |
| `CAPTURE_INTERFACE` | `Loopback` | Default Npcap adapter |
| `REQUEST_LOG_MAX_ROWS` | 5000 | Request-log retention cap |
| `FLOW_LOG_MAX_BENIGN_ROWS` / `FLOW_LOG_MAX_ATTACK_ROWS` | 100000 / 100000 | Flow retention caps per verdict (0 disables) |
| `SUSPICIOUS_CONFIDENCE` | 0.6 | Attack verdicts below this are flagged *Suspicious* (0 disables) |
| `GEO_PROVIDER` / `GEOIP_DB_PATH` | `ip-api` / empty | Geolocation provider; path to a GeoLite2-City `.mmdb` for `maxmind` |
| `CORS_ORIGINS` | localhost 5173/5174/3000 | JSON list of browser origins allowed to call the API |
| `DATABASE_URL` | `sqlite:///Backend/ganshield.db` | SQLAlchemy URL |
| `MODEL_PATH`, `ENCODER_PATH` | `Backend/model/...` | Primary model artefacts |
| `SPECIALIST_MODEL_PATH`, `SPECIALIST_ENCODER_PATH` | `Backend/model/specialist/...` | Specialist (original) model |
| `SPECIALIST_CLASSES` / `SPECIALIST_MIN_CONFIDENCE` | FTP-BruteForce, SSH-Bruteforce / 0.9 | Classes the specialist may override with; `[]` disables it |

### Frontend container (Docker)
| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_URL`, `VITE_WS_URL` (build args) | localhost:8000 | Baked into the bundle |
| `API_ORIGIN`, `WS_ORIGIN` (env) | `http://localhost:8000`, `ws://localhost:8000` | Allowed in the Content-Security-Policy `connect-src`; must match the API |

---

## 13. Detailed setup and run guide

### 13.1 Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Node.js | ≥ 18 (tested on 22.17) | Includes npm |
| Python | **3.11 recommended** | The pinned numpy 1.26.4 / scikit-learn 1.5.0 have no wheels for Python 3.13 |
| Npcap | latest | https://npcap.com. Install with **"Support loopback traffic"** enabled. Needed only for live capture |
| Git | any | |
| Docker | optional | For the container setup in 13.8 |

### 13.2 Clone

```powershell
git clone https://github.com/AmanGupta1354/GANShield_IDS.git
```

```powershell
cd GANShield_IDS
```

### 13.3 Backend environment

**Option A: conda (the env is called `ipd`)**

```powershell
conda create -n ipd python=3.11 -y
```

```powershell
conda activate ipd
```

```powershell
pip install -r Backend\requirements.txt
```

**Option B: plain venv**

```powershell
py -3.11 -m venv .venv
```

```powershell
.\.venv\Scripts\Activate.ps1
```

```powershell
pip install -r Backend\requirements.txt
```

For the ML scripts, also run `pip install -r ml\requirements.txt`.

### 13.4 Frontend dependencies

```powershell
npm install --legacy-peer-deps
```

If PowerShell blocks `npm` scripts, run this once:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser -Force
```

### 13.5 Start the backend

You **must** start it from inside `Backend/`. Two reasons: the imports are flat (`from config import settings`), and `config.py` reads `.env` from the current folder. The root `.env` holds `VITE_*` keys that the backend settings class does not accept.

```powershell
cd Backend
```

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

A healthy start looks like this:

```
INFO:main:✅ Database initialized
INFO:main:✅ ML model loaded
INFO:main:✅ Capture scoped to app traffic — filter: 'tcp port 8000'
INFO:     Uvicorn running on http://127.0.0.1:8000
```

With the default `DEBUG=true` you will also see a warning about the development `SECRET_KEY`. Add `--reload` while developing.

### 13.6 Start the frontend (second terminal, project root)

```powershell
npm run dev
```

Vite prints `Local: http://localhost:5173/`. Open it in your browser.

### 13.7 Production build (without Docker)

```powershell
npm run build
```

```powershell
npm run preview
```

The static site is written to `dist/`. Serve it with any static host and run the backend separately (for example, Uvicorn behind a reverse proxy with HTTPS). Set `DEBUG=false`, a real `SECRET_KEY`, `INVITE_CODE` if others need accounts, and add the frontend's origin to `CORS_ORIGINS`.

### 13.8 Docker

```powershell
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(48))"; docker compose up --build
```

Open http://localhost:8080 (API on :8000, SQLite in the `ganshield-data` volume). The backend runs as a non-root user with `DEBUG=false`. The frontend is served by nginx with security headers (CSP, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy).

**Live capture caveat:** containers can't see host traffic by default. On a Linux host, add `-f docker-compose.capture.yml` (host networking + `NET_RAW`). Docker Desktop on Windows/macOS runs containers in a VM, so run the backend natively there for capture.

### 13.9 One-click start inside Claude Code (this machine)

A launch configuration at `.claude/launch.json` (with helper `.claude/run-backend.cmd`) defines **backend** and **frontend** servers for Claude Code's preview panel. `.claude/` is git-ignored.

---

## 14. Using the application

1. Open **http://localhost:5173**. The home page shows the particle logo; move your pointer over it or click it.
2. Click **Create account** → enter a name, a valid email (for example `name@example.com`) and a password of at least 6 characters. The first account on a new database becomes the admin. For later accounts, enter the invite code the admin set in `INVITE_CODE`.
3. The status line should say **Live stream connected**.
4. As admin, leave the interface on **Default interface (Loopback)** for local testing, check the **Ports** field, and click **Start capture**.
5. Generate traffic to port 8000. Using the dashboard already does this, or run:
   ```powershell
   1..30 | ForEach-Object { Invoke-WebRequest http://127.0.0.1:8000/docs -UseBasicParsing | Out-Null }
   ```
6. About 10 to 20 seconds later the stats, the traffic chart, the latest verdicts and the flow log fill in.
7. **Clear benign flows** removes benign rows so attacks stand out. **Stop capture** ends sniffing. **Sign out** is in the navbar. The sun/moon button switches themes.

To see attack classifications you need traffic that statistically resembles CSE-CIC-IDS2018 attacks, for example an HTTP flood or slow-HTTP tool against **your own** server only. [DEMO_ATTACK.md](DEMO_ATTACK.md) walks through a safe lab setup. Never point such tools at systems you do not own.

---

## 15. Testing and CI

```powershell
cd Backend
```

```powershell
python -m pytest tests -q
```

**109 backend tests**, using a temporary SQLite file (`tests/conftest.py`, which turns on open registration and provides `auth_headers` (admin) and `viewer_headers` (view-only) fixtures) and the real bundled model:

| File | What it checks |
|---|---|
| `test_config.py` | BPF filter construction, `SECRET_KEY` enforcement |
| `test_main.py` | Health, register/login, ingest auth and batch limits, stats, capture status, request logging, CORS, `/logs?after_id`, monitored ports, generic 500s |
| `test_auth.py` | Expired, forged, subject-less and unknown-user tokens, wrong passwords, long passwords |
| `test_accounts.py` | First-account admin, closed sign-up, invite codes, admin-only routes, login rate limit, admin migration |
| `test_pipeline.py`, `test_pcap_to_csv.py`, `test_pcap_watcher.py` | Column mapping, ingest, flow extraction and orientation, file rotation and archival |
| `test_predictor.py`, `test_suspicious.py` | Feature order, label decoding, both models match their encoders, specialist override rules, suspicious flag and its migration |
| `test_retention.py` | Request and flow retention caps |
| `test_websocket.py` | WS auth, broadcasts, slow-client queue |
| `test_geo.py`, `test_packet_capture.py`, `test_capture_errors.py` | Geolocation providers, interface resolution, capture error reporting |

Frontend and ML:

```powershell
npm run lint; npm test; npm run build
```

```powershell
python -m pytest ml/tests -q; python ml/check_model.py; python ml/rebuild_encoder.py --check
```

`npm test` runs 23 tests for the helpers in `src/lib/`; `ml/tests` runs `train.py`, `test.py` and `augment_benchmark.py` end to end on synthetic data.

**CI** (`.github/workflows/ci.yml`) runs all of the above on every push, builds both Docker images and checks the frontend container's security headers. **`audit.yml`** runs `pip-audit` and `npm audit` weekly and on dependency changes.

---

## 16. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `pip install` fails building numpy/scikit-learn | You are on Python 3.13. Use a Python 3.11 env |
| `ModuleNotFoundError: config` | Uvicorn was started outside `Backend/`. `cd Backend` first |
| `Extra inputs are not permitted` (VITE_API_URL) at startup | Started from the root folder, so pydantic-settings read the frontend `.env`. Start from `Backend/` |
| `RuntimeError: SECRET_KEY is the built-in development key` | `DEBUG=false` without a real key. Set `SECRET_KEY` in `Backend/.env`, or `DEBUG=true` locally |
| `/health` shows `"model_loaded": false` | `Backend/model/*.json` / `*.pkl` are missing, or xgboost/scikit-learn versions differ. Reinstall the pinned requirements |
| Sign-up says "Sign-up is closed on this server" | An account already exists. Ask the admin to set `INVITE_CODE`, or set `ALLOW_OPEN_REGISTRATION=true` |
| Sign-up says the part after the @-sign is reserved | The email validator rejects reserved domains such as `.test` or `.local`. Use a normal address |
| Login returns "Too many failed sign-in attempts" | The per-IP rate limit (429). Wait for the `Retry-After` period, or restart the server |
| Dashboard shows "View-only account" | You are not an admin. Promote the account in SQLite (Section 10) |
| "Capture interface … not available to Scapy" | Npcap is missing, or was installed without loopback support |
| Capture starts but 0 flows | Flows had not finished inside the 10 s window, or no traffic hit the monitored ports |
| Dashboard says live stream unauthorized / disconnected | Token expired (sign in again), the backend is not on 8000, or `VITE_WS_URL` is wrong |
| CORS error in the browser console | The frontend's origin is not in `CORS_ORIGINS` |
| Blocked request in the console under Docker | The CSP `connect-src` doesn't include your API; set `API_ORIGIN` / `WS_ORIGIN` on the frontend container |
| Port 8000 already in use | Stop the old Uvicorn (`Get-NetTCPConnection -LocalPort 8000`), or change `PORT`/`MONITORED_PORTS` and `VITE_API_URL`/`VITE_WS_URL` together |
| Permission errors when sniffing | Run the terminal as Administrator, or install Npcap without the "admin-only" restriction |

---

## 17. Known limitations

1. **FTP/SSH brute force come from the original model**, which can't be measured here; it also renames ~2% of SlowHTTPTest flows FTP-BruteForce (those two are near-identical in the dataset). The DDoS tools are merged into one class.
2. **Only three classes have an unseen test day** (Brute Force Web / XSS / SQL Injection); the rest are scored in-distribution. See ml/REPORT.md.
3. **Train/live domain gap.** The models learned another network; live verdicts can be wrong. Low-confidence attacks are flagged *Suspicious*; retraining on your own labelled captures is the real fix.
4. **Payload-blind by design.** Flow statistics cannot detect content-based attacks (for example, an SQLi string in a request body). The request log gives visibility but is not fed to the model.
5. **No user-management UI.** Promote or remove accounts in SQLite. Sign-out only clears the browser's token; tokens stay valid for 24 hours.
6. **In-memory runtime state.** The login rate limit and port changes reset on restart.
7. **Geo map.** The default ip-api.com provider is online and rate-limited (use MaxMind for offline), and private or loopback IPs are not mapped.
8. **Old rows keep old labels.** Flows stored by earlier models keep their old label names; clear them for a clean start.

---

## 18. Which network is being monitored

**Short answer: by default, only traffic to TCP port 8000 that travels over this computer's loopback adapter (127.0.0.1).**

- **Interface.** `CAPTURE_INTERFACE` defaults to the Npcap **Loopback** adapter, which only carries traffic that starts and ends on the same machine.
- **Port filter.** The BPF filter `tcp port 8000` keeps only packets to or from the backend's port. The Vite site on port 5173 and all other traffic are ignored. Admins can change the ports from the dashboard.
- **Bind address.** The backend is started with `--host 127.0.0.1`, so other devices cannot connect to it.

So the IDS sees requests you make from this computer to the API. It does not see your Wi-Fi network, other devices, or general internet traffic.

### To demonstrate attacks from other devices

1. **Let other devices reach the server.** Start the backend with `--host 0.0.0.0`, start Vite with `--host` (or serve the `dist/` build), and allow ports 8000 and 5173 through Windows Firewall on a private network.
2. **Capture on the real adapter.** Pick your **Wi-Fi** or **Ethernet** adapter on the dashboard before pressing Start capture.
3. **Point the frontend at the LAN address.** Set `VITE_API_URL` / `VITE_WS_URL` to `http://<this-PC's-LAN-IP>:8000`, and add the frontend's LAN origin to `CORS_ORIGINS`.
4. **Monitor the port that is attacked.** Flood and slow-HTTP attacks should target port 8000, or add the target port in the Ports field. SSH/FTP brute-force classes only make sense if those services are running and monitored.
5. **Hardening is already in place:** set `DEBUG=false` and a real `SECRET_KEY`; ingest and capture control are admin-only; sign-up is closed after the first account; failed logins are rate-limited.
6. **Only attack machines you own**, on a network you control (for example a phone hotspot or an isolated router), with everyone involved agreeing to it.

See [DEMO_ATTACK.md](DEMO_ATTACK.md) for the full lab guide.

---

## 19. Glossary

| Term | Meaning |
|---|---|
| **IDS** | Intrusion Detection System: monitors traffic and flags malicious activity |
| **Flow** | All packets between the same (src IP, dst IP, src port, dst port, protocol) within a timeout |
| **CICFlowMeter** | Java tool from the Canadian Institute for Cybersecurity that turns PCAPs into flow features. Re-implemented here in Python |
| **CSE-CIC-IDS2018** | Public labelled dataset of benign and attack flows used to train the model |
| **PCAP** | Standard file format for captured packets |
| **BPF filter** | Berkeley Packet Filter expression (for example `tcp port 8000`) that limits which packets are captured |
| **Npcap** | Windows packet-capture driver used by Scapy, including the loopback adapter |
| **XGBoost** | Gradient-boosted decision-tree library used for classification |
| **LabelEncoder** | scikit-learn object mapping class indices to label names |
| **IAT** | Inter-Arrival Time: the time between consecutive packets |
| **JWT** | JSON Web Token used for stateless login sessions |
| **WebSocket** | Persistent two-way connection used to push live detections to the browser |
| **CSP** | Content-Security-Policy: a response header limiting what a page may load or connect to |
