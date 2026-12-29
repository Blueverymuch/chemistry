import os
import re
import sys
import time
import threading
import tkinter as tk
from tkinter import scrolledtext
from pythonosc import dispatcher, osc_server, udp_client
from google import genai

DEFAULT_DURATION = 5.0
MIN_DURATION = 1.0
MAX_DURATION = 10.0
MIN_GAP = 2.5  # Minimum gap between turns to cap max exchange rate
MODEL_NAME = "gemini-3.5-flash-lite"

role = sys.argv[1].lower() if len(sys.argv) > 1 else "vt1"
if role == "vt1":
    MY_PORT, PEER_PORT = 9001, 9002
    ACCENT = "#4FC3F7"
    TITLE = "CHEMISTRY AUTO // VT1 (9001 -> 9002)"
    PERSONA = "You are VT1 in a word/short-phrase association game. Reply with a witty 1-3 word callback. No explanations."
else:
    MY_PORT, PEER_PORT = 9002, 9001
    ACCENT = "#FFB74D"
    TITLE = "CHEMISTRY AUTO // VT2 (9002 -> 9001)"
    PERSONA = "You are VT2 in a word/short-phrase association game. Reply with a witty 1-3 word callback. No explanations."

api_key = os.environ.get("GEMINI_API_KEY", "").strip().strip('"').strip("'")
client = genai.Client(api_key=api_key) if api_key else None
chat_session = client.chats.create(model=MODEL_NAME) if client else None

peer = udp_client.SimpleUDPClient("127.0.0.1", PEER_PORT)

# Match optional duration suffix like "/5", "/10s", or "/10sec"
SUFFIX_RE = re.compile(r"^(.*?)(?:\s+/(\d{1,2})(?:sec|s)?)\s*$", re.IGNORECASE)

def parse_message_and_duration(raw_text):
    m = SUFFIX_RE.match(raw_text.strip())
    if not m:
        return raw_text.strip(), DEFAULT_DURATION
    msg = m.group(1).strip() or "hi"
    sec = float(m.group(2))
    sec = max(MIN_DURATION, min(MAX_DURATION, sec))
    return msg, sec

in_conversation = False
deadline = 0.0
last_send_time = 0.0
session_id = 0
lock = threading.Lock()

root = tk.Tk()
root.title(TITLE)
root.geometry("490x620")
root.configure(bg="#121316")

# Top header with CLEAR button on the right
header = tk.Frame(root, bg="#1C1E24", padx=14, pady=12)
header.pack(fill="x")

tk.Label(
    header, text=role.upper(), font=("Consolas", 16, "bold"),
    bg="#1C1E24", fg=ACCENT
).pack(side="left")

tk.Label(
    header, text=f"  :{MY_PORT} ⇄ :{PEER_PORT}  |  GAP>={MIN_GAP:.1f}s",
    font=("Consolas", 9), bg="#1C1E24", fg="#8A8F98"
).pack(side="left", pady=4)

# Conversation log pane
log_frame = tk.Frame(root, bg="#121316", padx=12, pady=10)
log_frame.pack(fill="both", expand=True)

log_box = scrolledtext.ScrolledText(
    log_frame, wrap=tk.WORD, bg="#1C1E24", fg="#E8EAED",
    font=("Consolas", 10), bd=0, padx=10, pady=10,
    insertbackground="#E8EAED"
)
log_box.pack(fill="both", expand=True)
log_box.configure(state="disabled")

log_box.tag_config("me", foreground=ACCENT)
log_box.tag_config("peer", foreground="#FFFFFF")
log_box.tag_config("sys", foreground="#8A8F98")
log_box.tag_config("err", foreground="#EF5350")

def append_log(tag, prefix, message):
    def _update():
        log_box.configure(state="normal")
        log_box.insert(tk.END, f"{prefix} ", tag)
        log_box.insert(tk.END, f"{message}\n", "peer" if tag == "peer" else tag)
        log_box.see(tk.END)
        log_box.configure(state="disabled")
    root.after(0, _update)

def clear_log():
    log_box.configure(state="normal")
    log_box.delete("1.0", tk.END)
    log_box.configure(state="disabled")

clear_btn = tk.Button(
    header, text="CLEAR", command=clear_log,
    bg="#2B303A", fg="#E8EAED", font=("Consolas", 9, "bold"),
    bd=0, padx=12, pady=5, cursor="hand2"
)
clear_btn.pack(side="right")

def set_ui_state(active, duration_sec=DEFAULT_DURATION):
    def _update():
        if active:
            banner_label.config(text=f"We are in conversation ({duration_sec:.1f}s)", fg="#4FC3F7")
            action_btn.config(bg="#EF5350", fg="#FFFFFF")
            entry.config(state="disabled")
        else:
            banner_label.config(text="Idle (e.g. hi /10sec)", fg="#8A8F98")
            action_btn.config(bg=ACCENT, fg="#111111")
            entry.config(state="normal")
            entry.focus()
    root.after(0, _update)

def start_session(duration_sec, sid, send_sync=True):
    global in_conversation, deadline, session_id
    now = time.time()
    with lock:
        in_conversation = True
        deadline = now + duration_sec
        session_id = sid
    if send_sync:
        peer.send_message("/sync/start", [float(duration_sec), int(sid)])
    set_ui_state(True, duration_sec)
    append_log("sys", "[SYS]", f"Session #{sid} START ({duration_sec:.1f}s synced)")

def stop_session(send_sync=True, reason="stopped"):
    global in_conversation, deadline
    with lock:
        if not in_conversation:
            return
        in_conversation = False
        deadline = 0.0
    if send_sync:
        peer.send_message("/sync/stop", 1)
    set_ui_state(False, DEFAULT_DURATION)
    append_log("sys", "[SYS]", f"Session {reason}")

def is_session_active(sid=None):
    with lock:
        if not in_conversation:
            return False
        if sid is not None and sid != session_id:
            return False
        if time.time() >= deadline:
            return False
        return True

def remaining_time():
    with lock:
        if not in_conversation:
            return 0.0
        return max(0.0, deadline - time.time())


def generate_reply(incoming_text):
    # Swap this backend function in Stage 3 for on-device Gemma / LiteRT
    if chat_session is None:
        return "[NO GEMINI_API_KEY]"
    res = chat_session.send_message(f"{PERSONA}\nPeer said: \"{incoming_text}\"")
    return (res.text or "").strip().replace("\n", " ")

def send_with_min_gap(text, sid, tag_prefix):
    global last_send_time
    with lock:
        now = time.time()
        elapsed = now - last_send_time
        wait = max(0.0, MIN_GAP - elapsed)
        scheduled = now + wait
        last_send_time = scheduled
    if wait > 0:
        time.sleep(wait)
    if not is_session_active(sid):
        return
    peer.send_message("/chat", [text, int(sid)])
    append_log("me", tag_prefix, text)

def auto_reply_worker(incoming_text, sid):
    if not is_session_active(sid) or remaining_time() < 1.5:
        return
    
    try:
        reply = generate_reply(incoming_text)
    except Exception as e:
        err_str = str(e)
        if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
            append_log("err", "[ERR]", "429 Rate Limit (15 RPM Free Tier). Wait ~30s and retry.")
            stop_session(send_sync=True, reason="stopped due to 429 rate limit")
        else:
            append_log("err", "[ERR]", f"GenAI failed: {err_str}")
        return
    if not is_session_active(sid):
        return
    send_with_min_gap(reply, sid, f"[{role.upper()} AI ->]")

def on_send_or_stop(event=None):
    global session_id
    with lock:
        active = in_conversation
    if active:
        stop_session(send_sync=True, reason="STOP by user")
        return

    raw = entry.get().strip()
    if not raw:
        return
    msg, duration_sec = parse_message_and_duration(raw)
    entry.delete(0, tk.END)

    with lock:
        session_id += 1
        sid = session_id

    start_session(duration_sec, sid, send_sync=True)
    threading.Thread(
        target=send_with_min_gap,
        args=(msg, sid, f"[{role.upper()} ->]"),
        daemon=True
    ).start()

# Bottom input & session controls
bottom_frame = tk.Frame(root, bg="#121316", padx=12, pady=10)
bottom_frame.pack(fill="x")

banner_label = tk.Label(
    bottom_frame, text="Idle (e.g. hi /10sec)",
    font=("Consolas", 10, "bold"), bg="#121316", fg="#8A8F98"
)
banner_label.pack(fill="x", pady=(0, 6))

row = tk.Frame(bottom_frame, bg="#121316")
row.pack(fill="x")

entry = tk.Entry(
    row, bg="#1C1E24", fg="#E8EAED", insertbackground="#E8EAED",
    font=("Consolas", 11), bd=0, relief="flat"
)
entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))
entry.focus()
entry.bind("<Return>", on_send_or_stop)

action_btn = tk.Button(
    row, text="SEND/STOP", command=on_send_or_stop,
    bg=ACCENT, fg="#111111", font=("Consolas", 10, "bold"),
    bd=0, padx=14, pady=6, cursor="hand2"
)
action_btn.pack(side="right")

# OSC message handlers
def on_osc_chat(address, text, sid):
    peer_name = "VT2" if role == "vt1" else "VT1"
    append_log("peer", f"[<- {peer_name}]", text)
    if is_session_active(int(sid)):
        threading.Thread(
            target=auto_reply_worker,
            args=(text, int(sid)),
            daemon=True
        ).start()

def on_osc_sync_start(address, duration_sec, sid):
    start_session(float(duration_sec), int(sid), send_sync=False)

def on_osc_sync_stop(address, _flag):
    stop_session(send_sync=False, reason="STOP by peer")

disp = dispatcher.Dispatcher()
disp.map("/chat", on_osc_chat)
disp.map("/sync/start", on_osc_sync_start)
disp.map("/sync/stop", on_osc_sync_stop)

# Run OSC UDP listener on a background daemon thread
server = osc_server.ThreadingOSCUDPServer(("127.0.0.1", MY_PORT), disp)
threading.Thread(target=server.serve_forever, daemon=True).start()

append_log("sys", "[SYS]", f"Ready :{MY_PORT} | default={DEFAULT_DURATION:.0f}s | API={'OK' if api_key else 'MISSING'}")

def tick_timer():
    with lock:
        active = in_conversation
        rem = max(0.0, deadline - time.time()) if active else DEFAULT_DURATION
        expired = active and rem <= 0.0
    if expired:
        stop_session(send_sync=False, reason="timer expired")
    elif active:
        banner_label.config(text=f"We are in conversation ({rem:4.1f}s)")
    root.after(100, tick_timer)

root.after(100, tick_timer)

def on_close():
    stop_session(send_sync=True, reason="window closed")
    server.shutdown()
    root.destroy()

root.protocol("WM_DELETE_WINDOW", on_close)
root.mainloop()
