# Knowledge graph, v0.7

```bash
pip install rdflib pyshacl duckdb
python kg/to_rdf.py results/*.annual_report.json --out kg/out
python kg/validate.py kg/out                        # exit 1 on any violation; details in kg/out/<doc>.shacl.txt
python kg/query.py kg/queries/<query>.rq --out kg/out
python kg/duckdb_baseline.py results/*.annual_report.json --kg kg/out
python -m pytest tests/                              # mapper, verify and KG tests
```

## What changed since v0.6

| Change | Why |
|---|---|
| **One metric node per report** (`report_scoped=True` on `FinancialMetric`; IRI `data/FinancialMetric/<document>/<company>_<key>`) | v0.6 gave a figure the same IRI in every report that printed it. With next year's report loaded, a restated figure became one node with two values and two sources. Now each report's number is its own node; restatements are a query, not a collision. |
| **`abm:aspectKey`** on every mapped figure: `element \| member \| segment \| basis \| kind \| period end \| I/D` | The XBRL notion of a fact's identity, independent of labels and key names. Same aspect key = same fact. Used by the SHACL consistency rules and the restatement / time-series queries. A single literal keeps the joins fast in rdflib. |
| **Dimension**: `abm:dimensionAxis`, `abm:dimensionMember` (+ `…Iri`) | Apple Products / Services carry the same element as the total; the member (`us-gaap:ProductMember` on `srt:ProductOrServiceAxis`) tells them apart, as in Apple's XBRL filing. |
| **Element catalogue** in `ontology.ttl`: every element the graph uses, as `abm:TaxonomyElement` with `rdfs:label` and `abm:periodType` (IFRS) | Lets SHACL check stocks vs flows. |
| **New SHACL rules** (below) | Catch every bug on the v0.6 list automatically. |
| **Five template queries**, **DuckDB baseline**, **evidence-ID contract** (`EVIDENCE_ID.md`) | Next-steps list. |

## SHACL rules added in v0.7

| Shape | Severity | Rule |
|---|---|---|
| `PeriodTypeShape` | Violation | An instant element (taxonomy) must have an instant period, a duration element a duration period. |
| `BalanceConsistencyShape` | Violation | In one report, two `exact` figures with the same aspect key and an instant period must have the same value. This covers opening balance (Y) = closing balance (Y-1) and cash-flow closing cash = balance-sheet cash. |
| `ConflictingFiguresShape` (rewritten) | Warning | Two flows in one statement with the same aspect key but different values. Now keyed on period end and member, so Apple Products vs Total no longer collide. |
| `DimensionShape` | Violation | A member needs its axis and its element. |
| `SourceRefShape` (extended) | Violation | `evidenceId` follows `<document>/p<page>/<docling_ref>` and starts with the source's own document. |

**Test on the v0.6 output** (the old `results/*.annual_report.json` converted with the v0.7 KG code):
16 violations + 26 warnings, and they are exactly the bugs on the list.

| Found | Bug |
|---|---|
| 6 `PeriodTypeShape` (HSBC), 8 (Siemens cash rows) | cash balances stamped as full-year durations |
| 2 `PeriodTypeShape` (Siemens `segment_table:total_assets`) | new: segment assets are stocks (fixed in `concepts.py`: segment/note tables take the instant flag from the element) |
| 6 warnings HSBC | 3 × opening/closing cash at the same date, 3 × buy-back and redemption on one element |
| 2 warnings Siemens | opening/closing cash at the same date |
| 18 warnings Apple | Products / Services / Total on one element (no dimension) |

The v0.7 output of the same pages passes with 0 violations and 0 warnings.

## Restatement policy

1. Every report is its own named graph (`data/graph/<document_id>`) and keeps every figure it printed,
   comparatives included. Nothing is overwritten or deleted.
2. Two figures are "the same fact" when company and aspect key match.
3. **Current value = the figure from the latest report** that prints the fact (`time_series_latest.rq`).
   Older values stay queryable with their own source page.
4. A different value in a later report is a restatement (`restatements.rq`). Its source page is the
   evidence; the reason (IAS 8 error, policy change, discontinued operation) is narrative and comes from Path B.
5. Inside one report a stock has one value (`BalanceConsistencyShape`); a mismatch there is an error,
   not a restatement.

Tested in `tests/test_kg.py` with two synthetic reports (FY2025 restates FY2024 revenue).

## Template queries (`kg/queries/`)

| # | File | Question |
|---|---|---|
| Q1 | `metric_with_source.rq` | Value of an element for every company and year, with page and evidence ID. |
| Q2 | `time_series_latest.rq` | Time series of an element, latest report wins (restatement policy). |
| Q3 | `restatements.rq` | Facts printed with different values in two reports. |
| Q4 | `breakdown.rq` | A total and its parts (dimension members, segments) with % of total. |
| Q5 | `evidence_lookup.rq` | Path B chunk ID → every fact from the same table (the A↔B join). |

Parameters sit in each file's `VALUES` line.

rdflib note: avoid property paths (`a/b`) and long flat self-joins in heavy queries. Join on `abm:aspectKey`
in a sub-select first (Q3 went from 15 s to 0.1 s that way).

## DuckDB baseline (`kg/duckdb_baseline.py`)

The same five questions as SQL over one flat table built from the same JSON files.
On the v0.7 page outputs (HSBC + Apple, 512 figures), all five give **identical answers**. SQL takes 2–10 ms
per query, SPARQL on rdflib 50–1,100 ms.

What this means for us:
- For numeric questions over financial figures alone, a table is faster and simpler. The graph is not
  justified by these five questions.
- The graph earns its place in three ways. It holds heterogeneous entities in one model (board seats,
  persons, ownership, ratings, figures) with FIBO alignment. It enforces cross-entity rules declaratively
  in SHACL. And it gives one join key to Path B.
- Recommendation: keep RDF as the system of record. Keep the DuckDB view for analytics and as a
  regression check: if SQL and SPARQL ever disagree, one of the two is wrong.

## Minimal ontology profile (what the graph actually uses)

From the three 2025 reports. Classes and the properties with at least one value:

- **AnnualReport**: documentId, accountingFramework, presentationCurrency, period, issuedBy, hasMetric, hasSegment, hasGoverningBody, hasHolding, hasCreditRating
- **FinancialMetric**: metricKey, metricName, reportedLabel, statement, fiscalYear, period, segmentName, belongsToSegment, value, unit, currency, scale, basis, kind, inflationAdjusted, standardConcept(+Iri), conceptMatch, dimensionAxis/Member(+Iri), aspectKey, source
- **Period** (component): fiscalYear, endDate, isPointInTime
- **SourceRef** (component): documentId, pages, sectionPath, doclingRef, quote, evidenceId, fromReport
- **Company**: name, country, shortName, ticker
- **OperatingSegment**, **GoverningBody**, **BoardMembership**, **Person**, **MeetingAttendance**, **Ownership**, **CreditRatingRecord**
- **TaxonomyElement**: qname, rdfs:label, periodType

Modules that are switched on but produce no graph nodes yet: compensation, risks, targets, legal, transactions,
shares, dividends, buybacks, audit. They need the LLM extraction step (Path A text side).

## Namespace

`https://example.org/ai-board-member/` is a placeholder (`ontology/__init__.py`, `ABM`). Changing it there
changes every IRI. Pick the final base before graphs are shared outside the team.
