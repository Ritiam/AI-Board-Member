"""Talking to Drive: find a folder by its path (e.g. ENS491-492_523 / Archive / Company Reports)."""
from dataclasses import dataclass
from typing import Optional

from googleapiclient.discovery import build

FOLDER = "application/vnd.google-apps.folder"


@dataclass
class PathResult:
    found: bool
    folder_id: Optional[str]
    message: str


def build_service(creds):
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def user_email(service) -> str:
    """Who is signed in (works with the read-only Drive scope)."""
    return service.about().get(fields="user(emailAddress)").execute()["user"]["emailAddress"]


def _folders_named(service, name: str, parent_id: Optional[str]) -> list[dict]:
    safe = name.replace("\\", "\\\\").replace("'", "\\'")
    q = f"name = '{safe}' and mimeType = '{FOLDER}' and trashed = false"
    if parent_id:
        q += f" and '{parent_id}' in parents"
    out, token = [], None
    while True:
        resp = service.files().list(
            q=q, fields="nextPageToken, files(id, name)", pageSize=100, pageToken=token,
            supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute()
        out += resp.get("files", [])
        token = resp.get("nextPageToken")
        if not token:
            return out


def find_path(service, parts: list[str]) -> PathResult:
    """Walk the folder path. The first folder can be anywhere the user can see (My Drive or Shared with me)."""
    deepest = {"depth": 0, "missing": parts[0], "after": None}

    def walk(parent_id, depth, trail):
        if depth == len(parts):
            return parent_id
        for f in _folders_named(service, parts[depth], parent_id):
            hit = walk(f["id"], depth + 1, trail)
            if hit:
                return hit
        if depth >= deepest["depth"]:
            deepest.update(depth=depth, missing=parts[depth], after=parts[depth - 1] if depth else None)
        return None

    folder_id = walk(None, 0, [])
    if folder_id:
        return PathResult(True, folder_id, "Folder found: " + " / ".join(parts))
    where = f"inside '{deepest['after']}'" if deepest["after"] else "in your Drive (including Shared with me)"
    return PathResult(False, None, f"Folder not found: '{deepest['missing']}' is missing {where}")
