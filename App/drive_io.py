"""Moving files to and from Drive for the parse job: download a PDF, upload a finished folder, delete."""
import mimetypes
from pathlib import Path
from typing import Callable, Optional

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

from drive_service import FOLDER, _folders_named
from library import list_children

INCOMING = ".__incoming__"          # a folder with this ending is an upload that is not finished yet


class Stopped(Exception):
    """Raised inside a job when the user pressed Stop."""


def download_file(service, file_id: str, dest: Path, should_stop: Callable[[], bool],
                  on_progress: Optional[Callable[[float], None]] = None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    with open(dest, "wb") as fh:
        dl = MediaIoBaseDownload(fh, request, chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            if should_stop():
                raise Stopped()
            status, done = dl.next_chunk()
            if status and on_progress:
                on_progress(status.progress())


def find_docling_json(service, company_folder_id: str, doc_id: str) -> Optional[str]:
    """Drive id of Parsed/<Company>/<doc_id>/<doc_id>.json (or the older flat Parsed/<Company>/<doc_id>.json), if any."""
    children = list_children(service, company_folder_id)
    sub = next((f for f in children if f["name"] == doc_id and f["mimeType"] == FOLDER), None)
    for f in (list_children(service, sub["id"]) if sub else []) + children:
        if f["name"] == f"{doc_id}.json" and f["mimeType"] != FOLDER:
            return f["id"]
    return None


def create_folder(service, name: str, parent_id: str) -> str:
    body = {"name": name, "mimeType": FOLDER, "parents": [parent_id]}
    return service.files().create(body=body, fields="id", supportsAllDrives=True).execute()["id"]


def get_or_create_folder(service, name: str, parent_id: str) -> str:
    found = _folders_named(service, name, parent_id)
    return found[0]["id"] if found else create_folder(service, name, parent_id)


def delete(service, file_id: str) -> None:
    """Delete for good; if Drive refuses (not the owner), move it to the trash instead."""
    try:
        service.files().delete(fileId=file_id, supportsAllDrives=True).execute()
    except HttpError as e:
        if e.resp.status == 404:
            return
        service.files().update(fileId=file_id, body={"trashed": True}, supportsAllDrives=True).execute()


def upload_dir(service, local: Path, parent_id: str, should_stop: Callable[[], bool],
               on_progress: Optional[Callable[[int, int], None]] = None) -> None:
    """Copy a local folder (files and sub-folders) into the Drive folder parent_id."""
    files = [p for p in local.rglob("*") if p.is_file()]
    done = 0
    folder_ids = {Path("."): parent_id}

    def folder_for(rel: Path) -> str:
        if rel not in folder_ids:
            folder_ids[rel] = create_folder(service, rel.name, folder_for(rel.parent))
        return folder_ids[rel]

    for f in sorted(files):
        if should_stop():
            raise Stopped()
        rel = f.relative_to(local)
        mime = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        media = MediaFileUpload(str(f), mimetype=mime, resumable=f.stat().st_size > 5 * 1024 * 1024)
        service.files().create(body={"name": f.name, "parents": [folder_for(rel.parent)]}, media_body=media,
                               fields="id", supportsAllDrives=True).execute()
        done += 1
        if on_progress:
            on_progress(done, len(files))


def clear_incoming(service, company_folder_id: str, doc_id: str) -> None:
    for f in list_children(service, company_folder_id):
        if f["name"] == doc_id + INCOMING:
            delete(service, f["id"])


def publish(service, company_folder_id: str, doc_id: str, local: Path, should_stop, on_progress=None,
            on_incoming: Optional[Callable[[str], None]] = None) -> None:
    """Upload local/ as Parsed/<Company>/<doc_id>/ without ever showing a half-uploaded folder under the real name:
    upload into <doc_id>.__incoming__, then delete the old <doc_id> folder and rename the new one."""
    clear_incoming(service, company_folder_id, doc_id)
    incoming = create_folder(service, doc_id + INCOMING, company_folder_id)
    if on_incoming:
        on_incoming(incoming)
    upload_dir(service, local, incoming, should_stop, on_progress)
    if should_stop():
        raise Stopped()
    for f in list_children(service, company_folder_id):
        if f["name"] == doc_id and f["mimeType"] == FOLDER:
            delete(service, f["id"])
    service.files().update(fileId=incoming, body={"name": doc_id}, supportsAllDrives=True).execute()
