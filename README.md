<div align="center">

# CamHUB

**Monitor IP cameras from different brands, control PTZ, and review local recordings in one browser dashboard.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Edge AI](https://img.shields.io/badge/Edge%20AI-ONNX%20%7C%20DirectML-00A4EF?style=for-the-badge)
![ONVIF](https://img.shields.io/badge/PTZ-ONVIF%20Profile%20S-3BE8B0?style=for-the-badge)
![Privacy](https://img.shields.io/badge/Zero%20Cloud-LAN%20First-6AA9E8?style=for-the-badge)

[Set up your cameras](#how-to-set-up-camhub-with-your-own-cctv) · [Explore features](#featured-capabilities) · [Keyboard shortcuts](#keyboard-shortcuts)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/dashboard-dark.png">
  <img src="docs/assets/dashboard.png" alt="CamHUB dashboard showing five camera tiles, camera health, host resource usage, and stream throughput" width="100%">
</picture>

*Captured from the CamHUB dashboard with sample camera names and metrics. Video feeds are hidden for privacy.*

[Light mode](docs/assets/dashboard.png) · [Dark mode](docs/assets/dashboard-dark.png)

</div>

---

## Why CamHUB?

Most budget and mixed-brand CCTV cameras trap you inside vendor-locked mobile apps, cloud subscriptions, or multiple incompatible browser plugins. **CamHUB** brings all of your cameras into a single lightweight local web dashboard without sending video or credentials to third-party servers:

- **Works with Mixed-Brand Cameras:** Unifies standard **RTSP** IP cameras (Hikvision, Dahua, Tapo, Reolink, etc.), **O-Kam Pro / VStarcam** multi-lens cameras, **ONVIF** motorized PTZ cameras, and **V380 Pro** P2P cameras (`V380Decoder`).
- **Zero-Cloud Privacy:** Streams, snapshots, recordings, AI inference, and user credentials stay on your host machine. Secrets live in `.env` (never committed) and are automatically redacted from logs, metrics, and diagnostic bundles.
- **Single-Port Remote Access Ready:** Built-in reverse proxy routes (`/proxy/stream/<id>`, `/proxy/snapshot/<id>`, `/proxy/metrics/<id>`) let you monitor every camera securely over one HTTPS **Ngrok** tunnel with zero Mixed Content errors.

---

## Featured Capabilities

| Area | What CamHUB Includes |
|---|---|
| **Live View & Multi-Lens** | Focus & Grid views, digital zoom & pan (`1.0x–4.0x`), 3-in-1 hardware lens selector, Three Screens O-Kam Pro view, circular-reveal Dark/Light theme (`T`), and Quick Finder (`Ctrl+K`). |
| **ONVIF PTZ Control** | 8-way directional D-Pad, Continuous & Step (pulse) modes, optical/digital zoom, up to 10 presets, WS-Security `UsernameToken` Digest + HTTP Digest auth, and keyboard control. |
| **Local Edge AI & Motion** | Frame-differencing motion tracker paired with ONNX object detection (`onnxruntime-directml` GPU or CPU fallback) for `person`, `car`, `motorcycle`, and `animal` with ROI zones. |
| **NVR Recording & Playback** | FFmpeg segmented `.mp4` recording (manual continuous, timed, or auto-triggered on motion), in-browser playback with HTTP `206` Range seeking, and playback/recording delete locks. |
| **Smart Storage Retention** | Configurable age & disk quota limits for recordings, event snapshots, and temp/corrupt files, plus self-healing index reconciliation (`recordings_index.json` / `events_index.json`). |
| **Health & Auto-Recovery** | Multi-signal monitoring (TCP port, HTTP metrics, frame freshness, frozen-frame hashing) with exponential backoff restarts and per-camera circuit breakers. |
| **Notifications & Diagnostics** | Cooldown-grouped alerts with plain-text Telegram Bot delivery, plus one-click redacted diagnostic ZIP bundles (port checks, logs, system metrics, sanitized config). |
| **Role-Based Security** | Host-generated bootstrap token setup, PBKDF2-HMAC-SHA256 user passwords (`admin` / `viewer`), HMAC-signed `HttpOnly` session cookies, origin checks, and login rate limiting. |

---

## Architecture Overview

```mermaid
flowchart LR
    subgraph Cameras["Your Local CCTV Cameras"]
        RTSP["Generic RTSP / IP Cam\n(Hikvision, Dahua, Tapo, Reolink)"]
        OKAM["O-Kam / VStarcam\n(Multi-Lens RTSP + ONVIF)"]
        V380["V380 Pro Camera\n(LAN P2P)"]
    end

    subgraph Adapters["Local Stream Bridges"]
        OA["core/okam_adapter.py\n(FFmpeg RTSP → MJPEG & Snapshot)"]
        V3D["V380Decoder\n(Local HTTP + ONVIF Bridge)"]
    end

    subgraph Core["server.py · CamHubRuntime"]
        HM["Health Monitor & Auto-Recovery"]
        REC["Recording Manager (FFmpeg MP4)"]
        AI["Motion & Edge AI (ONNX / DirectML)"]
        PTZ["PTZ Service (ONVIF SOAP / HTTP)"]
        AUTH["AuthManager & RBAC"]
        NOTIF["Notification Center & Telegram"]
    end

    subgraph Clients["Browser & Remote Access"]
        WEB["web/ SPA Dashboard\n(http://127.0.0.1:3000)"]
        NGROK["Optional Ngrok HTTPS Tunnel\n(Single Port 3000 Proxy)"]
    end

    RTSP --> OA
    OKAM --> OA
    V380 --> V3D
    OKAM -. "Direct ONVIF PTZ" .-> PTZ
    OA --> Core
    V3D --> Core
    Core --> WEB
    WEB -. "Optional Remote HTTPS" .-> NGROK
```

---

## How to Set Up CamHUB with Your Own CCTV

You can connect **any RTSP-capable IP camera, ONVIF PTZ camera, O-Kam/VStarcam, or V380 camera** on your network in a few minutes.

### Prerequisites

1. **Python 3.10+**
2. **FFmpeg** installed and available on your system `PATH` (used by `core/okam_adapter.py` and `core/recording_manager.py`).
   - Verify with: `ffmpeg -version`
3. *(Optional)* **.NET SDK** — only needed if you have **V380 Pro** cameras decoded via `V380Decoder`.
4. *(Optional)* **Node.js 20+** — only needed to run the frontend unit test suite (`tests/web_app.test.cjs`).
5. *(Optional)* **Ngrok CLI** — only needed if you want secure HTTPS access outside your home/office LAN.

---

### Step 1: Clone & Install Python Dependencies

```powershell
git clone https://github.com/Daff77/CamHUB.git
cd CamHUB
pip install -r requirements.txt
```

> **Tip:** `requirements.txt` includes `onnxruntime-directml` for GPU-accelerated AI detection on Windows. If no DirectML GPU is available, CamHUB automatically falls back to CPU inference.

---

### Step 2: Configure Secrets in `.env`

Copy `.env.example` to `.env` and fill in your local camera credentials (`.env` is git-ignored so your passwords stay private):

```powershell
Copy-Item .env.example .env
```

Edit `.env` with your own camera IPs, usernames, and passwords:

```dotenv
# Example custom camera variables (reference them in config/services_config.json)
CAMHUB_CAM1_IP=192.168.1.50
CAMHUB_CAM1_USER=admin
CAMHUB_CAM1_PASS=your_camera_password

# Optional Telegram alerts
CAMHUB_TELEGRAM_BOT_TOKEN=
CAMHUB_TELEGRAM_CHAT_ID=
```

---

### Step 3: Add Your Own CCTV Cameras (`config/services_config.json`)

CamHUB reads its camera fleet from [`config/services_config.json`](config/services_config.json) (you can start from [`config/services_config.example.json`](config/services_config.example.json)). Below are ready-to-use templates for the most common CCTV setups:

#### Option A: Any Standard RTSP IP Camera (Hikvision, Dahua, TP-Link Tapo, Reolink, etc.)

CamHUB includes [`core/okam_adapter.py`](core/okam_adapter.py), which works as a **universal RTSP-to-MJPEG bridge** for any RTSP URL using FFmpeg. Give each camera a unique `id`, `port`, and `rtsp://` command:

```json
{
  "id": "front-gate",
  "name": "Front Gate · Hikvision",
  "ip": "${CAMHUB_CAM1_IP:-192.168.1.50}",
  "port": 8080,
  "type": "rtsp",
  "ptzSupported": false,
  "rtspUrl": "rtsp://${CAMHUB_CAM1_USER:-admin}:${CAMHUB_CAM1_PASS}@${CAMHUB_CAM1_IP:-192.168.1.50}:554/Streaming/Channels/101",
  "rtspTransport": "tcp",
  "streamPath": "/stream.mjpg",
  "snapshotPath": "/snapshot",
  "metricsPath": "/api/metrics",
  "cmd": [
    "python", "-u", "core/okam_adapter.py",
    "--host", "127.0.0.1",
    "--port", "8080",
    "--camera-id", "front-gate",
    "--rtsp", "rtsp://${CAMHUB_CAM1_USER:-admin}:${CAMHUB_CAM1_PASS}@${CAMHUB_CAM1_IP:-192.168.1.50}:554/Streaming/Channels/101"
  ]
}
```

<details>
<summary>Common RTSP URL paths by CCTV brand</summary>

| Brand / Device | Typical RTSP Path |
|---|---|
| **Hikvision** | `rtsp://USER:<PASSWORD>@IP:554/Streaming/Channels/101` (main) / `102` (sub) |
| **Dahua / Amcrest** | `rtsp://USER:<PASSWORD>@IP:554/cam/realmonitor?channel=1&subtype=0` |
| **TP-Link Tapo** | `rtsp://USER:<PASSWORD>@IP:554/stream1` (HD) / `stream2` (SD) |
| **Reolink** | `rtsp://USER:<PASSWORD>@IP:554/h264Preview_01_main` |
| **O-Kam / VStarcam** | `rtsp://USER:<PASSWORD>@IP:10554/tcp/av0_0` (or `10555/tcp/av0_0`) |

> **Tip:** If your camera password contains special characters like `@`, `#`, or `:`, URL-encode them (e.g. `@` → `%40`) inside the RTSP URL, or verify the URL first with `ffplay "rtsp://..."`.

</details>

#### Option B: Camera with Motorized ONVIF PTZ

If your camera supports **ONVIF Profile S** pan/tilt/zoom (such as O-Kam Pro PTZ or generic ONVIF cameras), add the `onvif*` fields and set `"ptzSupported": true`:

```json
{
  "id": "ptz-driveway",
  "name": "Driveway · ONVIF PTZ",
  "ip": "${CAMHUB_PTZ_IP:-192.168.1.60}",
  "port": 8082,
  "type": "okam",
  "ptzSupported": true,
  "rtspUrl": "rtsp://${CAMHUB_PTZ_USER:-admin}:${CAMHUB_PTZ_PASS}@${CAMHUB_PTZ_IP:-192.168.1.60}:10555/tcp/av0_0",
  "rtspTransport": "tcp",
  "streamPath": "/api/cameras/ptz-driveway/stream.mjpg",
  "snapshotPath": "/api/cameras/ptz-driveway/snapshot",
  "metricsPath": "/api/cameras/ptz-driveway/metrics",
  "onvifHost": "${CAMHUB_PTZ_IP:-192.168.1.60}",
  "onvifPort": "${CAMHUB_PTZ_ONVIF_PORT:-10080}",
  "onvifPtzPath": "/onvif/ptz_services",
  "onvifProfileToken": "${CAMHUB_PTZ_ONVIF_PROFILE:-PROFILE_000}",
  "onvifUsername": "${CAMHUB_PTZ_USER:-admin}",
  "onvifPassword": "${CAMHUB_PTZ_PASS}"
}
```

> CamHUB automatically supports both **WS-Security `UsernameToken` Digest** and **HTTP Digest** challenge authentication when talking to your ONVIF device.

#### Option C: Multi-Camera Shared Adapter (e.g., O-Kam Multi-Lens)

Multiple RTSP cameras can share one `core/okam_adapter.py` HTTP listener on port `8082` (each lens gets its own worker, frame buffer, and `/api/cameras/<id>/stream.mjpg` endpoint). See [`config/services_config.example.json`](config/services_config.example.json) for a full 3-camera shared-port example (`okam_1`, `okam_2`, `okam_3`).

#### Option D: V380 Pro P2P Cameras (`V380Decoder`)

If you use V380 P2P cameras, configure the `cmd` array pointing to your local `V380Decoder` `.csproj` (set `CAMHUB_V380_CSPROJ` in `.env`) with unique `--http-port` (`8080`, `8081`, …) and `--rtsp-port` (`8554`, `8555`, …) per camera.

---

### Step 4: Launch CamHUB & Complete Initial Admin Setup

1. **Start the server:**
   ```powershell
   python server.py --port 3000
   ```
   *(On Windows, you can also double-click [`scripts/start_server.bat`](scripts/start_server.bat).)*

2. **Open the dashboard in your browser:**
   ```text
   http://127.0.0.1:3000
   ```

3. **Sign in & complete one-time setup:**
   - On first launch, CamHUB creates a host-only bootstrap token at `config/auth_bootstrap.token`.
   - Copy that token into the **Initial CamHUB Admin Setup** dialog in the browser and create your **Admin** password (and optional **Viewer** read-only password).

4. **Start your cameras:**
   - Click **"Run all"** in the top toolbar to start all configured camera adapters/decoders automatically.

---

### Step 5 (Optional): Remote HTTPS Access with Ngrok

Access your dashboard and all live feeds from your phone outside your LAN over a single HTTPS URL:

```powershell
# PowerShell launcher (auto-detects or starts CamHUB on port 3000, then starts ngrok)
.\scripts\start_ngrok.ps1 -Port 3000
```

Or double-click [`start_ngrok.bat`](start_ngrok.bat) in the project root. See [`docs/NGROK_SETUP.md`](docs/NGROK_SETUP.md) for Ngrok authtoken setup and `--basic-auth` tips.

---

### Step 6 (Optional): Telegram Alert Notifications

1. Create a bot via `@BotFather` and find your Chat ID.
2. Set `CAMHUB_TELEGRAM_BOT_TOKEN` and `CAMHUB_TELEGRAM_CHAT_ID` in `.env`.
3. Set `"notifications": { "telegram": { "enabled": true } }` in `config/services_config.json`.
4. Use the **Telegram Bot** test modal under the **Notifications** tab (`7`) to send a live verification message.

---

## Keyboard Shortcuts

| Key | Action |
|---|---|
| `1` – `8` | Switch tabs (`Live View`, `Dashboard`, `Playback`, `Events & AI`, `Storage`, `Diagnostics`, `Notifications`, `Setup`) *(when PTZ panel is closed)* |
| `Ctrl+K` / `Cmd+K` | Open Quick Search & Command Palette |
| `F` | Toggle Fullscreen in Live View |
| `+` / `−` / `0` | Digital Zoom In / Out / Reset (or Optical PTZ Zoom when PTZ panel is open) |
| `↑` `↓` `←` `→` | Pan / Tilt camera *(Admin only, Live View, PTZ panel open on a PTZ-supported camera)* |
| `Space` | Emergency PTZ Stop *(when PTZ panel is active)* |
| `1` – `5` | Go to PTZ Preset 1–5 *(when PTZ panel is active)* |
| `T` | Toggle Dark / Light theme |
| `N` | Open Camera Settings (Admin) or Setup tab (Viewer) |

---

## Running the Test Suite

CamHUB ships with automated backend, frontend, and launcher test suites:

```powershell
# Backend Python tests (152 unit & integration tests)
python -B -m unittest discover -s tests -v

# Frontend syntax & behavior tests (Node.js)
node --check web/app.js
node --test tests/web_app.test.cjs

# Ngrok launcher & YAML validation tests (PowerShell)
powershell -NoProfile -ExecutionPolicy Bypass -File tests/test_ngrok_launcher.ps1
```

---

## Documentation & Project Layout

| Path | Purpose |
|---|---|
| [`server.py`](server.py) | Central HTTP server, static UI host (`web/`), reverse proxy, and REST API |
| [`core/`](core/) | Backend services (`auth_manager`, `health_monitor`, `auto_recovery`, `okam_adapter`, `ptz_service`, `motion_detector`, `ai_detector`, `recording_manager`, `storage_manager`, `notification_center`, `diagnostics_service`) |
| [`web/`](web/) | Single-page dashboard (`index.html`, `app.js`, `styles.css`) |
| [`config/services_config.example.json`](config/services_config.example.json) | Safe template configuration with `${ENV_VAR}` placeholders |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Module breakdown and directory structure |
| [`docs/AI_OBJECT_DETECTION.md`](docs/AI_OBJECT_DETECTION.md) | Edge AI model setup (`models/yolov5n.onnx`), DirectML & CPU inference |
| [`docs/STORAGE_MANAGEMENT.md`](docs/STORAGE_MANAGEMENT.md) | Retention policy, disk forecasting, and active playback locks |
| [`docs/DIAGNOSTICS_AND_REPORTING.md`](docs/DIAGNOSTICS_AND_REPORTING.md) | Health telemetry and ZIP bundle export specification |
| [`docs/NGROK_SETUP.md`](docs/NGROK_SETUP.md) | Step-by-step remote HTTPS access guide |
| [`docs/SECURITY_AUDIT_AND_THREAT_MODEL.md`](docs/SECURITY_AUDIT_AND_THREAT_MODEL.md) | Threat model, RBAC, and credential redaction design |
