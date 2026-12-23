# To do

What's next for the app and pipeline, most useful first. Tick items off (`[x]`) as they land; move finished ones to
"Done" with the commit.

## Next up

- [ ] **Connect the chat to the parsed reports.** The chat screen exists (`/`, `App/static/chat.js`) but only gives
  placeholder replies. Build a backend route that answers from a company's parsed files (`annual_report.json`,
  `chunks.jsonl`) with the Claude API, and shows page references. Start with one report at a time; the company can
  be picked or worked out from the question.
- [ ] **Try a full parse from the app, signed in.** The pipeline has run on a real report from the command line
  (see Done), but the app's download -> parse -> upload to `Parsed/` path, the Stop button and the new
  "Reuse the Docling file" option have not been tried with a real Google sign-in yet.
- [ ] **Holdings counts a little short in 2024** ("stated 121, parsed 112" per region in `issues.txt`); 2025 has
  the same kind of gap to check. Look at which subsidiary rows the holdings reader drops.
- [ ] **Re-parse Siemens 2023 and 2024 in Drive.** `Parsed/Siemens/NYSE_SI_2023` and `_2024` (26-27 Nov) were made
  from the Siemens Limited (India) reports, so their figures are wrong although the app shows them as parsed. In
  the app choose **Read the PDF again** (reusing the old Docling file is stopped by the currency check).
- [ ] **Try the knowledge graph (v0.7).** `pip install rdflib pyshacl duckdb pytest`, then `kg/to_rdf.py` and
  `kg/validate.py` (see `OntologyPipeline/kg/README_KG.md`). Merged but not yet run here.

## Later

- [ ] **"Parse all missing years" for a company.** Siemens has 16 years of reports; a queue that parses the missing
  ones one after another instead of clicking each tile.
- [ ] **Company page with trends across years.** Clicking a company card opens its key figures (revenue, net income,
  ...) as small charts across the parsed years, plus which years are missing.
- [ ] **Check the report year as well as the currency.** Stop a file whose report year doesn't match the year in its
  name (one HSBC file's front page mixes "2024" and "2023"). Extends `OntologyPipeline/report_identity.py`.
- [ ] **Identity check margin.** Siemens AG reports pass the currency check with a score of 5-10 against a minimum
  of 4, because their opening pages are mostly contents. Fine today; if a real report ever comes out "unclear",
  read a few more pages (`FRONT_PAGES`).

## Team items (not code)

- [ ] B10 / D2: Microsoft consistency.
- [ ] D2: Siemens year coverage. The Siemens folder now has one Siemens AG report per year, 2010-2025
  (2022-2024 replaced on 2026-12-08: the old files were Siemens Limited, India, in rupees).
- [ ] D4: verify patent numbers.
- [ ] G1: remove from Mert's tracker row; update tracker Status cells.
- [ ] Put the "Scaling the pipeline: one folder per company" report into the school Drive under
  `ENS491-492_523/04_Documents` (check its length: 1-2 pages).

## Done

- [x] App redesign: Warm paper theme, chat as home page, company cards, Settings, collapsible navbar
  (`cf60c44`; details in `docs/ui-changes.md`).
- [x] Wrong-company check: reports in another currency than the company's are stopped before mapping (`4f8c150`).
- [x] Siemens 2022-2024 in Drive replaced with the Siemens AG reports.
- [x] First real parse on the GPU: NYSE_SI_2024 (222 pages) in 226 s on the RTX 4050, 0 checks failed;
  2024 revenue EUR 75,930m matches the figure in the 2025 report.
- [x] Re-parse reuses the Docling JSON already in Drive: 4 s instead of ~4 min, output byte-identical to reading
  the PDF.
- [x] Siemens 2024 segments: the part heading "Combined Management Report for fiscal 2024" was not recognised, so
  the segment tables were skipped. Part headings now also match without a trailing year; NYSE_SI_2024 now has all
  5 segments (335 metrics, was 253) and NYSE_SI_2025 output is byte-identical to before.
- [x] Pipeline v0.7 (Kartal) merged into the per-company layout: mapper fixes, balance checks, dimension field,
  knowledge graph and tests. The "17 687" figure was note 17 merged into the value 687, fixed by v0.7.
