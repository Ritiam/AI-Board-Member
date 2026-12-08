"""
Is this report really the configured company's? A quick look at its first pages before anything is mapped.

The cheapest reliable signal is the reporting currency: a subsidiary's or another company's report that was saved
under the wrong name almost always reports in a different currency (Siemens Limited, India, in rupees, filed as
NYSE_SI_2023 where Siemens AG reports in euros). So:

    result = check_currency(docling_json_dict, cfg)
    result.ok           False -> the report's front pages are clearly in another currency than cfg["currency"]
    result.detected     the currency the front pages use most ("EUR", "USD", ...), or None if unclear
    result.message      one sentence for people

Only strong signals count; when the front pages say little about money the result is "unclear" and passes.

    python report_identity.py parsed/NYSE_SI_2023/NYSE_SI_2023.json [...]     check Docling files from the command line
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

FRONT_PAGES = 8            # how far into the report to look
MIN_SCORE = 4              # below this, the front pages don't say enough to judge
EXPLICIT = 10              # weight of a sentence that names the reporting currency outright

# Patterns per currency. Docling often turns the Indian rupee sign into a backtick ("(` in million)").
SIGNALS: dict[str, list[str]] = {
    "INR": [r"₹", r"`\s*in\s+(?:millions?|crores?|lakhs?)", r"`\s?\d", r"`\s*per\s+share", r"\bRs\.?\s?\d", r"\bINR\b", r"\brupees?\b", r"\bcrores?\b", r"\blakhs?\b"],
    "USD": [r"US\s?\$", r"\bUSD\b", r"US dollars?", r"(?<![A-Z])\$\s?\d", r"\$\s?(?:m|bn|million|billion)\b",
            r"in millions?,? except"],
    "EUR": [r"€", r"\bEUR\b", r"\beuros?\b"],
    "GBP": [r"£", r"\bGBP\b", r"\bsterling\b"],
    "JPY": [r"¥", r"\bJPY\b", r"\byen\b"],
    "CHF": [r"\bCHF\b", r"Swiss francs?"],
    "TRY": [r"(?-i:\bTRY\b)", r"₺", r"Turkish lira"],        # (?-i:...): not the English word "try"
}
NAMES = {"INR": r"(?:Indian )?rupees?|INR|₹|`", "USD": r"US dollars?|USD|US\$", "EUR": r"euros?|EUR|€",
         "GBP": r"(?:pounds? )?sterling|GBP|£", "JPY": r"yen|JPY", "CHF": r"Swiss francs?|CHF", "TRY": r"Turkish lira|(?-i:TRY)"}
EXPLICIT_RE = re.compile(r"(?:currency we report in|reporting currency|presentation currency|presented in|"
                         r"expressed in|amounts? in)\W{0,3}(?:is |are )?(?:the )?(?:in )?"
                         r"(?P<cur>" + "|".join(f"(?:{v})" for v in NAMES.values()) + ")", re.I)
COMPILED = {cur: [re.compile(p, re.I) for p in pats] for cur, pats in SIGNALS.items()}


@dataclass
class IdentityResult:
    ok: bool
    expected: str
    detected: str | None
    scores: dict = field(default_factory=dict)
    message: str = ""


def front_text(doc: dict, pages: int = FRONT_PAGES) -> str:
    """The text (body text and table cells) of the first `pages` pages of a Docling document."""
    def on_front(item) -> bool:
        prov = item.get("prov") or []
        return bool(prov) and min(p.get("page_no", 10 ** 6) for p in prov) <= pages

    parts = [t.get("text", "") for t in doc.get("texts", []) if on_front(t)]
    for table in doc.get("tables", []):
        if on_front(table):
            parts += [c.get("text", "") for c in (table.get("data") or {}).get("table_cells", [])]
    return "\n".join(p for p in parts if p)


def pdf_front_text(pdf: Path, pages: int = FRONT_PAGES) -> str:
    """The text layer of the first `pages` pages of a PDF, read in well under a second (pypdfium2 comes with
    Docling). Lets the pipeline stop a wrong report before the slow conversion. '' if it can't be read."""
    try:
        import pypdfium2
        doc = pypdfium2.PdfDocument(str(pdf))
        try:
            return "\n".join(doc[i].get_textpage().get_text_range() for i in range(min(pages, len(doc))))
        finally:
            doc.close()
    except Exception:                       # not installed, encrypted, damaged: the check after conversion still runs
        return ""


def _which(name: str) -> str | None:
    for cur, pat in NAMES.items():
        if re.fullmatch(pat, name, re.I):
            return cur
    return None


def currency_scores(text: str) -> dict[str, int]:
    scores = {cur: sum(len(rx.findall(text)) for rx in rxs) for cur, rxs in COMPILED.items()}
    for m in EXPLICIT_RE.finditer(text):
        cur = _which(m.group("cur"))
        if cur:
            scores[cur] += EXPLICIT
    return {c: s for c, s in scores.items() if s}


def check_text(text: str, expected: str, company: str = "this company") -> IdentityResult:
    expected = (expected or "").upper()
    scores = currency_scores(text)
    if not scores or max(scores.values()) < MIN_SCORE:
        return IdentityResult(True, expected, None, scores, "Reporting currency unclear from the first pages; not checked.")
    detected = max(scores, key=scores.get)
    if detected == expected or expected not in SIGNALS:
        return IdentityResult(True, expected, detected, scores, f"Reports in {detected}, as expected.")
    if scores.get(expected, 0) * 2 >= scores[detected]:      # both are prominent: not clear enough to stop
        return IdentityResult(True, expected, detected, scores,
                              f"Mentions both {detected} and {expected}; assuming {expected}.")
    return IdentityResult(False, expected, detected, scores,
                          f"This report's first pages are in {detected}, but {company} is set up to report in {expected}. "
                          f"It may be another company's report (for example a subsidiary's) saved under this name.")


def check_currency(doc: dict, cfg: dict) -> IdentityResult:
    return check_text(front_text(doc), cfg.get("currency", ""), cfg.get("name") or cfg.get("short_name") or "this company")


if __name__ == "__main__":
    import company_config
    bad = 0
    for arg in sys.argv[1:]:
        path = Path(arg)
        doc = json.loads(path.read_text(encoding="utf-8"))
        cfg = company_config.for_document(doc.get("name") or path.stem)
        r = check_currency(doc, cfg)
        bad += not r.ok
        print(f"{'OK  ' if r.ok else 'FAIL'} {path.name}: {r.message}  scores={r.scores}")
    sys.exit(1 if bad else 0)
