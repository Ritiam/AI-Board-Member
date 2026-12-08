"""Google sign-in for a web app.

Flow: /auth/login sends the browser to Google -> Google sends it back to /auth/callback with a code ->
we exchange the code for tokens and save them on the SERVER, one file per user (named by a hash of the email).
The browser only holds a signed cookie that says who it is. On later visits the saved refresh token is used
silently, so nobody is asked for permission again.
"""
import hashlib
import os
import secrets

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from config import (CLIENT_SECRET_FILE, DATA_DIR, REDIRECT_URI, SCOPE_WRITE, SCOPES, SCOPES_WRITE,
                    SECRET_KEY_FILE, TOKEN_DIR)

if REDIRECT_URI.startswith("http://localhost") or REDIRECT_URI.startswith("http://127.0.0.1"):
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")   # plain http is only acceptable on localhost
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")        # Google may return the scope in a different order


class MissingClientSecret(Exception):
    pass


def secret_key() -> str:
    """Key that signs the session cookie. Created once and kept next to the saved logins."""
    if "SECRET_KEY" in os.environ:
        return os.environ["SECRET_KEY"]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not SECRET_KEY_FILE.exists():
        SECRET_KEY_FILE.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        _private(SECRET_KEY_FILE)
    return SECRET_KEY_FILE.read_text(encoding="utf-8").strip()


def _private(path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:                                 # not supported on some Windows setups; the home folder is private anyway
        pass


def make_flow(state=None, code_verifier=None, write=False) -> Flow:
    if not CLIENT_SECRET_FILE.exists():
        raise MissingClientSecret(f"client_secret.json not found at {CLIENT_SECRET_FILE}")
    flow = Flow.from_client_secrets_file(str(CLIENT_SECRET_FILE), scopes=SCOPES_WRITE if write else SCOPES, state=state,
                                         redirect_uri=REDIRECT_URI)
    if code_verifier:
        flow.code_verifier = code_verifier
    return flow


def login_url(flow: Flow) -> tuple[str, str]:
    """Returns (address to send the browser to, state value to check when it comes back)."""
    # access_type=offline asks Google for a refresh token; prompt=consent makes sure it is issued
    return flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")


def _token_path(email: str):
    return TOKEN_DIR / (hashlib.sha256(email.lower().encode()).hexdigest()[:32] + ".json")


def save_credentials(email: str, creds: Credentials) -> None:
    TOKEN_DIR.mkdir(parents=True, exist_ok=True)
    path = _token_path(email)
    path.write_text(creds.to_json(), encoding="utf-8")
    _private(path)


def load_credentials(email: str):
    """Saved login for this user, refreshed silently if it has expired. None means: ask them to sign in again."""
    path = _token_path(email)
    if not path.exists():
        return None
    try:
        creds = Credentials.from_authorized_user_file(str(path))
    except ValueError:
        return None
    if creds.valid:
        return creds
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            save_credentials(email, creds)
            return creds
        except RefreshError:                         # access revoked or token expired
            return None
    return None


def has_write(creds) -> bool:
    """True if this login was granted the full Drive scope (needed to upload parsed files)."""
    return SCOPE_WRITE in (creds.scopes or [])


def forget(email: str) -> None:
    _token_path(email).unlink(missing_ok=True)
