"""AI Board Member - web app base. Run:  python ai_board_app/main.py   then open http://localhost:8000"""
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # lets the imports below work from any folder

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import drive_auth
from config import HOST, PORT, REDIRECT_URI, TARGET_PATH
from drive_service import build_service, find_path, user_email
from library import build_library
from config import PARSED_PATH

app = FastAPI(title="AI Board Member")
app.add_middleware(SessionMiddleware, secret_key=drive_auth.secret_key(), max_age=60 * 60 * 24 * 30,
                   same_site="lax", https_only=REDIRECT_URI.startswith("https://"))

STATIC = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/sw.js")
def service_worker():
    # must be served from the site root so it covers the whole app
    return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


GREEN, RED, GREY = "#178a3a", "#c62828", "#7a7080"

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Board Member</title>
<link rel="manifest" href="/static/manifest.webmanifest"><meta name="theme-color" content="#f6a4bd">
<link rel="icon" href="/static/icon-192.png"><link rel="apple-touch-icon" href="/static/icon-192.png">
<style>
 :root{{--pink:#f08aa8;--pink-deep:#d6336c;--green:#b5e6c5;--ink:#2b2430;--muted:#6f6575}}
 html{{min-height:100%;background:linear-gradient(135deg,#f6a4bd 0%,#ffffff 50%,#b9e9c9 100%) fixed no-repeat}}
 body{{font-family:system-ui,Segoe UI,sans-serif;margin:0;min-height:100vh;color:var(--ink);background:transparent}}
 .card{{max-width:900px;margin:56px auto;padding:28px 30px;background:rgba(255,255,255,.72);
        backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);border:1px solid rgba(255,255,255,.9);
        border-radius:16px;box-shadow:0 8px 30px rgba(214,51,108,.12)}}
 @media (max-width:700px){{.card{{margin:20px 14px}}}}
 h1{{font-size:22px;margin:0 0 6px}} .sub{{color:var(--muted);margin:0 0 22px}} .who{{color:var(--muted);font-size:14px;margin-top:22px}}
 .status{{font-size:17px;font-weight:600;margin:18px 0}}
 .btn{{display:inline-block;padding:8px 16px;border:1px solid var(--pink);border-radius:999px;background:#fff;color:var(--pink-deep);
       text-decoration:none;font-size:14px;font-weight:600;cursor:pointer;transition:background .15s,color .15s}}
 .btn:hover{{background:var(--pink-deep);color:#fff;border-color:var(--pink-deep)}}
 form{{display:inline}} .row{{display:flex;gap:10px;align-items:center;margin-top:22px}}
 h2{{font-size:16px;margin:26px 0 12px}}
 .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px}}
 .co{{background:rgba(255,255,255,.85);border:1px solid #f3d4de;border-radius:14px;padding:16px 18px}}
 .co h3{{margin:0 0 2px;font-size:17px}} .co .count{{color:var(--muted);font-size:13px;margin-bottom:10px}}
 .doc{{padding:8px 0;border-top:1px solid #f1e3e8}} .doc .id{{font-family:ui-monospace,Consolas,monospace;font-size:13px;word-break:break-all}}
 .chip{{display:inline-block;margin-top:5px;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:700}}
 .chip.parsed{{background:#dff5e6;color:#178a3a}} .chip.partial{{background:#fff0d6;color:#946000}} .chip.missing{{background:#fde3e3;color:#c62828}}
 .small{{color:var(--muted);font-size:12px;margin-top:3px}} .note{{color:var(--muted);font-size:13px}}
</style></head><body>
<div class="card">
<h1>Google Drive folder check</h1>
<p class="sub">Looking for: {path}</p>
{body}
</div>
<script>if("serviceWorker" in navigator){{navigator.serviceWorker.register("/sw.js").catch(()=>{{}})}}</script>
</body></html>"""


def page(body: str) -> HTMLResponse:
    return HTMLResponse(PAGE.format(path=html.escape(" / ".join(TARGET_PATH)), body=body))


def status(text: str, colour: str) -> str:
    return f'<div class="status" style="color:{colour}">{html.escape(text)}</div>'


CHIP_TEXT = {"parsed": "Parsed", "partial": "Partly parsed", "missing": "Not parsed"}


def render_cards(cards) -> str:
    if not cards:
        return '<h2>Companies</h2><div class="note">No company folders found inside Company Reports.</div>'
    out = ['<h2>Companies</h2><div class="grid">']
    for c in cards:
        e = html.escape
        out.append(f'<div class="co"><h3>{e(c.name)}</h3>')
        out.append(f'<div class="count">{c.parsed_count} of {len(c.docs)} {"report" if len(c.docs) == 1 else "reports"} parsed</div>' if c.docs else "")
        if c.note:
            out.append(f'<div class="note">{e(c.note)}</div>')
        for d in c.docs:
            out.append(f'<div class="doc"><div class="id">{e(d.doc_id)}</div>'
                       f'<span class="chip {d.state}">{CHIP_TEXT[d.state]}</span>')
            if d.state == "partial":
                out.append(f'<div class="small">Missing: {e(", ".join(d.missing))}</div>')
            if d.layout == "flat":
                out.append('<div class="small">Old layout: move into its own subfolder</div>')
            out.append("</div>")
        out.append("</div>")
    out.append("</div>")
    return "".join(out)


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    email = request.session.get("email")
    creds = drive_auth.load_credentials(email) if email else None
    if not creds:
        request.session.pop("email", None)
        return page(status("Not signed in.", GREY) + '<a class="btn" href="/auth/login">Sign in with Google</a>')
    shown = ""
    try:
        service = build_service(creds)
        result = find_path(service, TARGET_PATH)
        shown = status(result.message, GREEN if result.found else RED)
        if result.found:
            parsed = find_path(service, PARSED_PATH)
            if not parsed.found:
                shown += status("Parsed folder not found: " + " / ".join(PARSED_PATH), RED)
            cards = build_library(lambda: build_service(creds), result.folder_id, parsed.folder_id)
            shown += render_cards(cards)
    except Exception as e:                                       # network down, access denied, ...
        shown += status(f"Could not check Drive: {e}", RED)
    buttons = ('<div class="row"><a class="btn" href="/">Check again</a>'
               '<form method="post" action="/auth/logout"><button class="btn" type="submit">Sign out</button></form></div>')
    return page(shown + buttons + f'<div class="who">Signed in as {html.escape(email)}</div>')


@app.get("/auth/login")
def login(request: Request):
    try:
        flow = drive_auth.make_flow()
    except drive_auth.MissingClientSecret as e:
        return page(status(f"Setup problem: {e}", RED))
    url, state = drive_auth.login_url(flow)
    request.session["oauth_state"] = state
    request.session["code_verifier"] = flow.code_verifier
    return RedirectResponse(url)


@app.get("/auth/callback")
def callback(request: Request):
    state, verifier = request.session.pop("oauth_state", None), request.session.pop("code_verifier", None)
    if request.query_params.get("error"):
        return page(status("Sign-in was cancelled or refused: " + request.query_params["error"], RED)
                    + '<a class="btn" href="/">Back</a>')
    if not state or request.query_params.get("state") != state:
        return page(status("Sign-in session expired. Please try again.", RED) + '<a class="btn" href="/auth/login">Sign in</a>')
    try:
        flow = drive_auth.make_flow(state=state, code_verifier=verifier)
        flow.fetch_token(authorization_response=str(request.url))
        creds = flow.credentials
        email = user_email(build_service(creds))
    except Exception as e:
        return page(status(f"Sign-in failed: {e}", RED) + '<a class="btn" href="/auth/login">Try again</a>')
    drive_auth.save_credentials(email, creds)
    request.session["email"] = email
    return RedirectResponse("/")


@app.post("/auth/logout")
def logout(request: Request):
    email = request.session.pop("email", None)
    if email:
        drive_auth.forget(email)
    return RedirectResponse("/", status_code=303)


if __name__ == "__main__":
    print(f"Open {REDIRECT_URI.rsplit('/auth', 1)[0]} in your browser")
    uvicorn.run(app, host=HOST, port=PORT)
