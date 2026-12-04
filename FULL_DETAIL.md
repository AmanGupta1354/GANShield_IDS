# GANShield IDS: Full Project Study and Run Guide

> A complete walkthrough of what GANShield IDS is, how every part works, and how to run it on your own machine.
> Written after reading the whole codebase and running it end to end on localhost (Windows 11, 4 Dec 2026).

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
15. [Testing](#15-testing)
16. [Troubleshooting](#16-troubleshooting)
17. [Known limitations and observations](#17-known-limitations-and-observations)
18. [Glossary](#18-glossary)

---

## 1. What the project is

**GANShield IDS** is a full-stack, AI-powered **Intrusion Detection System** built as part of the GANShield research project at DJSCE (Mumbai University).

It watches the network traffic that reaches **this application's own port** (by default, TCP port 8000, where the backend API runs). It then:

1. **Captures** raw packets with Scapy (through Npcap on Windows).
2. **Groups** the packets into network *flows* and computes 77 statistical features per flow, the same features that CICFlowMeter produces for the CIC-IDS2018 dataset.
3. **Classifies** each flow with a pre-trained **XGBoost** model into one of **12 classes**: Benign, or one of 11 attack types.
4. **Stores** every result in a SQLite database.
5. **Streams** the results live over a **WebSocket** to a **React dashboard**, which shows counters, charts, a world map of source IPs, and a searchable flow log table.

A second, independent channel logs every **HTTP request** that reaches the API (method, path, status, latency, client IP). This gives application-layer visibility next to the flow-level ML verdicts.

### Attack classes the model knows

| # | Class | Meaning |
|---|---|---|
| 1 | Benign | Normal traffic |
| 2 | Bot | Botnet command-and-control traffic |
| 3 | DDoS attacks-LOIC-HTTP | HTTP flood from the LOIC tool |
| 4 | DoS attacks-GoldenEye | GoldenEye HTTP DoS |
| 5 | DoS attacks-Hulk | Hulk HTTP DoS |
| 6 | DoS attacks-SlowHTTPTest | Slow-body / slow-read HTTP DoS |
| 7 | DoS attacks-Slowloris | Slow-header HTTP DoS |
| 8 | FTP-BruteForce | Password guessing on FTP |
| 9 | Infilteration | Internal network infiltration (spelling as in the dataset) |
| 10 | SFTP-BruteForce | Password guessing on SFTP |
| 11 | SQL Injection | SQLi attack traffic |
| 12 | SSH-Bruteforce | Password guessing on SSH |

---

## 2. Quick start (the short version)

You need **two terminals**: one for the backend, one for the frontend.

**Terminal 1: backend (FastAPI, port 8000)**

```powershell
conda activate ipd
```

```powershell
cd C:\IPD\GANShield_IDS\Backend
```

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Terminal 2: frontend (Vite + React, port 5173)**

```powershell
cd C:\IPD\GANShield_IDS
```

```powershell
npm run dev
```

Then open **http://localhost:5173** in a browser, click **Login → Sign Up**, create an account, and you land on the dashboard. Click **Start Capture** to begin live detection.

> On this machine, the `ipd` conda environment (Python 3.11) already has every backend dependency installed, and `node_modules` is already present. On a fresh machine, follow [Section 13](#13-detailed-setup-and-run-guide) first.

Useful URLs once running:

| URL | What it is |
|---|---|
| http://localhost:5173 | React web app (landing page, login, dashboard) |
| http://localhost:8000/health | Backend health check (`model_loaded` should be `true`) |
| http://localhost:8000/docs | Auto-generated Swagger UI for every API endpoint |
| ws://localhost:8000/ws/live | Live WebSocket stream used by the dashboard |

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
                     │                                                                  │                     │
                     │  request_logging_middleware ──► SQLite: request_logs             ▼                     │
                     │  (every HTTP request)       ──► ConnectionManager.broadcast() ◄──┘                     │
                     │                                         │                                              │
                     └─────────────────────────────────────────┼──────────────────────────────────────────────┘
                                                               │  WebSocket /ws/live  +  REST (/stats, /logs …)
                                                               ▼
                                         React dashboard (Vite dev server, port 5173)
```

Key design decisions found in the code:

- **Scoped capture.** A BPF filter (`tcp port 8000`) means only traffic to and from this app is captured, not everything on the network card.
- **No Java/CICFlowMeter dependency.** Flow features are computed in pure Python (`pcap_to_csv.py`), so it works on Windows without tcpdump or Java.
- **Single process.** Earlier versions needed a separate `watcher.py` process that POSTed back to the API over HTTP. Now `pcap_watcher` calls `pipeline.ingest_rows()` directly. `watcher.py` survives only as a manual backfill tool.
- **Thread-to-async bridge.** Background capture threads hand WebSocket broadcasts to FastAPI's event loop with `asyncio.run_coroutine_threadsafe`.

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
| Utilities | clsx, tailwind-merge, prop-types |

### Backend
| Area | Library (pinned version) |
|---|---|
| Web framework | FastAPI 0.115.0 on Uvicorn 0.30.6 |
| Settings / validation | pydantic 2.7.4, pydantic-settings 2.3.4, email-validator 2.3.0 |
| ORM / DB | SQLAlchemy 2.0.30 on SQLite |
| Auth | python-jose 3.3.0 (JWT), passlib 1.7.4 + bcrypt 3.2.2 |
| Packet capture | Scapy 2.5.0 (needs **Npcap** on Windows) |
| File watching | watchdog 4.0.1 |
| ML inference | xgboost 2.0.3, scikit-learn 1.5.0, numpy 1.26.4, joblib |
| Geo-IP | requests → `ip-api.com` |
| Tests | pytest, pytest-cov, httpx |

---

## 5. Folder structure

```
GANShield_IDS/
├── index.html                 # Vite HTML entry
├── package.json               # Frontend deps and npm scripts
├── vite.config.js             # React + Tailwind plugins, "@" alias → src/
├── eslint.config.js
├── .env                       # VITE_API_URL, VITE_WS_URL (frontend)
├── README.md                  # Original project README
├── AI_System_Context.txt      # Architecture notes written for AI assistants
├── FULL_DETAIL.md             # ← this document
│
├── public/                    # favicon.svg, icons.svg
├── src/
│   ├── main.jsx               # React root
│   ├── App.jsx                # Router, ProtectedRoute, AuthRedirect
│   ├── index.css / App.css    # Global styles, theme variables
│   ├── pages/
│   │   ├── LandingPage.jsx    # Hero, features grid, display cards, footer
│   │   ├── HowItWorksPage.jsx # Explains the pipeline
│   │   ├── AboutPage.jsx
│   │   ├── AuthPage.jsx       # Wraps AuthForm
│   │   └── Dashboard.jsx      # Main live dashboard
│   ├── components/
│   │   ├── AuthForm.jsx       # Login / Sign-up form
│   │   ├── Navbar.jsx, Footer.jsx, HeroSection.jsx, FeaturesGrid.jsx, …
│   │   ├── dashboard/
│   │   │   ├── FlowLogsTable.jsx   # Filterable table of flow predictions
│   │   │   └── ThreatWorldMap.jsx  # Leaflet map of source IPs
│   │   └── ui/                # Visual effects (text scramble, glowing card, ripple…)
│   ├── hooks/
│   │   ├── useWebSocket.js       # Subscribes to /ws/live
│   │   ├── useLiveDetection.js   # Polls stats/logs/capture status + live events
│   │   └── useIpGeolocation.js   # Calls /geo/batch for the map
│   ├── services/
│   │   ├── api.js             # All REST calls, stores JWT in localStorage
│   │   └── websocket.js       # WS client with ping + auto-reconnect
│   └── lib/                   # api.js, format.js, utils.js (cn helper)
│
├── Backend/
│   ├── main.py                # FastAPI app: routes, middleware, WebSocket, lifespan
│   ├── config.py              # Settings (ports, paths, JWT, BPF filter)
│   ├── database.py            # SQLAlchemy engine + User / FlowLog / RequestLog
│   ├── models.py              # Pydantic request/response schemas
│   ├── auth.py                # bcrypt hashing, JWT create/verify, current user
│   ├── predictor.py           # Loads XGBoost + LabelEncoder, predict / predict_batch
│   ├── pipeline.py            # CSV-column → feature mapping, predict, persist, broadcast
│   ├── packet_capture.py      # Scapy sniff loop, writes PCAP every N seconds
│   ├── pcap_to_csv.py         # Pure-Python PCAP → 77-feature flow rows
│   ├── pcap_watcher.py        # Watches pcap_output/, converts, ingests, rotates files
│   ├── watcher.py             # Manual CLI: re-ingest archived CSVs
│   ├── geo.py                 # IP → country/city/lat/lon via ip-api.com (cached)
│   ├── requirements.txt       # Runtime + test deps (file is UTF-16 encoded)
│   ├── .env                   # MONITORED_PORTS=[8000]
│   ├── ganshield.db           # SQLite database (created automatically)
│   ├── model/
│   │   ├── xgb_IDS_model.json # Trained XGBoost classifier
│   │   └── label_encoder.pkl  # scikit-learn LabelEncoder (12 classes)
│   ├── pcap_output/           # Rolling raw captures
│   ├── flow_output/           # Rolling extracted-flow CSVs (audit trail)
│   ├── attack_log/            # Permanent archive of captures that contained attacks
│   └── tests/                 # pytest suite (18 tests)
│
└── ml/
    ├── train.py, test.py, check_model.py   # Placeholders (not implemented yet)
```

---

## 6. Backend in depth

### 6.1 `main.py`: the FastAPI application

- **Lifespan (startup/shutdown).** On startup it creates the DB tables (`init_db()`), logs whether the ML model loaded, and calls `pipeline.bind(loop, manager.broadcast)` so background threads can push WebSocket messages. On shutdown it stops capture and the watcher.
- **CORS.** Allows `localhost`/`127.0.0.1` on ports 5173, 5174 and 3000.
- **`request_logging_middleware`.** For every HTTP request except `/health` and `/ws/live`, it records method, path, status, duration, client IP, user agent and content length into `request_logs`, and broadcasts `{"type": "request", ...}` on the WebSocket.
- **Exception handlers.** Unhandled errors return a JSON 500 with CORS headers. `HTTPException`s return `{"detail": ...}`.
- **`ConnectionManager`.** Keeps the list of open WebSockets and broadcasts JSON to all of them, dropping dead sockets.
- **Routes:** auth, predictions, stats, logs, geo, capture control, WebSocket and health (full table in [Section 11](#11-rest-and-websocket-api-reference)).

### 6.2 `config.py`: settings

A `pydantic-settings` class reads values from `Backend/.env` (relative to the **current working directory**, which is why you must start Uvicorn from inside `Backend/`). The important property is:

```python
CAPTURE_BPF_FILTER = " or ".join(f"tcp port {p}" for p in MONITORED_PORTS)  # → "tcp port 8000"
```

### 6.3 `auth.py`: authentication

- Passwords are hashed with **bcrypt** via passlib, truncated to 72 bytes (bcrypt's limit).
- JWTs are signed with HS256 using `SECRET_KEY` and expire after 24 hours.
- `get_current_user` is a FastAPI dependency that reads `Authorization: Bearer <token>`, decodes it, and loads the user.
- bcrypt is deliberately pinned to `3.2.2` because passlib 1.7.4 breaks with bcrypt ≥ 4.1.

### 6.4 `packet_capture.py`: packet capture

- `resolve_interface()` maps a friendly name ("Loopback", "Wi-Fi (192.168.x.x)") to the Scapy/Npcap device key.
- `PacketCapture._capture_loop()` runs on a daemon thread. It calls `scapy.sniff(iface, filter="tcp port 8000", timeout=10)` repeatedly. After each 10-second window it writes the buffered packets to `pcap_output/capture_<UTC timestamp>.pcap`.
- Errors are retried with exponential backoff. After 5 consecutive failures the capture stops itself.
- `get_interfaces()` lists the adapters (with IPs) that the dashboard shows in its dropdown.

**Why 10 seconds?** A flow only becomes a row when it is complete (FIN/RST seen or timed out). Very short windows would cut most flows off before they finish.

### 6.5 `pcap_to_csv.py`: flow feature extraction

A pure-Python re-implementation of CICFlowMeter:

- Reads packets with Scapy's `PcapReader` and keeps only IPv4/IPv6 TCP/UDP packets on the monitored ports.
- Groups packets into bidirectional flows keyed by `(src_ip, dst_ip, src_port, dst_port, protocol)`. The first packet seen decides the "forward" direction.
- Uses a 120-second flow timeout and a 5-second active/idle threshold.
- For each flow it computes the **77 CICFlowMeter features**: packet counts and lengths per direction (max/min/mean/std), bytes/s and packets/s, inter-arrival times (IAT) for the flow and each direction, TCP flag counts (FIN, SYN, RST, PSH, ACK, URG, CWE, ECE), header lengths, initial window sizes, down/up ratio, segment-size averages, sub-flow stats and active/idle statistics.
- `write_flows_csv()` saves the rows using CICFlowMeter-style column names ("Dst Port", "Flow Byts/s", …).

### 6.6 `pcap_watcher.py`: the glue

- A `watchdog` observer watches `pcap_output/`. When a `.pcap` appears it starts a thread that:
  1. Calls `pcap_to_flows()` to get rows in memory.
  2. Writes them to `flow_output/<same name>.csv` for auditing.
  3. Calls `pipeline.ingest_rows(rows)`.
  4. Rotates files. If the batch contained **any attack**, the PCAP+CSV pair is **moved to `attack_log/`** permanently. Otherwise only the **last 5** pairs are kept and older ones are deleted.
- On start it also processes any `.pcap` files already in the folder.

### 6.7 `pipeline.py`: predict, persist, broadcast

- `COLUMN_MAP` translates CSV headers ("Flow IAT Mean") into model feature names (`flow_iat_mean`). Src/Dst IP and Src Port are kept as metadata.
- `safe_float()` turns NaN, ±Inf and junk into `0.0`.
- `ingest_payloads()`:
  1. Calls `predictor.predict_batch()`.
  2. Inserts one `FlowLog` row per flow (with the raw features as JSON).
  3. Broadcasts `{"type": "prediction", "data": {...}}` for each flow over the WebSocket.
  4. Returns `{"status", "processed", "has_attack"}`.
- The HTTP endpoints `/predict/live` and `/predict/live/batch` go through this same function, so there is exactly one code path.

### 6.8 `predictor.py`: the inference engine

- Loads `model/xgb_IDS_model.json` into an `xgboost.XGBClassifier` and `model/label_encoder.pkl` with pickle.
- `FEATURE_COLUMNS` fixes the order of the 77 features. Missing features default to `0.0`. NaN/Inf values are cleaned with `np.nan_to_num`.
- `predict()` and `predict_batch()` return `label`, `confidence` (the predicted class's probability) and `is_attack` (`label != "Benign"`).
- If the files are missing, the server still starts, but prediction endpoints return HTTP 503.

### 6.9 `geo.py`: IP geolocation

- `lookup_ip()` returns "Local / Private" for private, loopback and reserved addresses. Otherwise it queries `http://ip-api.com/json/<ip>`. Results are cached in memory (LRU, 1024 entries).
- `lookup_ips()` de-duplicates and caps a batch at 150 IPs. Used by the dashboard map.

### 6.10 `watcher.py`: manual backfill CLI

```powershell
cd C:\IPD\GANShield_IDS\Backend
```

```powershell
python watcher.py attack_log
```

This re-ingests every CSV in a folder through the same pipeline. It is **not** needed for live detection.

---

## 7. Machine-learning model

| Item | Detail |
|---|---|
| Algorithm | XGBoost gradient-boosted trees (`XGBClassifier`), multi-class |
| Training data | CSE-CIC-IDS2018 (Canadian Institute for Cybersecurity) |
| Input | 77 numeric flow features in the fixed order of `FEATURE_COLUMNS` |
| Output | Class index → decoded by `LabelEncoder` into one of the 12 labels |
| Confidence | `predict_proba()[predicted_class]` |
| Files | `Backend/model/xgb_IDS_model.json` (native XGBoost format), `Backend/model/label_encoder.pkl` |

**Training scripts.** `ml/train.py`, `ml/test.py` and `ml/check_model.py` are currently **placeholders** that only print "not configured yet". The model was trained elsewhere, and only the exported artefacts are in the repo. To retrain, you would need the CIC-IDS2018 CSVs, matching preprocessing (same 77 columns and order), and to export with `model.save_model("xgb_IDS_model.json")` plus a pickled `LabelEncoder`.

**Why CIC-IDS2018 features work on live traffic.** The model reads only flow *statistics* (sizes, timings, flags), which are visible even when the payload is encrypted (HTTPS). The flip side is that it cannot see request contents, such as an SQL injection string inside a POST body.

---

## 8. Frontend in depth

### 8.1 Routing (`App.jsx`)

| Path | Page | Access |
|---|---|---|
| `/` | LandingPage: hero, features, animated cards, social proof | Public |
| `/how-it-works` | HowItWorksPage: explains the pipeline | Public |
| `/about` | AboutPage | Public |
| `/auth` | AuthPage: Login / Sign Up tabs | Redirects to `/dashboard` if already logged in |
| `/dashboard` | Dashboard | **Protected**: redirects to `/auth` if there is no token |

Pages are lazy-loaded with `React.lazy` + `Suspense`. The JWT lives in `localStorage` under the key `ganshield_token`.

### 8.2 Services and hooks

- **`services/api.js`**: wraps `fetch` for every endpoint, adds the `Authorization` header, and stores the token on login/register. Base URL comes from `VITE_API_URL` (default `http://localhost:8000`).
- **`services/websocket.js`**: connects to `VITE_WS_URL` (`ws://localhost:8000/ws/live`), sends `"ping"` periodically, and reconnects with growing delays (2 s × attempt number).
- **`hooks/useWebSocket.js`**: exposes the connection `status` and `latestEvent`.
- **`hooks/useLiveDetection.js`**: the dashboard's brain. It polls `/stats`, `/logs?limit=5000` and `/capture/status`, keeps up to 200 live events from the WebSocket, and exposes `start/stop capture` actions.
- **`hooks/useIpGeolocation.js`**: batches unique IPs to `/geo/batch` for the map.

### 8.3 Dashboard (`pages/Dashboard.jsx`)

Titled **"GANSHIELD // GEO MATRIX"**. It contains:

- **Control bar**: an interface dropdown (Auto / Loopback / a physical adapter), **Start/Stop Capture**, Refresh, **Reset Benign** (deletes all benign rows), Logout, and a status pill (NOMINAL / under attack).
- **Stat cards**: Total Flows (benign vs attacks), Benign Rate, Live Confidence (average over buffered live events), WebSocket status + capture status.
- **Traffic & Threat Volume (24h)**: a Recharts area chart of traffic vs threats per hour.
- **Threat Geography**: a Leaflet world map plotting public source IPs (private/loopback IPs are not mapped, so local testing shows "No public IPs on the map").
- **Attack-type breakdown** and **Flow Logs table** (`FlowLogsTable.jsx`): filterable, and clicking a row highlights it on the map.

---

## 9. Data flow, step by step

Here is what happens to one HTTP request against the app while capture is on:

1. Your browser opens a TCP connection to `127.0.0.1:8000`.
2. **Npcap loopback** sees the packets. Scapy's BPF filter `tcp port 8000` accepts them, and `_packet_handler` buffers them.
3. After 10 s, `_flush_pcap()` writes `pcap_output/capture_YYYYMMDD_HHMMSS.pcap`.
4. **watchdog** fires, and `_convert_pcap()` → `pcap_to_flows()` builds flow rows with 77 features each.
5. The rows are saved to `flow_output/*.csv`, then `pipeline.ingest_rows()` → `predictor.predict_batch()` runs.
6. Each flow becomes a `FlowLog` row in SQLite and a `{"type":"prediction"}` WebSocket message.
7. The dashboard receives the message (live confidence and counters update), and its periodic poll of `/stats` and `/logs` refreshes the totals, chart, map and table.
8. Separately, the HTTP request itself was logged by the middleware into `request_logs` and broadcast as `{"type":"request"}`.
9. File rotation: if any flow was an attack, the PCAP/CSV pair moves to `attack_log/`. Otherwise only the newest 5 pairs are kept.

---

## 10. Database schema

SQLite file: `Backend/ganshield.db` (created automatically on first start).

**`users`**
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| name | TEXT | |
| email | TEXT UNIQUE, indexed | Login username |
| hashed_password | TEXT | bcrypt |
| created_at | DATETIME | |
| is_active | BOOLEAN | |

**`flow_logs`**: one row per classified flow
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| timestamp | DATETIME, indexed | UTC time of ingestion |
| label | TEXT, indexed | Predicted class |
| confidence | FLOAT | 0–1 |
| is_attack | BOOLEAN, indexed | |
| src_ip, dst_ip | TEXT | |
| src_port, dst_port | INTEGER | |
| protocol | TEXT | 6 = TCP, 17 = UDP |
| raw_features | TEXT | JSON of all 77 features |

**`request_logs`**: one row per HTTP request
| Column | Type |
|---|---|
| id, timestamp, method, path, status_code, duration_ms, client_ip, user_agent, content_length | … |

To inspect the database:

```powershell
conda activate ipd
```

```powershell
python -c "import sqlite3;c=sqlite3.connect(r'C:\IPD\GANShield_IDS\Backend\ganshield.db');print(c.execute('select label,count(*) from flow_logs group by label').fetchall())"
```

---

## 11. REST and WebSocket API reference

Base URL: `http://localhost:8000`. Interactive docs: **http://localhost:8000/docs**.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/register` | – | JSON `{name, email, password}` → `{access_token}` |
| POST | `/auth/login` | – | Form `username=<email>&password=…` → `{access_token}` |
| GET | `/auth/me` | JWT | Current user's name and email |
| POST | `/predict/live` | – | One flow (features + IPs) → predict, store, broadcast |
| POST | `/predict/live/batch` | – | List of flows → same as above |
| POST | `/predict/single` | JWT | Predict one feature vector (not stored) |
| POST | `/predict/batch` | JWT | Predict many feature vectors (not stored) |
| GET | `/stats` | JWT | Totals, attack rate, top 5 attacks, 20 latest alerts |
| GET | `/logs?limit=100&attack_only=false` | JWT | Flow history |
| DELETE | `/logs/benign` | JWT | Delete all benign flow rows |
| GET | `/requests/logs?limit=100` | JWT | HTTP request log (max 1000) |
| GET | `/geo/ip/{ip}` | JWT | Geolocate one IP |
| POST | `/geo/batch` | JWT | `{ips:[…]}` → map of IP → geo info |
| POST | `/capture/start?interface=Loopback` | JWT | Start capture + watcher |
| POST | `/capture/stop` | JWT | Stop capture + watcher |
| GET | `/capture/status` | JWT | Running flags, interface, available interfaces, BPF filter, ports |
| GET | `/health` | – | `{status, model_loaded, timestamp}` |
| WS | `/ws/live` | – | Server pushes `prediction` / `request` messages. Client may send `"ping"` → `{"type":"pong"}` |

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

### Backend: `Backend/.env` (any field from `config.py` can be overridden)
| Variable | Default | Meaning |
|---|---|---|
| `PORT` | 8000 | Used as the fallback monitored port |
| `MONITORED_PORTS` | `[8000]` | Ports captured; becomes the BPF filter |
| `PCAP_FLUSH_INTERVAL_S` | 10 | Seconds per capture file |
| `CAPTURE_INTERFACE` | `Loopback` | Default Npcap adapter |
| `SECRET_KEY` | built-in dev key | **Change for any real deployment** |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 1440 | JWT lifetime |
| `DATABASE_URL` | `sqlite:///Backend/ganshield.db` | SQLAlchemy URL |
| `MODEL_PATH`, `ENCODER_PATH` | `Backend/model/...` | ML artefacts |

---

## 13. Detailed setup and run guide

### 13.1 Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Node.js | ≥ 18 (tested on 22.17) | Includes npm |
| Python | **3.11 recommended** | The pinned versions (numpy 1.26.4, pydantic 2.7.4, scikit-learn 1.5.0) have **no wheels for Python 3.13**, so use 3.11 (or 3.10/3.12) |
| Npcap | latest | https://npcap.com. Install with **"Support loopback traffic"** enabled. Needed only for live capture |
| Git | any | |

### 13.2 Clone

```powershell
git clone https://github.com/AmanGupta1354/GANShield_IDS.git
```

```powershell
cd GANShield_IDS
```

### 13.3 Backend environment

**Option A: conda (what this machine uses; the env is called `ipd`)**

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

> `requirements.txt` is saved as UTF-16. pip reads it correctly because the file has a byte-order mark. If some tool complains, re-save it as UTF-8.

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

Add `--reload` while developing to auto-restart on code changes.

### 13.6 Start the frontend (second terminal, project root)

```powershell
npm run dev
```

Vite prints `Local: http://localhost:5173/`. Open it in your browser.

### 13.7 Production build (optional)

```powershell
npm run build
```

```powershell
npm run preview
```

The static site is written to `dist/`. Serve it with any static host and run the backend separately (for example, Uvicorn behind nginx). Remember to add the production origin to the CORS list in `main.py` and set a real `SECRET_KEY`.

### 13.8 One-click start inside Claude Code (this machine)

A launch configuration was added at `.claude/launch.json` (with helper `.claude/run-backend.cmd`). It defines two servers, **backend** and **frontend**, so Claude Code's preview panel can start both. It is not needed when running by hand.

---

## 14. Using the application

1. Open **http://localhost:5173**. The landing page plays a text-scramble hero animation.
2. Click **Login** in the navbar (or go to `/auth`) → choose **Sign Up** → enter a name, a valid email (for example `name@example.com`) and a password → **Create Account**. You are redirected to `/dashboard`.
3. The **WebSocket** card should say **Connected**.
4. Pick an interface (leave **Auto/Loopback** for local testing) and click **Start Capture**. The button turns red ("Stop Capture").
5. Generate traffic to port 8000. Using the dashboard already does this, or run:
   ```powershell
   1..30 | ForEach-Object { Invoke-WebRequest http://127.0.0.1:8000/docs -UseBasicParsing | Out-Null }
   ```
6. About 10–20 seconds later, **Total Flows**, **Benign Rate**, **Live Confidence**, the traffic chart and the flow table fill in.
7. **Reset Benign** clears benign rows so attacks stand out. **Stop Capture** ends sniffing. **Logout** clears the token.

**Verified on this machine (4 Dec 2026):** backend and frontend started, sign-up worked, the dashboard connected over WebSocket, capture on the Npcap loopback produced PCAP files, and **105 real flows were extracted and classified** (all Benign, average confidence about 97%) and shown live on the dashboard.

To see attack classifications, you need traffic that statistically resembles CIC-IDS2018 attacks. For example, run an HTTP flood or slow-HTTP tool against **your own** local server only (Slowloris/SlowHTTPTest/Hulk-style). Never point such tools at systems you do not own.

---

## 15. Testing

```powershell
cd Backend
```

```powershell
python -m pytest tests/ -v
```

**Result on this machine: 18 passed.** Coverage:

| File | What it checks |
|---|---|
| `test_config.py` | BPF filter for one port, many ports, and the fallback to `PORT` |
| `test_pipeline.py` | CSV column mapping, bad/missing values, predict + persist, empty input, no event loop bound |
| `test_pcap_to_csv.py` | Flow extraction from a synthetic PCAP and port scoping |
| `test_main.py` | `/health`, register/login, duplicate email, `/predict/live`, `/stats` auth, `/capture/status`, request logging |

Tests use a temporary SQLite file (see `tests/conftest.py`) and the real bundled model.

Frontend lint:

```powershell
npm run lint
```

---

## 16. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `pip install` fails building numpy/pydantic-core | You are on Python 3.13. Use a Python 3.11 env |
| `ModuleNotFoundError: config` | Uvicorn was started outside `Backend/`. `cd Backend` first |
| `Extra inputs are not permitted` (VITE_API_URL) at startup | Started from the root folder, so pydantic-settings read the frontend `.env`. Start from `Backend/` |
| `/health` shows `"model_loaded": false` | `Backend/model/*.json` / `*.pkl` are missing, or xgboost/scikit-learn versions differ. Reinstall the pinned requirements |
| Sign-up shows **`[object Object]`** | The backend returned a 422 validation error (for example, an email with a reserved domain such as `.test` or `.local`, or a missing field). Use a normal address like `name@example.com`. (The UI prints the error list as an object; see Section 17) |
| "Capture interface … not available to Scapy" | Npcap is missing, or was installed without loopback support. Reinstall Npcap with "Support loopback traffic" |
| Capture starts but 0 flows | Flows had not finished inside the 10 s window, or no traffic hit port 8000. Generate more requests or raise `PCAP_FLUSH_INTERVAL_S` |
| Dashboard says WebSocket disconnected | The backend is not running on 8000, or `VITE_WS_URL` is wrong |
| CORS error in the browser console | The frontend runs on a port not in `allow_origins` (5173/5174/3000). Add it in `main.py` |
| Port 8000 already in use | Stop the old Uvicorn (`Get-NetTCPConnection -LocalPort 8000`), or change `PORT`/`MONITORED_PORTS` and `VITE_API_URL`/`VITE_WS_URL` together |
| Permission errors when sniffing | Run the terminal as Administrator, or install Npcap without the "admin-only" restriction |

---

## 17. Known limitations and observations

Things noticed while studying and running the project. None of them stopped it from running.

1. **Error display on the auth form.** FastAPI 422 responses carry `detail` as a list, and `services/api.js` passes it to `new Error(...)`, so the UI shows `[object Object]`. Joining `detail[].msg` would show a readable message.
2. **Flow direction can be reversed.** `pcap_to_csv` treats the first packet seen in each 10-second file as "forward". When a connection spans two capture files, the second file can see the server's reply first, giving rows with `src_port 8000` and an ephemeral `dst_port`. Since `Dst Port` is a model feature, this can affect predictions.
3. **ML training code is not in the repo.** The `ml/*.py` scripts are placeholders. Only the trained artefacts exist.
4. **Unauthenticated ingest endpoints.** `/predict/live` and `/predict/live/batch` need no token, so anyone who can reach the API can insert flow rows. That is fine on localhost, but protect them before exposing the server.
5. **Default `SECRET_KEY`** is hard-coded in `config.py`. Override it in `Backend/.env` for anything beyond local use.
6. **Python version.** The README says Python ≥ 3.9, but the pinned packages require Python ≤ 3.12 in practice.
7. **`ganshield.db` and sample captures are committed** even though `.gitignore` lists the DB. Running the app modifies the DB, and the watcher's rotation deletes the committed sample PCAP/CSV files (restore them with `git restore Backend/pcap_output Backend/flow_output`).
8. **Payload-blind by design.** Flow statistics cannot detect content-based attacks (for example, an SQLi string in a request body). The request-log channel gives visibility but is not fed to the model.
9. **Geo map** relies on the free `ip-api.com` service (HTTP, rate-limited) and shows nothing for private/loopback IPs.

---

## 18. Glossary

| Term | Meaning |
|---|---|
| **IDS** | Intrusion Detection System: monitors traffic and flags malicious activity |
| **Flow** | All packets between the same (src IP, dst IP, src port, dst port, protocol) within a timeout |
| **CICFlowMeter** | Java tool from the Canadian Institute for Cybersecurity that turns PCAPs into flow features. Re-implemented here in Python |
| **CIC-IDS2018** | Public labelled dataset of benign and attack flows used to train the model |
| **PCAP** | Standard file format for captured packets |
| **BPF filter** | Berkeley Packet Filter expression (for example `tcp port 8000`) that limits which packets are captured |
| **Npcap** | Windows packet-capture driver used by Scapy, including the loopback adapter |
| **XGBoost** | Gradient-boosted decision-tree library used for classification |
| **IAT** | Inter-Arrival Time: the time between consecutive packets |
| **JWT** | JSON Web Token used for stateless login sessions |
| **WebSocket** | Persistent two-way connection used to push live detections to the browser |
