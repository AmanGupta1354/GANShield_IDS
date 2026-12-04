# Demonstrating a real attack against GANShield IDS

This guide sets up a small, isolated lab so you can launch a **real** attack
from a Kali Linux VM against your running GANShield app, watch the detector
react live, and — most importantly — **prove to a mentor that the detection
is genuine**, not a staged screenshot.

> ⚠️ **Only attack machines you own, on a network you control.** Everything
> here runs inside a host-only virtual network with no route to the internet
> or your college/home LAN. Running these tools against anyone else's systems,
> or over a shared network, is illegal without written permission. Keep every
> attack short.

---

## 0. The honest part: what this detector can and cannot show

GANShield classifies the **shape** of each network flow (packet sizes, timing,
TCP flags, rates) with an XGBoost model trained on CSE-CIC-IDS2018. It never
reads the request body. That decides what you can demonstrate:

| Attack | Shows up? | Why |
|---|---|---|
| **HTTP flood** (Hulk, GoldenEye) | ✅ Best choice | Thousands of short connections to port 8000 — exactly what the model was trained on |
| **SYN flood** (hping3) | ✅ Yes | Flags/rate look nothing like normal browsing |
| **Slow attacks** (Slowloris, SlowHTTPTest) | ⚠️ Delayed | Connections stay open, so flows don't "complete" until they close — see §6 for the flush tweak |
| **SSH / FTP brute force** | ⚠️ Only with extra setup | Needs that service running **and** its port added to `MONITORED_PORTS` (§7) |
| **SQL injection** | ❌ Not at flow level | The attack is in the request body, which a flow model cannot see — it will look Benign. This is a real, honest limitation to mention, not a bug |

**Set expectations honestly.** The model was trained in a different lab, so it
may label your flood as the exact class (e.g. *DoS attacks-Hulk*), a *different*
attack class, or occasionally even *Benign*, and it may flag some normal
traffic as an attack. That is normal for an ML IDS. Your demo proves two
things regardless of the exact label:

1. The pipeline **captures and processes real malicious traffic** end to end.
2. You can **tell a genuine detection from a fake one** (§5) — which is the
   real question your mentor is asking.

---

## 1. The lab at a glance

```
┌─────────────────────────── Your Windows PC (the "host") ──────────────────────────┐
│                                                                                    │
│   GANShield backend  ──  uvicorn on 0.0.0.0:8000   (the target)                    │
│   GANShield dashboard — you watch it at http://localhost:5173                       │
│                                                                                    │
│   Host-only adapter: 192.168.56.1   ◄───────────────┐  attack traffic              │
└──────────────────────────────────────────────────── │ ───────────────────────────┘
                                                        │
┌──────────────────── Kali Linux VM (the "attacker") ── │ ──────────────────────────┐
│   Host-only adapter: 192.168.56.101                   ┘                            │
│   runs hulk / goldeneye / slowhttptest / hping3  ──►  http://192.168.56.1:8000     │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- The **attacker needs no GANShield account.** It just sends packets to port
  8000. App login matters only for *viewing* the dashboard (that's you, on the
  host). "Same or different account" is irrelevant to the detector — it watches
  the network, not who is logged in.
- You watch the dashboard on the host at `localhost:5173` as usual; nothing
  about the frontend needs to change.

---

## 2. Create the two machines

### 2.1 Install VirtualBox + Kali

1. Install **VirtualBox** on your Windows PC (https://www.virtualbox.org).
2. Download the **Kali Linux VirtualBox image** (pre-built VM) from
   https://www.kali.org/get-kali/#kali-virtual-machines and import it
   (File → Import Appliance). Default login is `kali` / `kali`.

VMware Workstation Player works just as well if you prefer it; the only part
that differs is the network-adapter naming in §2.2.

### 2.2 Put both machines on one isolated network

Use a **Host-only** network so the VM can reach your PC but nothing leaks out.

1. VirtualBox → **Tools → Network → Host-only Networks → Create**. You'll get
   an adapter like `VirtualBox Host-Only Ethernet Adapter` with host IP
   `192.168.56.1` and a DHCP server handing out `192.168.56.x`.
2. Kali VM → **Settings → Network → Adapter 1 → Attached to: Host-only
   Adapter**, and pick the adapter from step 1.
3. Boot Kali. Confirm its address:
   ```bash
   ip addr show | grep "inet "
   ```
   You should see something like `192.168.56.101`. Note it — that is your
   **attacker IP**, and it's what must appear in the flow log to prove the
   attack is real.

> If you only have NAT networking, use a **NAT Network** (not plain "NAT") so
> the host is reachable, or add a second Host-only adapter. Host-only is the
> cleanest and safest for a demo.

---

## 3. Make the host reachable from the VM

By default your dev server and firewall only allow local connections. Three
changes on the **host** open it to the VM (and nothing else).

### 3.1 Bind the backend to all interfaces

Stop the backend, then start it bound to `0.0.0.0` so the VM can connect:

```powershell
cd C:\IPD\GANShield_IDS\Backend
```
```powershell
conda activate ipd
```
```powershell
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

### 3.2 Allow port 8000 through Windows Firewall (host-only network only)

Run **PowerShell as Administrator** once:

```powershell
New-NetFirewallRule -DisplayName "GANShield demo 8000" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 -Profile Private
```

Make sure the host-only adapter is on the **Private** profile, not Public.
Remove the rule after the demo:

```powershell
Remove-NetFirewallRule -DisplayName "GANShield demo 8000"
```

### 3.3 Prove the VM can reach the app

From **Kali**, before any attack:

```bash
curl http://192.168.56.1:8000/health
```

You should get `{"status":"ok","model_loaded":true,...}`. If this fails, fix
networking/firewall first — no attack will be seen until this works.

---

## 4. Capture on the right adapter

This is the step people miss. By default GANShield captures on the **Loopback**
adapter, which only sees traffic that stays on the host. Traffic from the Kali
VM arrives on the **host-only adapter**, so you must capture there.

1. Open the dashboard on the host: `http://localhost:5173`, sign in.
2. In the interface dropdown (top of the dashboard), choose the adapter whose
   IP is **192.168.56.1** (the VirtualBox host-only adapter) — **not**
   "Default interface (Loopback)".
3. Click **Start capture**. The status line should read
   `Capturing tcp port 8000 on <that adapter>`.

Leave `MONITORED_PORTS` at `[8000]` for HTTP attacks (that's where the app is).

---

## 5. Prove a detection is REAL (the key section)

Before attacking, build the evidence that lets you — and your mentor — trust
the dashboard. Do all four and a fake would be obvious.

### 5.1 Capture a clean baseline

With capture running and **no attack**, browse the app normally from the host
for ~30 seconds. The flow log should be almost entirely **Benign**, at a low
rate. Screenshot it. This is your "before".

### 5.2 Watch an independent packet capture at the same time

The dashboard is the thing under test, so verify it against a tool it doesn't
control. On the **host**, in a second terminal, run Wireshark (or `tshark`) on
the **same host-only adapter**, filtered to the app port:

```powershell
# Wireshark capture filter:  tcp port 8000 and host 192.168.56.101
```

When you attack, Wireshark should show the **same flood** of packets from
`192.168.56.101` that the dashboard reacts to. Two independent tools seeing the
same traffic is strong proof it's genuine.

### 5.3 Match the source IP

Every flow the attack produces must show **Source `192.168.56.101`** (your Kali
IP) in the flow log and on the map's "Traffic sources". A staged demo couldn't
make a real external IP appear on demand. Use the flow log's search box to
filter to `192.168.56.101`.

### 5.4 Correlate timing and cross-check the raw records

- Flows from the attacker appear **only while the tool runs** and stop within
  ~10–20 s of you stopping it. Note the wall-clock time you start/stop.
- The dashboard isn't the only record. The same flows are written to disk and
  the database, so you can show the underlying evidence:
  ```powershell
  # Raw extracted-flow CSVs (one per 10 s capture):
  Get-ChildItem C:\IPD\GANShield_IDS\Backend\flow_output\
  ```
  ```powershell
  # Count verdicts per label straight from the database:
  conda activate ipd; python -c "import sqlite3;c=sqlite3.connect(r'C:\IPD\GANShield_IDS\Backend\ganshield.db');print(c.execute('select label,count(*) from flow_logs group by label order by 2 desc').fetchall())"
  ```
  The counts there must match what the dashboard shows. If they do, the
  dashboard is reporting real stored data, not a canned animation.

**The contrast is the demonstration:** baseline (low, all Benign) → attack
(sudden spike, flagged flows, all from the Kali IP, confirmed in Wireshark and
the database) → stop (returns to baseline).

---

## 6. Launch the attacks (from Kali)

Run each for **10–20 seconds**, watch the dashboard, then stop. Target the
monitored port, 8000. These will genuinely strain your single-process dev
server, so keep bursts short.

Set the target once:

```bash
TARGET=192.168.56.1
```

### 6.1 HTTP flood — Hulk (best first demo)

```bash
# Kali ships a copy; otherwise: git clone https://github.com/grafov/hulk
python3 /usr/share/hulk/hulk.py http://$TARGET:8000/
```

Thousands of short HTTP connections → many completed flows → the flow count
spikes within one 10 s flush and flows are flagged from your Kali IP.

### 6.2 HTTP flood — GoldenEye

```bash
# apt-get install goldeneye   (or git clone https://github.com/jseidl/GoldenEye)
goldeneye http://$TARGET:8000/ -w 50 -s 100
```

### 6.3 SYN flood — hping3

```bash
sudo hping3 -S -p 8000 --flood $TARGET
```

A pure SYN flood (half-open connections at high rate). Stop it quickly with
Ctrl-C — `--flood` sends as fast as it can.

### 6.4 Slow attacks — slowhttptest (read §6.5 first)

```bash
# Slowloris-style (slow headers):
slowhttptest -c 500 -H -i 10 -r 50 -u http://$TARGET:8000/ -x 24 -p 3
```

### 6.5 Why slow attacks lag, and how to make them show

Slowloris/SlowHTTPTest keep connections **open**. A flow only becomes a row
once it **completes** (FIN/RST or timeout), so while the attack holds
connections open, few flows close and the dashboard looks quiet — until you
stop the tool (connections close) or the 120 s flow timeout hits. For a live
demo, either:

- prefer Hulk/GoldenEye/hping3 (lots of short, completed flows), or
- shorten the capture flush so completed slow-flows surface sooner — add to
  `Backend/.env` and restart the backend:
  ```
  PCAP_FLUSH_INTERVAL_S=5
  ```

---

## 7. Optional: demonstrate a brute-force class

The brute-force labels (SSH/FTP) only make sense if that service is running and
its port is **monitored**. Example for SSH:

1. On the host, run an SSH server (e.g. enable OpenSSH Server in Windows
   Optional Features) on port 22.
2. Add port 22 to monitoring — `Backend/.env`:
   ```
   MONITORED_PORTS=[8000,22]
   ```
   Restart the backend and Start capture again (the BPF filter becomes
   `tcp port 8000 or tcp port 22`).
3. From Kali, brute-force it against your own throwaway account:
   ```bash
   hydra -l demo -P /usr/share/wordlists/rockyou.txt ssh://$TARGET
   ```

The repeated login attempts produce many short SSH flows from the Kali IP.

---

## 8. A 5-minute script for the mentor demo

1. Show the lab: host (GANShield) and Kali, both on `192.168.56.x`, isolated.
2. On Kali: `curl http://192.168.56.1:8000/health` → proves reachability.
3. Dashboard: capture on the host-only adapter, **Clear benign flows**, show
   the quiet baseline. Start Wireshark on the same adapter.
4. On Kali: run Hulk for ~15 s.
5. Dashboard: the traffic chart spikes, flagged flows appear, all with Source
   `192.168.56.101`. Show the same flood in Wireshark, and the matching counts
   from the database query in §5.4.
6. Stop the attack → the rate falls back to baseline.
7. State the honest limits (§0): flow-based, so SQL injection would look benign;
   the model may not always name the exact attack class, but the pipeline
   genuinely detects and records the malicious traffic.

---

## 9. Tear down

```powershell
Remove-NetFirewallRule -DisplayName "GANShield demo 8000"
```

- Stop capture on the dashboard; switch the interface back to **Loopback**.
- Revert `Backend/.env` if you changed `PCAP_FLUSH_INTERVAL_S` or
  `MONITORED_PORTS`.
- Power off the Kali VM. The host-only network reaches nothing else, so there
  is nothing further to clean up.
