"""The report library: one card per company folder, and for each report whether its parsed files exist.

Drive layout this code expects (names are the contract):

  Company Reports/<Company>/<doc_id>.pdf
  Parsed/<Company>/<doc_id>/<doc_id>.json
                           /<doc_id>.md
                           /<doc_id>_tables/          (folder)

The older flat layout (the three items directly inside Parsed/<Company>/) is still recognised, so nothing
breaks while files are being moved into their own subfolders.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Optional

from config import PARSED_ITEMS
from drive_service import FOLDER


@dataclass
class DocStatus:
    doc_id: str
    state: str                                   # "parsed" | "partial" | "missing"
    missing: list = field(default_factory=list)  # labels of the items that were not found
    layout: Optional[str] = None                 # "subfolder" | "flat" | None
    pdf_id: str = ""                             # Drive id of the PDF (what the parse button downloads)


@dataclass
class CompanyCard:
    name: str
    docs: list = field(default_factory=list)
    note: str = ""                               # e.g. "No PDF reports in this folder yet"
    folder_id: str = ""                          # Drive id of Company Reports/<Company>/

    @property
    def parsed_count(self) -> int:
        return sum(d.state == "parsed" for d in self.docs)


def list_children(service, parent_id: str) -> list[dict]:
    out, token = [], None
    while True:
        resp = service.files().list(
            q=f"'{parent_id}' in parents and trashed = false",
            fields="nextPageToken, files(id, name, mimeType)", pageSize=200, pageToken=token,
            supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute()
        out += resp.get("files", [])
        token = resp.get("nextPageToken")
        if not token:
            return out


def _is_folder(f) -> bool:
    return f["mimeType"] == FOLDER


def _is_pdf(f) -> bool:
    return not _is_folder(f) and f["name"].lower().endswith(".pdf")


def _by_name(items: list[dict]) -> dict:
    return {f["name"].lower(): f for f in items}


def check_items(doc_id: str, children: list[dict]):
    """Which of the expected items are present in this list of files? Returns (found_labels, missing_labels)."""
    names = _by_name(children)
    found, missing = [], []
    for label, pattern, is_folder in PARSED_ITEMS:
        hit = names.get(pattern.format(id=doc_id).lower())
        (found if hit and _is_folder(hit) == is_folder else missing).append(label)
    return found, missing


def check_document(service, doc_id: str, parsed_company_children: Optional[list[dict]]) -> DocStatus:
    if parsed_company_children is None:
        return DocStatus(doc_id, "missing", [label for label, _, _ in PARSED_ITEMS])
    sub = _by_name([f for f in parsed_company_children if _is_folder(f)]).get(doc_id.lower())
    if sub:                                                         # new layout: Parsed/<Company>/<doc_id>/...
        found, missing = check_items(doc_id, list_children(service, sub["id"]))
        layout = "subfolder"
    else:                                                           # old layout: files directly in Parsed/<Company>/
        found, missing = check_items(doc_id, parsed_company_children)
        layout = "flat"
    if not found:
        return DocStatus(doc_id, "missing", missing)
    return DocStatus(doc_id, "parsed" if not missing else "partial", missing, layout)


def build_card(service, company: dict, parsed_by_company: dict) -> CompanyCard:
    card = CompanyCard(company["name"], folder_id=company["id"])
    pdfs = sorted((f for f in list_children(service, company["id"]) if _is_pdf(f)), key=lambda f: f["name"])
    if not pdfs:
        card.note = "No PDF reports in this folder yet"
        return card
    parsed_folder = parsed_by_company.get(company["name"].lower())
    parsed_children = list_children(service, parsed_folder["id"]) if parsed_folder else None
    if parsed_children is None:
        card.note = "No folder for this company in Parsed yet"
    for pdf in pdfs:
        status = check_document(service, pdf["name"][:-4], parsed_children)
        status.pdf_id = pdf["id"]
        card.docs.append(status)
    return card


def build_library(make_service, reports_id: str, parsed_id: Optional[str]) -> list[CompanyCard]:
    """make_service() must return a fresh Drive client: the Google client is not safe to share between threads."""
    service = make_service()
    companies = sorted((f for f in list_children(service, reports_id) if _is_folder(f)), key=lambda f: f["name"].lower())
    parsed_by_company = {}
    if parsed_id:
        parsed_by_company = _by_name([f for f in list_children(service, parsed_id) if _is_folder(f)])
    with ThreadPoolExecutor(max_workers=4) as pool:               # one company per thread, each with its own client
        return list(pool.map(lambda c: build_card(make_service(), c, parsed_by_company), companies))
