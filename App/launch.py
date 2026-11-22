"""Start the app and open it in its own window (no address bar, like a desktop app).

    python ai_board_app/launch.py

It starts the same web server as main.py, then opens Microsoft Edge or Google Chrome in "app mode".
The very same address still works in a normal browser tab. Press Ctrl+C in this console to stop.
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn

from config import HOST, PORT
from main import app

URL = f"http://localhost:{PORT}"


def find_browser():
    """Edge ships with Windows, so it is tried first; Chrome is the fallback."""
    candidates = []
    for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidates += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                           Path(base) / "Google/Chrome/Application/chrome.exe"]
    candidates += [Path(p) for p in (shutil.which("msedge"), shutil.which("microsoft-edge"), shutil.which("google-chrome"),
                                     shutil.which("chrome"), shutil.which("chromium")) if p]
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return next((c for c in candidates + [mac] if c.exists()), None)


def wait_for_server(timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", PORT)) == 0:
                return True
        time.sleep(0.2)
    return False


if __name__ == "__main__":
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    if not wait_for_server():
        sys.exit("The server did not start. Is port %d already in use?" % PORT)
    browser = find_browser()
    if browser:
        subprocess.Popen([str(browser), f"--app={URL}", "--window-size=1100,750"])
    else:
        print("Edge/Chrome not found - opening your default browser instead.")
        webbrowser.open(URL)
    print(f"AI Board Member is running at {URL}  (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.should_exit = True
