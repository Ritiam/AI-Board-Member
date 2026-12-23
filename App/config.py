"""Settings in one place. Values can be overridden with environment variables (useful when deployed)."""
import os
from pathlib import Path

# Two levels of Drive access. Everyone starts read-only; the first time you press "parse" the app asks
# for the full scope (needed to upload the parsed files), once. Google remembers it afterwards.
SCOPE_READ = "https://www.googleapis.com/auth/drive.readonly"
SCOPE_WRITE = "https://www.googleapis.com/auth/drive"
SCOPES = [SCOPE_READ]
SCOPES_WRITE = [SCOPE_WRITE]

# OAuth client downloaded from Google Cloud Console (Clients -> your Web application client -> Download JSON).
# Keep it in the project root; it is listed in .gitignore.
CLIENT_SECRET_FILE = Path(os.environ.get(
    "CLIENT_SECRET_FILE", Path(__file__).resolve().parent.parent / "client_secret.json"))

# Where the app runs. For an online deployment set BASE_URL to your real https address.
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
BASE_URL = os.environ.get("BASE_URL", f"http://localhost:{PORT}").rstrip("/")
REDIRECT_URI = BASE_URL + "/auth/callback"          # must be listed in the Google client's redirect URIs

# Saved logins and the cookie-signing key live in the user's home folder, NOT in the project,
# so they can never be committed.
DATA_DIR = Path(os.environ.get("DATA_DIR", Path.home() / ".ai_board_member"))
TOKEN_DIR = DATA_DIR / "tokens"
SECRET_KEY_FILE = DATA_DIR / "secret.key"

# Folder path to look for in Drive (the first folder may be one that was "Shared with me").
TARGET_PATH = ["ENS491-492_523", "Archive", "Company Reports"]

# Where the parsed output lives (same top folder, next to Company Reports).
PARSED_PATH = ["ENS491-492_523", "Archive", "Parsed"]

# Naming rule: every report  <doc_id>.pdf  (e.g. NYSE_SI_2025.pdf)  in  Company Reports/<Company>/
# must have, in  Parsed/<Company>/<doc_id>/ , these three items. {id} is replaced by the report's file name without .pdf
PARSED_ITEMS = [
    ("JSON",   "{id}.json",   False),      # (label, expected name, is_folder)
    ("Markdown", "{id}.md",   False),
    ("Tables", "{id}_tables", True),
]

def _find_pipeline() -> Path:
    """The folder that holds pipeline.py. Set PIPELINE_DIR to choose it; otherwise look in the folder above the app
    and then in its sibling folders (e.g. Project/App next to Project/OntologyPipeline)."""
    if os.environ.get("PIPELINE_DIR"):
        return Path(os.environ["PIPELINE_DIR"]).resolve()
    here = Path(__file__).resolve().parent
    for base in (here.parent, *sorted(p for p in here.parent.iterdir() if p.is_dir() and not p.name.startswith("."))):
        if (base / "pipeline.py").exists():
            return base
    return here.parent


PIPELINE_DIR = _find_pipeline()
