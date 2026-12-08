"""Regression check: python compare_runs.py old.annual_report.json new.annual_report.json
Compares every metric by metric_key: value, scale, unit, currency, period end date, concept. Prints differences."""
import json, sys
load = lambda p: {m["metric_key"]: m for m in json.load(open(p, encoding="utf-8"))["metrics"]}
old, new = load(sys.argv[1]), load(sys.argv[2])
print(f"old {len(old)} metrics, new {len(new)} metrics")
for k in sorted(old.keys() - new.keys()): print("ONLY OLD", k)
for k in sorted(new.keys() - old.keys()): print("ONLY NEW", k)
bad = 0
for k in sorted(old.keys() & new.keys()):
    for f in ("value", "scale", "unit", "currency", "standard_concept", "concept_match"):
        if old[k][f] != new[k][f]: bad += 1; print("DIFF", k, f, old[k][f], "->", new[k][f])
    if old[k]["period"]["end_date"] != new[k]["period"]["end_date"]:
        bad += 1; print("DIFF", k, "end_date", old[k]["period"]["end_date"], "->", new[k]["period"]["end_date"])
print("IDENTICAL" if not bad and old.keys() == new.keys() else f"{bad} field differences")
