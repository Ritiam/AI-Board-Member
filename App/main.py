"""AI Board Member - web app base. Run:  python ai_board_app/main.py   then open http://localhost:8000"""
import html
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                                  # lets the imports below work from any folder

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import drive_auth
from config import HOST, PORT, REDIRECT_URI, TARGET_PATH
from config import PARSED_PATH, PIPELINE_DIR
sys.path.insert(0, str(PIPELINE_DIR))                          # pipeline.py (found by config.py)
import chat as chat_mod
import jobs as jobs_mod
import pipeline
from drive_io import get_or_create_folder
from drive_service import build_service, find_path, user_email
from library import build_library

app = FastAPI(title="AI Board Member")
app.add_middleware(SessionMiddleware, secret_key=drive_auth.secret_key(), max_age=60 * 60 * 24 * 30,
                   same_site="lax", https_only=REDIRECT_URI.startswith("https://"))

STATIC = HERE / "static"
jobs_mod.sweep_stale()
JOBS = jobs_mod.JobManager()
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/sw.js")
def service_worker():
    # must be served from the site root so it covers the whole app
    return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


GREEN, RED, GREY = "ok", "err", "muted"          # status styles (see .status in static/style.css)

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · AI Board Member</title>
<link rel="manifest" href="/static/manifest.webmanifest">
<meta name="theme-color" content="#f7f3ec" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#16130f" media="(prefers-color-scheme: dark)">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600&family=Inter:wght@400;500;600;700&display=swap">
{head_js}
<link rel="icon" href="/static/icon-192.png"><link rel="apple-touch-icon" href="/static/icon-192.png">
<link rel="stylesheet" href="/static/style.css">
</head><body class="{body_class}">
{nav}
<main class="content">{body}</main>
<dialog id="dlg"><h3 id="dlg-title"></h3><div id="dlg-body"></div><div class="dlg-actions" id="dlg-actions"></div></dialog>
<script src="/static/app.js"></script>
<script src="/static/ui.js"></script>
{scripts}
<script>if("serviceWorker" in navigator){{navigator.serviceWorker.register("/sw.js").catch(()=>{{}})}}</script>
</body></html>"""


def _icon(paths: str, width: str = "2") -> str:
    return (f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="{width}" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{paths}</svg>')


ICON_CHAT = _icon('<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>')
ICON_DOCS = _icon('<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>')
ICON_OUT = _icon('<path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 17l-5-5 5-5M5 12h11"/>')
ICON_SEND = _icon('<path d="M5 12h14M13 6l6 6-6 6"/>', "2.2")
ICON_REFRESH = _icon('<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>')
ICON_SETTINGS = _icon('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 '
                      '1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1'
                      'a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1'
                      'a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 '
                      '1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1'
                      'a1.7 1.7 0 0 0-1.5 1z"/>')
ICON_COLLAPSE = _icon('<path d="M15 6l-6 6 6 6"/>')

# Applies the saved theme and navbar state before the page paints (no flash). Settings are kept in this browser only.
HEAD_JS = ('<script>try{var d=document.documentElement,t=localStorage.getItem("theme");'
           'if(t==="light"||t==="dark")d.dataset.theme=t;'
           'if(localStorage.getItem("nav")==="collapsed")d.dataset.nav="collapsed"}catch(e){}</script>')

NAV_ITEMS = [("chat", "/", "Chat", ICON_CHAT), ("documents", "/documents", "Documents", ICON_DOCS)]


def _navlink(key: str, href: str, label: str, icon: str, active: str) -> str:
    current = key == active
    return (f'<a class="navlink{" active" if current else ""}" href="{href}" title="{label}"'
            f'{" aria-current=\"page\"" if current else ""}>{icon}<span>{label}</span></a>')


def sidenav(active: str, email: str) -> str:
    """The left navbar (a bottom tab bar on phones). The arrow button collapses it to icons (static/ui.js)."""
    e = html.escape
    links = "".join(_navlink(k, h, l, i, active) for k, h, l, i in NAV_ITEMS)
    return (f'<aside class="sidenav"><div class="nav-top"><a class="brand" href="/" title="AI Board Member">'
            f'<img src="/static/icon-192.png" alt=""><span class="brand-name">AI Board Member</span></a>'
            f'<button class="nav-toggle" id="nav-toggle" type="button" aria-label="Collapse navigation" aria-expanded="true">'
            f'{ICON_COLLAPSE}</button></div>'
            f'<nav class="navlinks" aria-label="Main">{links}</nav>'
            f'<div class="nav-foot"><div class="me" title="{e(email)}"><div class="me-avatar">{e(email[:1].upper())}</div>'
            f'<div class="me-email">{e(email)}</div></div>'
            f'{_navlink("settings", "/settings", "Settings", ICON_SETTINGS, active)}</div></aside>')


def page(body: str, *, title: str = "Welcome", active: str = None, email: str = None, scripts: str = "") -> HTMLResponse:
    """A full page. With email: the signed-in layout with the left navbar, `active` marking the current item."""
    nav = sidenav(active, email) if email else ""
    return HTMLResponse(PAGE.format(title=html.escape(title), head_js=HEAD_JS, body_class="with-nav" if email else "plain", nav=nav,
                                    body=body, scripts=scripts))


SIGN_IN = ('<div class="hero"><img src="/static/icon-192.png" alt=""><h1>Welcome</h1>'
           '<p class="sub">Sign in with your Google account to chat about the annual reports and parse them from Drive.</p>'
           '<a class="btn primary big" href="/auth/login">Sign in with Google</a></div>')

# The chat screen. static/chat.js sends the conversation to /api/chat (chat.py).
SUGGESTIONS = ["Summarise Siemens' 2025 results", "Compare Apple and HSBC total assets",
               "What is flagged for review in Apple's report?"]
CHAT_PAGE = f"""<section class="chatpage">
  <div class="chat-log" id="chat-log" aria-live="polite">
    <div class="chat-empty" id="chat-empty">
      <div class="chat-mark">{ICON_CHAT}</div>
      <h1>Ask the board assistant</h1>
      <p class="sub">Questions about the companies' annual reports. Figures come with their page.</p>
      <div class="suggestions">{"".join(f'<button class="suggestion" type="button">{html.escape(q)}</button>' for q in SUGGESTIONS)}</div>
    </div>
  </div>
  <form class="chat-form" id="chat-form">
    <textarea id="chat-input" rows="1" placeholder="Ask about a report..." aria-label="Message"></textarea>
    <button class="send" id="chat-send" type="submit" aria-label="Send" disabled>{ICON_SEND}</button>
  </form>
  <p class="chat-foot">Answers come from the parsed reports. Check important figures on the cited page.</p>
</section>"""


def status(text: str, kind: str) -> str:
    return f'<div class="status {kind}">{html.escape(text)}</div>'


CHIP_TEXT = {"parsed": "Parsed", "partial": "Partly parsed", "missing": "Not parsed"}
ICON_PLUS = _icon('<path d="M12 5v14M5 12h14"/>')


def drive_folder_url(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


def _company_meta(card) -> str:
    """'AAPL · US-GAAP · United States' from the company's pipeline config, or why there is none."""
    if not card.docs:
        return card.note or "No PDF reports yet"
    cfg = pipeline.company_status(card.docs[0].doc_id).company
    if not cfg:
        return "No formatter set up yet"
    return " · ".join(str(cfg.get(k)) for k in ("ticker", "framework", "country") if cfg.get(k) not in (None, "", "TODO"))


def _company_card(c) -> str:
    e = html.escape
    total, parsed = len(c.docs), c.parsed_count
    partial = sum(d.state == "partial" for d in c.docs)
    tone = "empty" if not total else "done" if parsed == total else "warn" if partial else "todo"
    initials = "".join(w[0] for w in c.name.split()[:2]).upper() if len(c.name.split()) > 1 else c.name[:2].upper()
    out = [f'<article class="co {tone}"><div class="co-head"><span class="mono-tile">{e(initials)}</span>'
           f'<div><h3>{e(c.name)}</h3><div class="meta">{e(_company_meta(c))}</div></div></div>']
    if total:
        pct = round(100 * (parsed + 0.5 * partial) / total)
        right = "needs attention" if partial else f"{round(100 * parsed / total)}%"
        out.append(f'<div class="co-progress"><div class="co-progress-text"><span>{parsed} of {total} parsed</span>'
                   f'<span>{right}</span></div><div class="co-bar"><span style="width:{pct}%"></span></div></div>')
        out.append('<div class="years">')
        for d in c.docs:
            year = re.search(r"(?:19|20)\d\d", d.doc_id)
            out.append(f'<div class="doc year-tile" role="button" tabindex="0" title="{e(d.doc_id)}" '
                       f'aria-label="{e(d.doc_id)}: {CHIP_TEXT[d.state]}" data-company="{e(c.name)}" '
                       f'data-doc="{e(d.doc_id)}" data-pdf="{e(d.pdf_id)}" data-state="{d.state}" '
                       f'data-has-json="{int(d.state != "missing" and "JSON" not in d.missing)}">'
                       f'<span class="year">{e(year.group(0) if year else d.doc_id)}</span>'
                       f'<span class="chip {d.state}">{CHIP_TEXT[d.state]}</span>'
                       '<div class="job" hidden><div class="bar"><div class="fill"></div></div><div class="joblabel"></div></div>'
                       '</div>')
        out.append('</div>')
        for d in c.docs:
            if d.state == "partial":
                out.append(f'<div class="small"><span class="mono">{e(d.doc_id)}</span> is missing: {e(", ".join(d.missing))}</div>')
            if d.layout == "flat":
                out.append(f'<div class="small"><span class="mono">{e(d.doc_id)}</span>: old layout, move it into its own subfolder</div>')
    if c.note and total:                                         # with no reports, the note is already the subtitle
        out.append(f'<p class="note">{e(c.note)}.</p>')
    if not total and c.folder_id:
        out.append(f'<div><a class="btn" href="{drive_folder_url(c.folder_id)}" target="_blank" rel="noopener">Open folder</a></div>')
    out.append('</article>')
    return "".join(out)


def render_cards(cards, reports_folder_id: str = "") -> str:
    add = (f'<a class="add-card" href="{drive_folder_url(reports_folder_id)}" target="_blank" rel="noopener">{ICON_PLUS}'
           '<span>Add a company</span><span class="small">Create its folder in Drive and put the PDF in it</span></a>'
           if reports_folder_id else "")
    if not cards:
        return f'<div class="note">No company folders found inside Company Reports.</div><div class="grid">{add}</div>'
    return '<div class="grid">' + "".join(_company_card(c) for c in cards) + add + '</div>'


def library_summary(cards) -> str:
    docs = [d for c in cards for d in c.docs]
    n = len(cards)
    return (f'{n} {"company" if n == 1 else "companies"} · {len(docs)} {"report" if len(docs) == 1 else "reports"} · '
            f'{sum(d.state == "parsed" for d in docs)} parsed')


def _session_user(request: Request):
    """(email, credentials) of the signed-in user; forgets a session whose tokens are gone."""
    email = request.session.get("email")
    creds = drive_auth.load_credentials(email) if email else None
    if not creds:
        request.session.pop("email", None)
        return None, None
    return email, creds


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    email, _ = _session_user(request)
    if not email:
        return page(SIGN_IN)
    return page(CHAT_PAGE, title="Chat", active="chat", email=email,
                scripts='<script src="/static/chat.js"></script>')


@app.get("/documents", response_class=HTMLResponse)
def documents(request: Request):
    email, creds = _session_user(request)
    if not email:
        return page(SIGN_IN)
    head = ('<div class="page-head"><div><h1>Documents</h1><p class="sub">{sub}</p></div>'
            f'<div class="head-actions"><a class="btn" href="/documents">{ICON_REFRESH}Refresh</a>{{add}}</div></div>')
    sub, add, shown = html.escape(" / ".join(TARGET_PATH)), "", ""
    try:
        service = build_service(creds)
        result = find_path(service, TARGET_PATH)
        if not result.found:
            shown += status(result.message, RED)
        else:
            parsed = find_path(service, PARSED_PATH)
            if not parsed.found:
                shown += status("Parsed folder not found: " + " / ".join(PARSED_PATH), RED)
            cards = build_library(lambda: build_service(creds), result.folder_id, parsed.folder_id)
            sub = library_summary(cards)
            add = (f'<a class="btn primary" href="{drive_folder_url(result.folder_id)}" target="_blank" rel="noopener">'
                   'Add company</a>')
            shown += render_cards(cards, result.folder_id)
    except Exception as e:                                       # network down, access denied, ...
        shown += status(f"Could not check Drive: {e}", RED)
    shown = head.format(sub=sub, add=add) + shown
    return page(shown, title="Documents", active="documents", email=email)


def settings_body(email: str, can_write: bool) -> str:
    e = html.escape
    themes = "".join(f'<label><input type="radio" name="theme" value="{v}"{" checked" if v == "system" else ""}>'
                     f'<span>{label}</span></label>' for v, label in (("system", "System"), ("light", "Light"), ("dark", "Dark")))
    navs = "".join(f'<label><input type="radio" name="nav" value="{v}"><span>{label}</span></label>'
                   for v, label in (("expanded", "Expanded"), ("collapsed", "Collapsed")))
    drive = ('<div class="setting"><div><div class="setting-label">Drive access</div><div class="setting-help">'
             + ("Can read reports and save parsed files." if can_write else
                "Read only. Parsing needs permission to save files to Drive.")
             + '</div></div>' + ("" if can_write else '<a class="btn" href="/auth/login?write=1">Allow saving</a>') + '</div>')
    return (
        '<div class="page-head"><div><h1>Settings</h1><p class="sub">Appearance is saved in this browser only.</p></div></div>'
        '<section class="panel"><h2>Appearance</h2>'
        '<div class="setting"><div><div class="setting-label" id="theme-label">Theme</div>'
        '<div class="setting-help">System follows your computer\'s light or dark mode.</div></div>'
        f'<fieldset class="seg" aria-labelledby="theme-label">{themes}</fieldset></div>'
        '<div class="setting"><div><div class="setting-label" id="nav-label">Navigation bar</div>'
        '<div class="setting-help">Collapsed shows icons only. The arrow at the top of the bar does the same.</div></div>'
        f'<fieldset class="seg" aria-labelledby="nav-label">{navs}</fieldset></div></section>'
        '<section class="panel"><h2>Account</h2>'
        f'<div class="setting"><div><div class="setting-label">Signed in as</div><div class="setting-help">{e(email)}</div></div>'
        '<form method="post" action="/auth/logout"><button class="btn" type="submit">Sign out</button></form></div>'
        f'{drive}</section>'
        '<section class="panel"><h2>About</h2>'
        '<div class="setting"><div><div class="setting-label">Pipeline folder</div>'
        f'<div class="path">{e(str(PIPELINE_DIR))}</div></div></div></section>')


@app.get("/settings", response_class=HTMLResponse)
def settings(request: Request):
    email, creds = _session_user(request)
    if not email:
        return page(SIGN_IN)
    return page(settings_body(email, drive_auth.has_write(creds)), title="Settings", active="settings", email=email)


# ---------------------------------------------------------------- parse API
def _user(request: Request):
    """(email, credentials) of the signed-in user, or (None, None)."""
    email = request.session.get("email")
    creds = drive_auth.load_credentials(email) if email else None
    return (email, creds) if creds else (None, None)


def _err(code: int, message: str, **extra):
    return JSONResponse({"error": message, **extra}, status_code=code)


@app.get("/api/parse/check")
def parse_check(request: Request, doc_id: str):
    """Can this document be parsed? Used by the pop-up that opens when you click a report."""
    email, creds = _user(request)
    if not creds:
        return _err(401, "Not signed in")
    st = pipeline.company_status(doc_id)
    return {"state": st.state, "problems": st.problems, "notes": st.notes,
            "running": JOBS.is_running(doc_id), "has_write": drive_auth.has_write(creds)}


@app.post("/api/chat")
async def chat_api(request: Request):
    if not _user(request)[1]:
        return _err(401, "Not signed in")
    try:
        body = await request.json()
        return await chat_mod.answer(list(body["messages"]))
    except (ValueError, KeyError, TypeError):
        return _err(400, "Bad chat request")
    except chat_mod.ChatUnavailable as e:
        return _err(503, str(e))


@app.post("/api/parse/start")
async def parse_start(request: Request):
    email, creds = _user(request)
    if not creds:
        return _err(401, "Not signed in")
    body = await request.json()
    company, doc_id, pdf_id = (str(body.get(k, "")) for k in ("company", "doc_id", "pdf_id"))
    reuse = bool(body.get("reuse"))                # re-parse from the Docling JSON already in Parsed/
    if not (company and doc_id and pdf_id):
        return _err(400, "Missing company, document or file id")
    if not drive_auth.has_write(creds):
        return _err(403, "need_permission", login="/auth/login?write=1")
    if not pipeline.company_status(doc_id).ready:
        return _err(409, "Company-specific formatter is not ready for this document")
    # the document must really be one of this company's PDFs (the ids come from the browser)
    try:
        meta = build_service(creds).files().get(fileId=pdf_id, fields="name", supportsAllDrives=True).execute()
    except Exception:
        return _err(404, "That PDF was not found in Drive")
    if meta["name"] != doc_id + ".pdf":
        return _err(400, "File id and document name do not match")

    def parsed_company_folder(service) -> str:
        parsed = find_path(service, PARSED_PATH)
        if not parsed.found:
            raise RuntimeError("Parsed folder not found: " + " / ".join(PARSED_PATH))
        return get_or_create_folder(service, company, parsed.folder_id)

    try:
        job = JOBS.start(email, company, doc_id, pdf_id, lambda: build_service(creds), parsed_company_folder,
                         reuse=reuse)
    except RuntimeError:
        return _err(409, "busy")
    return job.public()


@app.get("/api/parse/status")
def parse_status(request: Request):
    email, _ = _user(request)
    return {"jobs": JOBS.for_owner(email) if email else []}


@app.post("/api/parse/stop")
async def parse_stop(request: Request):
    email, _ = _user(request)
    if not email:
        return _err(401, "Not signed in")
    doc_id = str((await request.json()).get("doc_id", ""))
    return {"stopped": JOBS.stop(email, doc_id)}


@app.get("/auth/login")
def login(request: Request, write: int = 0):
    try:
        flow = drive_auth.make_flow(write=bool(write))
    except drive_auth.MissingClientSecret as e:
        return page(status(f"Setup problem: {e}", RED))
    url, state = drive_auth.login_url(flow)
    request.session["oauth_state"] = state
    request.session["code_verifier"] = flow.code_verifier
    request.session["oauth_write"] = bool(write)
    return RedirectResponse(url)


@app.get("/auth/callback")
def callback(request: Request):
    state, verifier = request.session.pop("oauth_state", None), request.session.pop("code_verifier", None)
    write = bool(request.session.pop("oauth_write", False))
    if request.query_params.get("error"):
        return page(status("Sign-in was cancelled or refused: " + request.query_params["error"], RED)
                    + '<a class="btn" href="/">Back</a>')
    if not state or request.query_params.get("state") != state:
        return page(status("Sign-in session expired. Please try again.", RED) + '<a class="btn" href="/auth/login">Sign in</a>')
    try:
        flow = drive_auth.make_flow(state=state, code_verifier=verifier, write=write)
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
