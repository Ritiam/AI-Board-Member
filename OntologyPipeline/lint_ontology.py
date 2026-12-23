"""
Optional: check the ontology with docling-graph's template linter (pip install docling-graph).
Run after every ontology change:   python lint_ontology.py
"""
from collections import Counter

import ontology
from docling_graph.templategen.reverse import spec_from_template

print(ontology.summary(), "\n")
_, report = spec_from_template(ontology.AnnualReport)
problems = [e for e in report.entries if e.severity != "info"]
print(Counter(e.severity for e in report.entries))
for e in problems:
    print(f"{e.severity.upper():5} {e.rule_id} {e.model}.{e.field or ''}: {e.message}")
print("OK: no warnings or errors" if not problems else f"{len(problems)} problem(s) to fix")
