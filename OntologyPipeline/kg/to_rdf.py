"""
Annual report JSON  ->  RDF knowledge graph (TriG), one named graph per report.

    python kg/to_rdf.py results/*.annual_report.json --out kg/out

Writes:
    kg/out/ontology.ttl        classes, FIBO alignment, IFRS / US-GAAP concept namespaces
    kg/out/<document_id>.trig  the report's facts in the named graph <data/graph/<document_id>>

The converter knows nothing about specific classes. It reads the ontology package:
    graph_id_fields   -> the node is an entity with a global IRI   (Company, Person, ...)
    report_scoped     -> entity IRI is made per report             (FinancialMetric: restatements, v0.7)
    is_entity=False   -> the node is a component of its parent     (Period, SourceRef, MonetaryValue, ...)
    edge_label        -> the predicate name for that field         (ISSUED_BY -> abm:issuedBy)
    FIBO_ALIGNMENT    -> extra rdf:type to the FIBO class          ('equivalent' and 'specializes')
So switching a module off in ontology/config.py, or adding one, needs no change here.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel
from rdflib import Dataset, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ontology  # noqa: E402
from ontology import ABM, FIBO, FIBO_ALIGNMENT, AnnualReport  # noqa: E402

# ------------------------------------------------------------------ namespaces
ABMO = Namespace(ABM)                                                 # classes and properties
DATA = Namespace(ABM.replace("/ontology/", "/data/"))                 # instances (replace with team URL)
GRAPH = Namespace(str(DATA) + "graph/")
FIBO_NS = Namespace(FIBO)

# XBRL elements are QNames ('ifrs-full:Revenue'), not IRIs. Our convention: <taxonomy namespace>#<local name>.
# The namespace strings are the taxonomies' own target namespaces; check them when the taxonomy year changes.
CONCEPT_NAMESPACES = {
    "ifrs-full": "https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full#",
    "us-gaap": "http://fasb.org/us-gaap/2024#",
    "srt": "http://fasb.org/srt/2024#",               # SEC reporting taxonomy: ProductOrServiceAxis (v0.7)
}
QNAME_FIELDS = ("standard_concept", "dimension_axis", "dimension_member")   # also written as <field>Iri
IFRS_CATALOGUE = Path(__file__).resolve().parent.parent / "concept_maps" / "ifrs_2024_concepts.csv"

PREFIXES = {"abm": ABMO, "data": DATA, "fibo": FIBO_NS, "owl": OWL, "xsd": XSD,
            **{p: Namespace(ns) for p, ns in CONCEPT_NAMESPACES.items()}}


# ------------------------------------------------------------------ naming
def camel(name: str) -> str:
    """ISSUED_BY -> issuedBy, fiscal_year -> fiscalYear."""
    parts = name.lower().split("_")
    return parts[0] + "".join(p.capitalize() for p in parts[1:])


def slug(text: str) -> str:
    """Readable IRI segment: 'Siemens / Digital Industries' -> 'Siemens_Digital_Industries'."""
    return re.sub(r"[^\w.-]+", "_", text, flags=re.UNICODE).strip("_") or "_"


def is_entity(model: type[BaseModel]) -> bool:
    cfg = model.model_config
    return bool(cfg.get("graph_id_fields")) and cfg.get("is_entity", True)


def concept_iri(qname: str) -> Optional[URIRef]:
    prefix, _, local = qname.partition(":")
    ns = CONCEPT_NAMESPACES.get(prefix)
    return URIRef(ns + local) if ns and local else None


class IriRegistry:
    """Entity IRIs are global (the same Company in two reports is one node). Slugging could in
    theory map two different identities to one IRI; this guard turns that into an error."""

    def __init__(self) -> None:
        self.keys: dict[URIRef, str] = {}

    def entity(self, obj: BaseModel, report_id: Optional[str] = None) -> URIRef:
        cls = type(obj).__name__
        key = " | ".join(str(getattr(obj, f)) for f in obj.model_config["graph_id_fields"])
        if obj.model_config.get("report_scoped") and report_id:
            key = f"{report_id} | {key}"
            iri = DATA[f"{cls}/{slug(report_id)}/{slug(key.split(' | ', 1)[1])}"]
        else:
            iri = DATA[f"{cls}/{slug(key)}"]
        known = self.keys.setdefault(iri, key)
        if known != key:
            raise ValueError(f"IRI collision for {cls}: {known!r} and {key!r} both map to {iri}")
        return iri


# ------------------------------------------------------------------ literals
def to_literal(value) -> Literal:
    if isinstance(value, Enum):
        return Literal(value.value)
    if isinstance(value, bool):                       # before int: bool is a subclass of int
        return Literal(value, datatype=XSD.boolean)
    if isinstance(value, int):
        return Literal(value, datatype=XSD.integer)
    if isinstance(value, float):                      # decimal, not double: 18377.0 stays exact
        return Literal(Decimal(repr(value)), datatype=XSD.decimal)
    if isinstance(value, date):
        return Literal(value, datatype=XSD.date)
    return Literal(str(value))


# ------------------------------------------------------------------ conversion
class Converter:
    def __init__(self) -> None:
        self.iris = IriRegistry()
        self.classes_seen: set[str] = set()
        self.concepts_seen: set[str] = set()
        self.report_id: Optional[str] = None

    def convert(self, report: BaseModel, g: Graph) -> URIRef:
        root = self.iris.entity(report)
        self.report_id = getattr(report, "document_id", None)
        self._node(report, root, g, report_iri=root)
        return root

    def _node(self, obj: BaseModel, iri: URIRef, g: Graph, report_iri: URIRef) -> None:
        cls = type(obj).__name__
        self.classes_seen.add(cls)
        g.add((iri, RDF.type, ABMO[cls]))
        target, relation = FIBO_ALIGNMENT.get(cls, (None, None))
        if target and relation in ("equivalent", "specializes"):
            g.add((iri, RDF.type, URIRef(target)))      # materialized so FIBO queries need no reasoner

        for name, info in type(obj).model_fields.items():
            value = getattr(obj, name)
            if value is None or value == []:
                continue
            extra = info.json_schema_extra if isinstance(info.json_schema_extra, dict) else {}
            pred = ABMO[camel(extra.get("edge_label", name))]
            if name.endswith("_path") and isinstance(value, list):
                # an RDF list of values is an unordered set; a heading path must keep its order
                g.add((iri, pred, Literal(" > ".join(map(str, value)))))
                continue
            many = isinstance(value, list)
            for i, item in enumerate(value if many else [value]):
                if isinstance(item, BaseModel):
                    child = (self.iris.entity(item, self.report_id) if is_entity(type(item))
                             else URIRef(f"{iri}/{name}" + (f"/{i}" if many else "")))
                    g.add((iri, pred, child))
                    field_align = FIBO_ALIGNMENT.get(f"{cls}.{name}")
                    if field_align and field_align[1] in ("equivalent", "specializes"):
                        g.add((child, RDF.type, URIRef(field_align[0])))
                    self._node(item, child, g, report_iri)
                else:
                    g.add((iri, pred, to_literal(item)))

        # two additions that are not plain field copies
        if cls == "SourceRef":
            # join key shared with Path B chunks: <document>/p<first page>/<docling ref>
            first_page = f"p{obj.pages[0]}" if obj.pages else "p?"
            g.add((iri, ABMO.evidenceId, Literal(f"{obj.document_id}/{first_page}/{obj.docling_ref or '-'}")))
            g.add((iri, ABMO.fromReport, report_iri))
        if cls == "FinancialMetric" and obj.standard_concept:
            # v0.7 - XBRL-style aspect key: the fact's identity independent of how the company labels it.
            # element | member | segment | basis | kind | period end | I(nstant)/D(uration).
            # Two figures with the same aspect key are the same fact: in one report they must agree (SHACL), across
            # reports a different value is a restatement (kg/queries/restatements.rq). A single literal keeps those
            # joins fast; a pattern-by-pattern self-join of all figures is too slow in rdflib/pySHACL.
            p = obj.period
            g.add((iri, ABMO.aspectKey, Literal("|".join([
                obj.standard_concept, obj.dimension_member or "", obj.segment_name, obj.basis.value, obj.kind.value,
                p.end_date.isoformat() if p.end_date else "", "I" if p.is_point_in_time else "D"]))))
        for field in QNAME_FIELDS:
            qname = getattr(obj, field, None)
            if isinstance(qname, str) and (c_iri := concept_iri(qname)):
                g.add((iri, ABMO[camel(field) + "Iri"], c_iri))
                self.concepts_seen.add(qname)

    def ontology_graph(self) -> Graph:
        """Class declarations and FIBO alignment, written once to ontology.ttl."""
        g = Graph()
        for p, ns in PREFIXES.items():
            g.bind(p, ns)
        for cls in sorted(self.classes_seen):
            c = ABMO[cls]
            g.add((c, RDF.type, OWL.Class))
            model = getattr(ontology, cls, None)
            if model is not None and model.__doc__:
                g.add((c, RDFS.comment, Literal(" ".join(model.__doc__.split()))))
            target, relation = FIBO_ALIGNMENT.get(cls, (None, None))
            if relation == "equivalent":
                g.add((c, OWL.equivalentClass, URIRef(target)))
            elif relation == "specializes":
                g.add((c, RDFS.subClassOf, URIRef(target)))
        # v0.7 - the taxonomy elements the graph uses, with their period type (instant / duration) from the IFRS
        # catalogue, so SHACL can check that a stock has an instant period (kg/shapes.ttl PeriodTypeShape).
        # US-GAAP / SRT elements get a label-less node: we only have a sample list of their names, not periods.
        import csv
        ifrs = {}
        if IFRS_CATALOGUE.exists():
            with open(IFRS_CATALOGUE, encoding="utf-8") as f:
                ifrs = {r["concept"]: r for r in csv.DictReader(f)}
        g.add((ABMO.TaxonomyElement, RDF.type, OWL.Class))
        for qname in sorted(self.concepts_seen):
            c = concept_iri(qname)
            g.add((c, RDF.type, ABMO.TaxonomyElement))
            g.add((c, ABMO.qname, Literal(qname)))
            row = ifrs.get(qname)
            if row:
                g.add((c, RDFS.label, Literal(row["label"], lang="en")))
                if row.get("period") in ("instant", "duration"):
                    g.add((c, ABMO.periodType, Literal(row["period"])))
        return g


def convert_files(paths: list[Path], out_dir: Path) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    conv = Converter()
    stats = []
    for path in paths:
        report = AnnualReport.model_validate(json.loads(path.read_text(encoding="utf-8")))
        ds = Dataset()
        for p, ns in PREFIXES.items():
            ds.bind(p, ns)
        g = ds.graph(GRAPH[slug(report.document_id)])
        conv.convert(report, g)
        target = out_dir / f"{report.document_id}.trig"
        ds.serialize(destination=str(target), format="trig")
        n_metric_nodes = len(set(g.subjects(RDF.type, ABMO.FinancialMetric)))
        stats.append({"document": report.document_id, "triples": len(g), "file": target.name,
                      "metrics_json": len(getattr(report, "metrics", [])), "metric_nodes": n_metric_nodes})
    conv.ontology_graph().serialize(destination=str(out_dir / "ontology.ttl"), format="turtle")
    return stats


def load_dataset(out_dir: Path) -> Dataset:
    """Load every report graph plus the ontology into one Dataset (default graph = ontology)."""
    ds = Dataset(default_union=True)
    ds.parse(out_dir / "ontology.ttl", format="turtle")
    for f in sorted(out_dir.glob("*.trig")):
        ds.parse(f, format="trig")
    return ds


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("reports", nargs="+", type=Path, help="*.annual_report.json files")
    ap.add_argument("--out", type=Path, default=Path("kg/out"))
    args = ap.parse_args()
    stats = convert_files(args.reports, args.out)
    for s in stats:
        note = ""
        if s["metric_nodes"] != s["metrics_json"]:
            note = f"  <- {s['metrics_json'] - s['metric_nodes']} metric(s) share an identity key and were merged"
        print(f"{s['document']:20} {s['triples']:6} triples  {s['metric_nodes']:4}/{s['metrics_json']:<4} metrics  "
              f"-> {args.out / s['file']}{note}")
    print(f"ontology            -> {args.out / 'ontology.ttl'}")


if __name__ == "__main__":
    main()
