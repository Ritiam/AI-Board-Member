# Evidence-ID contract (Path A ↔ Path B), v0.7

Path A (this pipeline) turns tables into graph facts. Path B (retrieval) turns text and tables into chunks.
An answer is only checkable if a fact and the passage it came from can be joined. Both paths therefore write
the same identifier for the same piece of the PDF.

## Format

```
<document_id>/p<page>/<docling_ref>
```

| Part | Rule | Example |
|---|---|---|
| `document_id` | The Docling document name = PDF file stem, `<EXCHANGE>_<TICKER>_<FISCAL YEAR>`. Never the display title. | `NYSE_HSBC_2025` |
| `p<page>` | 1-based PDF page number (Docling `prov.page_no`), **not** the printed page label. For an element spanning pages: the **first** page. | `p270` |
| `docling_ref` | The element's Docling `self_ref`, verbatim (with `#/`). Tables `#/tables/<i>`, text `#/texts/<i>`. | `#/tables/0` |

Full examples: `NYSE_HSBC_2025/p270/#/tables/0`, `NYSE_SI_2025/p43/#/texts/512`.
When the Docling ref is unknown, the third part is `-` (`NASDAQ_AAPL_2025/p32/-`); such IDs join on the page only.

## Obligations

**Path A** (done, `kg/to_rdf.py`): every `abm:SourceRef` has exactly one `abm:evidenceId`. SHACL checks that
the ID starts with the source's `documentId` (`kg/shapes.ttl`, SourceRef shape).

**Path B** (to do on that side):
1. Store the evidence ID of every chunk as metadata (`evidence_id`), built from the same Docling JSON the chunk
   came from. A chunk that merges several Docling elements stores one ID per element (`evidence_ids: [...]`).
2. A chunk that is a table, or contains one, uses the table's `#/tables/<i>` ref, not the ref of a caption.
3. Do not re-number pages after splitting or OCR; use Docling's `page_no`.
4. If the PDF is re-parsed with another Docling version, refs may change: re-index both paths from the same run.
   The Docling version is part of the run (record it next to the index).

## Joins it enables

- Chunk → facts: `kg/queries/evidence_lookup.rq` (exact ID, or a `<doc>/p<page>/` prefix for page-level joins).
- Fact → chunk: read `abm:source/abm:evidenceId` of any `abm:FinancialMetric` and look it up in the vector store.
- Prefix match `<doc>/p<page>/` is the fallback when one side has a ref and the other does not.

## Open questions for Path B

- Does the chunker keep Docling refs, or only page numbers? If only pages, page-level joins work today;
  exact joins need the refs.
- Chunks spanning two pages: first page (this contract) or a list of pages?
