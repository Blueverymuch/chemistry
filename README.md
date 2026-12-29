# Chemistry

A lightweight, peer-to-peer interactive conversation prototype built on local OSC (UDP) messaging, synchronized session controls, and AI-driven turn-taking.

This repository currently holds the **Windows desktop baseline (`chemistry_auto.py`)** used to verify the protocol, timing guards, and UI state machine before expanding to **Android** with QR-based pairing and on-device AI.

## Current Baseline Features (Windows)
- **Bidirectional Local OSC (UDP):** `VT1` (`:9001` ⇄ `:9002`) and `VT2` (`:9002` ⇄ `:9001`) loopback communication.
- **Synchronized Sessions:** Shared `/sync/start`, `/sync/stop`, and `/chat` messages with live countdown banner and input locking during active sessions.
- **Duration Parsing:** Supports inline duration suffixes (e.g., `hi /10sec`, clamped to `1–10s`; default `5s`).
- **Rate & Turn Guards:**
  - `MIN_GAP = 2.5` seconds between turns to pace exchanges and reduce API bursts.
  - `remaining_time() < 1.5` guard skips late AI calls near session expiration.
  - Automatic session stop on `429 RESOURCE_EXHAUSTED` (Free Tier 15 RPM limit).
- **Minimal Tkinter UI:** Conversation log, `CLEAR` button, and `SEND/STOP` toggle.

## Quick Start (Windows)

### 1. Environment Setup
Run powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install python-osc google-genai

### 2. How to Run
Open two separate Powershell for testing terminals:
Run powershell

VT1
$env:GEMINI_API_KEY = (Read-Host "Paste Gemini API Key").Trim()
.\.venv\Scripts\python.exe .\chemistry_auto.py vt1

VT2
$env:GEMINI_API_KEY = (Read-Host "Paste Gemini API Key").Trim()
.\.venv\Scripts\python.exe .\chemistry_auto.py vt2

Type a message such as hi /10sec in VT1 and press SEND/STOP.
Note: Never commit API keys, .env, or .venv/ files. Both peers share the same project quota when using the same key (Gemini Free Tier gemini-3.5-flash-lite is limited to 15 RPM).

## OSC Message Schema
/sync/start [duration_sec, session_id] — Starts a synchronized conversation window.
/sync/stop [flag] — Immediately stops the active session on both peers.
/chat [text, session_id] — Exchanges a turn within the active session.

Roadmap
[ ] Android Client (android/): Port the OSC protocol and session state machine to Kotlin.
[ ] QR Handshake: My QR / Read QR flow (v, role, ip, port, token, exp) with /sync/hello and /sync/ack.
[ ] On-Device AI Backend: Swap generate_reply() for local inference to remove cloud latency and RPM limits.