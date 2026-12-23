# AI Board Member: Annual Report → Ontology, v0.5 (multi-company: Siemens, Apple, HSBC)

Turns a Docling-parsed annual report (`.json` export) into one validated `AnnualReport` object built on a
modular ontology: **FIBO** for entities, governance, ownership, shares and ratings; the **IFRS Accounting
Taxonomy** for financial statement lines; project extensions for narrative content. The pipeline stops
**before** the graph: `out/<doc>.annual_report.json` is the hand-off to the graph step.

```
PDF ─(Docling)─► <doc>.json ─(docling_reader.py)─► chunks (part, heading path, pages, routes)
                                 ├─ tables ─(table_mappers.py + concepts.py)─► annual_report.json   ◄─ hand-off
                                 └─ text  ─► llm_queue.jsonl  (LLM extraction = next step)
```

Full explanation with real before/after examples: see the team docs
"Rapor → Ontoloji Pipeline'ı: Sistem Özeti" (TR) / "Report → Ontology Pipeline: System Overview" (EN).

## Run

```bash
pip install pydantic
python map_report.py NYSE_SI_2025.json out/
python verify.py out/NYSE_SI_2025.annual_report.json
# optional, after changing the ontology:  pip install docling-graph && python lint_ontology.py
```

## What's new in v0.3

- **IFRS taxonomy mapping.** Every Siemens primary-statement and segment line (143 lines) is mapped in
  `companies/siemens/concept_map.csv`: 111 exact, 20 close, 12 with no IFRS element (company KPIs, ratios).
  Every concept is checked against the IFRS Accounting Taxonomy 2024 (`concept_maps/ifrs_2024_concepts.csv`,
  3,753 line-item elements). Two of the v0.2 hand-written concepts did not exist in the taxonomy; fixed.
- **`verify.py` checks are written against IFRS concepts**, not Siemens labels, so they apply to any mapped
  company. 22/22 pass for Siemens.
- **New module `capital_market`** (FIBO SEC/FBC/IND): ShareInfo (ListedShare), DividendDecision (Dividend),
  ShareBuyback, CreditRatingRecord (CreditRating, CreditRatingAgency). Credit rating tables are read by a
  generic deterministic mapper (Siemens: 8 ratings, Moody's and S&P).

## What's new in v0.5: companies are config files

Adding a company = copying a folder (`companies/apple/`) and editing its `config.json`. `company_config.py` validates it on
load and finds the company from a token in the file name (`NYSE_SI_2025` -> `SI`).

Moved out of code into config: company metadata, fiscal-year-end rule (`fixed` or `last_weekday`), statement location
(`by: part` or `by: pages`), the report-part heading table and default part (was Siemens-only in `docling_reader.py`),
which readers run (segments, boards, attendance, ratings, holdings) with their heading patterns, board names and types,
and the German co-determination parity check in `verify.py` (`checks.supervisory_board_employee_parity`).

Result: Siemens output is byte-identical to before (`.annual_report.json`, chunks, LLM queue). HSBC no longer inherits
Siemens' part headings, so 578 chunks that were mislabelled "corporate_governance_statement" now fall in `notes` /
`report_body`. Apple gets 10-K item parts.

Still hard-coded (next step, "two-layer readers"): the column layouts and footnote meanings inside
`map_board_members_table`, `map_attendance_table` and `map_holdings_tables` in `table_mappers.py`.

## What's new in v0.4 (Apple / HSBC work; Siemens must stay identical)

Not yet run on real Apple/HSBC Docling files. Tested only on synthetic grids; Siemens regression is `compare_runs.py`.

- `COMPANIES` has AAPL (US-GAAP, USD, FY ends last Saturday of September) and HSBA (IFRS, USD). File names must contain
  the key as a token: `NASDAQ_AAPL_2025.json`, `LSE_HSBA_2025.json`. **`statement_pages` must be filled in** (PDF page
  numbers of the primary statements, from `inspect_docling.py`); without it no statements are mapped and issues.txt says so.
- Scale: first unit in the header wins (`in millions` before `reflected in thousands`), `$m` / `$bn` / `£000` recognised,
  the line above the table is used when the grid has no unit, and a missing unit is logged instead of silently 1.
  Share counts get their own unit (`number of shares ... in thousands`) and are stored as `count`.
- Numbers: `$ 391,035`, `(2,266 )`, `—` parse. Full dates in column headers (`September 28, 2024`) set the period end.
- Statement detection: `Statements of Operations`, `Balance Sheets`, shareholders' equity; row-label fallback when the
  heading is not attached to the table. Changes-in-equity tables are logged, not mapped.
- Colon sections (`Cost of sales:`) close at their `Total ...` row; the first section row is no longer eaten by the header.
- `docling_reader`: `default_part` / `part_titles` per company so reports without Siemens-style part headings are not skipped.
- `verify.py`: sign-agnostic, checks skip (and are counted) when the company does not present the lines; US-GAAP skips
  concept checks until a US-GAAP map exists.
- New: `inspect_docling.py` (run first on each JSON), `compare_runs.py` (old vs new metrics).

## Changing the ontology

- **Switch a module off/on:** `ontology/config.py` → `"governance": False`.
- **Add a module:** copy `ontology/_module_template.py` to `ontology/<name>.py`, edit it, add `"<name>": True`
  to `config.py`, run `python lint_ontology.py`.
- **Map a new company's lines to a standard:** add `companies/<name>/concept_map.csv` (same columns as the Siemens
  file). Lines without a row fall back to identical labels mapped `exact` in other companies of the same framework;
  everything still unmapped is listed in `issues.txt`.

## Files

| File | What it does |
|---|---|
| `ontology/config.py` | Which modules are on. The file you edit most. |
| `ontology/core.py` | Company, Person, Period, MonetaryValue, SourceRef, `edge()` (always on) |
| `ontology/<module>.py` | financials, governance, compensation, risks, targets, legal, transactions, holdings, audit, capital_market |
| `ontology/_module_template.py` | Template for a new module |
| `ontology/base.py`, `ontology/__init__.py` | Plumbing: builds `AnnualReport` from the enabled modules |
| `companies/<name>/concept_map.csv` | Reviewed line → IFRS / US-GAAP concept map of one company (match + note per line) |
| `concept_maps/ifrs_2024_concepts.csv` | IFRS Accounting Taxonomy 2024 line items (IFRS Foundation; names from `full_ifrs-cor_2024-03-27.xsd`, English labels from the 2022 label linkbase) |
| `concepts.py` | Attaches IFRS concepts to FinancialMetric records |
| `docling_reader.py` | Docling JSON → chunks with report part, heading path, pages, target classes |
| `table_mappers.py` | Deterministic table → ontology mappers (statements, segments, boards, attendance, holdings, ratings) |
| `map_report.py` | Runs everything for one report; company metadata in `COMPANIES` |
| `verify.py` | Accounting identities (by IFRS concept) + board-structure + rating checks |
| `lint_ontology.py` | docling-graph template lint (optional) |
| `out/` | Siemens fiscal 2025 results |

## Siemens fiscal 2025

340 metrics (264 with an IFRS concept) · 5 segments · 7 boards/committees (62 memberships) · 770 holdings ·
8 credit ratings · 1,073 chunks, 644 in the LLM queue · 16 issues logged · `verify.py` 22/22 · lint: no warnings.

## Known gaps

Holdings list ~94% parsed · governance table parsing is Siemens/German-layout specific · company metadata is
configured, not extracted · narrative modules wait for LLM extraction · IFRS labels are from the 2022 label
file (2024 element names are authoritative; a few 2023-24 elements show a generated label).

## v0.5 addendum: HSBC concept map
- `companies/hsbc/concept_map.csv`: all 162 distinct HSBC lines decided (82 exact, 29 close, 51 none). Every row has `review=proposed`: a human should confirm the "exact" and "close" rows before they count as answer-key quality.
- `concepts._norm` strips trailing footnote numbers (`Loans and advances to customers 3` -> same key as without the 3).
- HSBC's subtotal rule is now code in `companies/hsbc/statements.py`; Siemens and Apple output is byte-identical to before.
- `verify.py`: the NCI+owners and cash-flow ProfitLoss identities are skipped when the report has no such line (HSBC).

## v0.5 addendum: Apple (US-GAAP) concept map
- `companies/apple/concept_map.csv`: all 84 distinct Apple lines tagged (us-gaap element names; 72 exact / 12 close, none unmapped). All rows `review=proposed`.
- `concept_maps/usgaap_concepts_observed.csv`: ~3,000 us-gaap element names seen in real filings (taken from the edgartools package data). It is a SAMPLE, not the FASB taxonomy (the FASB site is not reachable from the build environment). Names missing from it are listed in the issues file as "verify against the FASB taxonomy" (9 Apple tags).
- `concepts.py` is framework-aware (`ifrs_<co>.csv` / `usgaap_<co>.csv`); `verify.py` has US-GAAP identity checks (gross profit, operating income, net income across statements, balance sheet). Apple: all pass. Siemens/HSBC output identical to before.

- Validation update: 83 of the 84 Apple tags are confirmed as elements in Apple's own XBRL filing (Dec 2024 10-Q label/presentation files from the EconGraph test data); 4 tags I had guessed were corrected (derivative lines -> us-gaap CashFlowHedge elements Apple labels identically; total OCI -> `...NetOfTaxPortionAttributableToParent`). Only `ProceedsFromIssuanceOfLongTermDebt` is unconfirmed (that 10-Q has no debt issuance line; the name is a standard us-gaap element seen in other filings). The `review` column of `usgaap_apple.csv` records the evidence per row.

## v0.5 addendum: one folder per company

Everything specific to one company now lives in `companies/<name>/`. Shared code never mentions a company.

```
companies/
├── siemens/   config.json  concept_map.csv  governance.py  checks.py
├── hsbc/      config.json  concept_map.csv  statements.py
└── apple/     config.json  concept_map.csv
```

| File | Role | Needed? |
|---|---|---|
| `config.json` | names, fiscal-year rule, statement pages, report section titles, which readers run | yes |
| `concept_map.csv` | the company's lines mapped to IFRS / US-GAAP elements | recommended |
| `company.py` | the company's own class `Parser(CompanyParser)`; overrides only what differs (see v0.6) | optional |
| other `.py` files | private helpers of `company.py` (Siemens: `governance.py`, `checks.py`), loaded with `load_sibling` | optional |

- Shared: `docling_reader.py`, `table_mappers.py` (number/unit parsing, statement tables), `concepts.py`, `review_flags.py`,
  `verify.py` (checks written against standard tags), `company_config.py`, `ontology/`.
- A company without `governance.py` simply gets no board/holdings/rating output; those sections are flagged
  `reader_not_configured` and go to the text (LLM) route.
- A fix inside one company's folder cannot change another company's output. Regression: Siemens, Apple and HSBC reports
  were byte-identical before and after this restructure (`compare` with `cmp`); only the review flag for the missing
  Apple/HSBC ratings reader changed wording (`reader_found_nothing` -> `reader_not_configured`).
- Apple's header fixes turned out to be generic and stayed shared; only HSBC's subtotal rule was truly company-specific.

## v0.6 addendum: one pipeline, from Python or from the app

**Add a company** (3 steps)
1. `python pipeline.py init NYSE_MSFT_2025 --name "Microsoft Corporation" --framework US-GAAP --currency USD --country "United States"`
   creates `companies/msft/config.json` (+ an empty `concept_map.csv`). Every `TODO` must be replaced (fiscal-year rule, statement pages).
2. `python pipeline.py check NYSE_MSFT_2025` says READY, or lists what is missing.
3. Optional files as needed: `concept_map.csv`, `statements.py`, `governance.py`, `checks.py` (see v0.5).

**Run it**
- `python pipeline.py run inputs/NYSE_MSFT_2025.pdf --out parsed/` (a Docling `.json` also works and skips the slow PDF step).
- Output: `parsed/<doc_id>/` with `.json .md _tables/` (Docling) and `.annual_report.json .chunks.jsonl .llm_queue.jsonl .issues.txt .needs_review.jsonl .verify.txt`.
- It works in a hidden `parsed/.<doc_id>.partial` folder and renames it only when every step succeeded. On any error, or Ctrl+C, that folder is deleted.

**In the app** (`python ai_board_app/launch.py`)
- Click a report. *Company-specific formatter not found* -> nothing was set up for it (shows the `init` command). Set up but unfinished -> lists what is missing. Ready -> "Do you want to parse this document?"
- Yes: a progress bar appears under the report (download -> pipeline -> upload to `Parsed/<Company>/<doc_id>/`).
- Re-parsing a report whose Docling JSON is already in `Parsed/<Company>/<doc_id>/` offers **Reuse the Docling file**:
  the job downloads that JSON instead of the PDF, skips Docling and rebuilds the `.md` and `_tables/` from it
  (seconds instead of minutes; output identical). **Read the PDF again** does the full run (after a Docling update).
  From the command line the same happens with `pipeline.py run parsed/<doc_id>/<doc_id>.json`.
- Click the report while it runs: "Stop parsing?" Stop kills the pipeline process, deletes the temp folder and any half-uploaded Drive folder. The previous parsed copy stays untouched until the new one has fully uploaded.
- First parse asks Google once for the full Drive scope (needed to upload). Add `https://www.googleapis.com/auth/drive` under Google Cloud -> Data Access first.

Layout: `pipeline.py` (CLI + `run_document`), `convert_pdfs.py` (`convert_pdf`), `ai_board_app/{jobs.py,drive_io.py}` (background jobs, Drive upload), `ai_board_app/static/{app.js,style.css}`.
Untested here (no Docling / Windows / real Google): the PDF conversion step, `taskkill` on Windows, the real consent screen.


## v0.6b: one contract between shared code and a company

Shared code never looks for a particular file or function in a company folder. It only does:

```python
parser = load_parser(cfg)        # companies/<name>/company.py -> class Parser, or the default CompanyParser
result = parser.build(ctx)       # map_report.py
parser.checks(report, check, skip)   # verify.py
```

`company_base.py` holds `CompanyParser` (the default, driven by `config.json`) and the hooks a company may override:
`closes_section`, `board_members`, `attendance_table`, `holdings_tables`, `is_rating_table`, `rating_table`, `checks`
(or the whole `build`). Apple has no `company.py`, HSBC overrides one hook, Siemens overrides the readers and checks.
Verified: Siemens, Apple and HSBC outputs, logs and verify results are byte-identical to before this change.

Folder layout used by the app: `Project/App` (the web app) next to `Project/OntologyPipeline` (everything else).
The app finds `pipeline.py` itself (set `PIPELINE_DIR` to override).

### GPU (much faster PDF reading)
`pip install docling` on Windows usually installs CPU-only PyTorch. Check: `python -c "import torch; print(torch.cuda.is_available())"`.
If False, install the CUDA build (pick your CUDA version at pytorch.org), e.g.:
`pip uninstall -y torch torchvision && pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128`
(`cu124` has no wheels for newer Python versions; `cu128` works with Python 3.14 and an RTX 4050.)
The app's progress label then says "Reading the PDF on GPU: <your card>".

### Wrong-company check (`report_identity.py`)
A report saved under the wrong name is stopped before it is mapped. The check looks at the currency the first
8 pages use and compares it with `currency` in the company's `config.json`. Example: `NYSE_SI_2022`-`2024` in Drive
are reports of **Siemens Limited** (India, in rupees), not Siemens AG (euros), and stop with:
"This report's first pages are in INR, but Siemens Aktiengesellschaft is set up to report in EUR. It may be another
company's report (for example a subsidiary's) saved under this name."
- For a PDF it reads the PDF's own text first (under a second), so a wrong report fails before the slow Docling step;
  it checks the Docling text again afterwards (and for `.json` input).
- It only stops on a clear mismatch: when the front pages say little about money, or mention both currencies a lot,
  it lets the report through.
- `--skip-identity-check` on `pipeline.py run` maps the report anyway.
- `python report_identity.py parsed/<doc_id>/<doc_id>.json` checks existing Docling files.
- Tests: `python tests/test_report_identity.py`.

## What's new in v0.7 (bug fixes, dimension field, KG finished)

All changes are in `table_mappers.py`, `concepts.py`, `verify.py`, `ontology/financials.py`, `concept_maps/`
and `kg/`. Everything else is unchanged from v0.6.

**Mapper fixes** (`table_mappers.py`)

| # | Bug (v0.6) | Fix |
|---|---|---|
| 1 | Opening/closing cash balances had the full-year period (end of Y, duration) | Balance rows (`at beginning/end of period`, `at 1 Jan`, `at 31 Dec`, `beginning/ending balances`) are instants. **Opening balance of Y = instant at the end of Y-1**; `fiscal_year` stays Y. |
| 2a | Siemens: `cash_flows_from_financing_activities__` glued to the cash reconciliation rows | Reconciliation rows (`Change in cash…`, `Effect of … exchange rates`, `Cash … at beginning/end`, `Less: cash … held for disposal`) close the open section and get no prefix. All companies. |
| 2b | HSBC: `attributable_to__profit_for_the_year`, `attributable_to__basic/diluted_earnings…`; the bullets became children of the first bullet (`ordinary_shareholders…__non_controlling_interests`) | Bullets directly under `Header:` are siblings (`attributable_to__non_controlling_interests`). The first plain row after them closes the section. A total printed again with identical values (HSBC repeats `Profit for the year`) is dropped and logged. |
| 2c | Apple: `financing_activities__` on the two reconciliation rows | Same rule as 2a. |
| new | Apple cash flow: Docling merged the first row (`…beginning balances`) into the column header, so that figure was lost | A labelled header row whose cells end in `year + number` is split back into header + data row (benchmark failure mode). |
| new | Benchmark rule R1: a note number pushed into a value cell (`17 (594)`, `4 (1,451)`) was an unparseable cell | Split when the rest is a grouped or bracketed number; logged with `(R1)`. Recovers Siemens OCI remeasurements 2025 and HSBC net cash outflow on disposals 2025. |
| new | HSBC `Cash and cash equivalents at 31 Dec 6`: footnote in the key | Trailing footnote after a date is dropped (`…_at_31_dec`). |

**Concept maps and ontology**

- `FinancialMetric.dimension_axis` / `dimension_member` (bug 4). Optional `axis`, `member` columns in the concept maps.
  Apple Products / Services (net sales and cost of sales) are now `exact` with `srt:ProductOrServiceAxis` +
  `us-gaap:ProductMember` / `ServiceMember`, as in Apple's own XBRL.
- HSBC redemption of preference shares and other equity instruments → `ifrs-full:PaymentsOfOtherEquityInstruments` (`close`);
  share buy-back keeps `PaymentsToAcquireOrRedeemEntitysShares` (bug 3).
- Siemens opening cash → `CashAndCashEquivalentsIfDifferentFromStatementOfFinancialPosition` (the opening 9,368 includes
  cash of disposal groups and equals the prior "at end of period" line, not the balance sheet 9,156).
- Renamed keys follow the mapper fixes (HSBC 9 rows, Siemens 6, Apple 2 + 1 new). `accounting_framework` spelled `US-GAAP` everywhere.
- `concepts.py`: warns when an element's period type (instant/duration, IFRS taxonomy) disagrees with the figure;
  segment and note tables take the instant flag from the element (Siemens segment `total_assets`).

**Checks**

- `verify.py`: opening balance (Y) = closing balance (Y-1); same element at the same date has one value across
  statements; period type of every element; headline checks ignore dimension members and opening balances.
- `tests/`: `test_mappers.py` (synthetic tables incl. the Siemens cash-flow page), `test_verify.py`, `test_kg.py`,
  and `regression_pages.py` (old vs new mapper on 17 real single-page Docling files from the parser benchmark).

**Knowledge graph**: see `kg/README_KG.md` (report-scoped metric nodes, aspect key, restatement policy,
3 new SHACL rules, five template queries, DuckDB baseline) and `kg/EVIDENCE_ID.md` (contract with Path B).

**Regression result** (`python tests/regression_pages.py <v0.6 folder> <pages folder>`): 676 → 678 metrics,
646 unchanged. Every one of the 59 changed keys is a fix listed above. Siemens primary statements p43/p44 are
identical apart from the R1 recovery.

**Re-run needed on the full reports.** The full Docling JSONs (14–17 MB) and the HSBC PDF (10 MB) are over the
Drive connector's download limit, so `results/` still holds the v0.6 output. To refresh:

```bash
for f in NYSE_SI_2025 NYSE_HSBC_2025 NASDAQ_AAPL_2025; do
  python map_report.py <docling folder>/$f.json results_v07/
  python compare_runs.py results/$f.annual_report.json results_v07/$f.annual_report.json   # expect only the changes above
  python verify.py results_v07/$f.annual_report.json
done
python kg/to_rdf.py results_v07/*.annual_report.json --out kg/out && python kg/validate.py kg/out
python tests/regression_pages.py <v0.6 folder> tests/pages     # page-level old-vs-new, no full JSONs needed
python -m pytest tests/
```

**Data warning (found while testing cross-year graphs).** The `NYSE_SI_2023` / `NYSE_SI_2024` annual_report.json
files on Drive come from **Siemens Limited (India)** reports: tables headed "Balance Sheet as at 30 September 2024
(Currency: Indian rupees millions)", standalone and consolidated statements, auditor signature P. N. Parikh. They are
stored as Siemens Aktiengesellschaft in EUR, and standalone and consolidated figures share keys (68 / 89 merged
figures). The KG rejects them (466 SHACL violations). Siemens AG history needs the Siemens AG 2023/2024 reports.

**Merged into the per-company layout.** The concept maps are `companies/<name>/concept_map.csv`; HSBC's subtotal rule stays in `companies/hsbc/company.py`. Graph and test dependencies: `pip install rdflib pyshacl duckdb pytest`.

## MCP server and chat

`OntologyPipeline/mcp_server.py` serves the parsed reports as five read-only tools, answered from the knowledge
graph: `list_entities`, `get_metric`, `compare_periods`, `get_evidence`, `list_flags`. It reads
`results/` and `parsed/` (or `$ABM_DATA`). Restart it after parsing a new report.

**Claude Desktop** (no API key needed): Settings -> Developer -> Edit Config, add this, then restart Claude Desktop.
Use your own project path.

```json
{
  "mcpServers": {
    "ai-board-member": {
      "command": "C:\\path\\to\\AI-Board-Member\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\AI-Board-Member\\OntologyPipeline\\mcp_server.py"]
    }
  }
}
```

**The app's chat** (`App/chat.py`) connects to the same server and lets Claude use the tools. It needs Claude API
access: set `ANTHROPIC_API_KEY`, or sign in with `ant auth login`, then start the app. `CHAT_MODEL` changes the
model. Questions and the looked-up figures and report text are sent to the Claude API.

