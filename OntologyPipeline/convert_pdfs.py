"""PDF -> Docling JSON + Markdown + one CSV per table (run on your machine; needs `pip install docling`).

    python convert_pdfs.py                -> for every inputs/*.pdf without a .json next to it (skips existing)
    from convert_pdfs import convert_pdf  -> convert_pdf(pdf_path, out_dir)  (used by pipeline.py)

Writes, for a PDF called NYSE_SI_2025.pdf:
    NYSE_SI_2025.json          Docling document (what map_report.py reads)
    NYSE_SI_2025.md            the same document as Markdown
    NYSE_SI_2025_tables/       table_0001.csv, table_0002.csv, ... one file per table

OCR is OFF: these are digital PDFs with a text layer, so OCR only slows conversion and can add noise
from images. Table-structure recognition stays on.
"""
import json
from pathlib import Path

_converter = None


def device_label() -> str:
    """What Docling will run on, for the progress message. Without a CUDA build of PyTorch it silently uses the CPU."""
    try:
        import torch
        if torch.cuda.is_available():
            return f"GPU: {torch.cuda.get_device_name(0)}"
        if str(torch.__version__).endswith("+cpu") or not torch.version.cuda:
            return "CPU only: this PyTorch has no CUDA support (see README: GPU)"
        return "CPU (CUDA not available)"
    except ImportError:
        return "CPU"


def _get_converter():
    global _converter
    if _converter is None:
        from docling.datamodel.base_models import InputFormat
        try:
            from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        except ImportError:                      # older docling versions
            from docling.datamodel.pipeline_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
        opts = PdfPipelineOptions()
        opts.do_ocr = False
        opts.do_table_structure = True
        opts.accelerator_options = AcceleratorOptions(device=AcceleratorDevice.AUTO)    # CUDA if PyTorch can use it
        _converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    return _converter


def convert_pdf(pdf: Path, out_dir: Path) -> Path:
    """Convert one PDF; returns the path of the .json. Everything is written into out_dir."""
    pdf, out_dir = Path(pdf), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = _get_converter().convert(str(pdf)).document
    data = doc.export_to_dict()
    data["name"] = pdf.stem          # map_report finds the company from this name
    json_path = out_dir / f"{pdf.stem}.json"
    json_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    write_side_files(doc, pdf.stem, out_dir)
    return json_path


def write_side_files(doc, stem: str, out_dir: Path) -> None:
    """<stem>.md and <stem>_tables/table_0001.csv ... from a Docling document."""
    (out_dir / f"{stem}.md").write_text(doc.export_to_markdown(), encoding="utf-8")
    tables_dir = out_dir / f"{stem}_tables"
    tables_dir.mkdir(exist_ok=True)
    for i, table in enumerate(doc.tables, 1):
        try:
            df = table.export_to_dataframe(doc)
        except TypeError:             # older docling versions take no argument
            df = table.export_to_dataframe()
        df.to_csv(tables_dir / f"table_{i:04d}.csv", index=False)


def side_files_from_json(json_path: Path, out_dir: Path) -> None:
    """Rebuild the .md and _tables/ of an earlier conversion from its saved Docling JSON (seconds, no PDF needed).
    Used when a re-parse reuses the Docling file that is already in Drive."""
    from docling_core.types.doc import DoclingDocument
    json_path = Path(json_path)
    write_side_files(DoclingDocument.load_from_json(json_path), json_path.stem, Path(out_dir))


if __name__ == "__main__":
    for pdf in sorted(Path("inputs").glob("*.pdf")):
        if pdf.with_suffix(".json").exists():
            print("skip", pdf)
            continue
        print("converting", pdf, "...", flush=True)
        print("  ->", convert_pdf(pdf, pdf.parent))
