"""
Siemens-specific checks, called by verify.py after the shared financial checks:
credit ratings at fiscal year end, and the German two-tier board rules (CEO, parity, chair, attendance).
"""
from collections import Counter


def run(r, check, skip):
    if "credit_ratings" in r and not r["credit_ratings"]:
        skip("credit ratings", "no rating table extracted")
    elif "credit_ratings" in r:
        fy_end = r["period"]["end_date"]
        at_fy = [x for x in r["credit_ratings"] if x["as_of"] == fy_end]
        agencies = {x["agency_name"] for x in at_fy}
        both_terms = all({x["term"] for x in at_fy if x["agency_name"] == a} == {"long-term", "short-term"} for a in agencies)
        check("credit ratings at fiscal year end, long- and short-term per agency", bool(at_fy) and both_terms,
              ", ".join(f"{x['agency_name'].split()[0]} {x['term'][:5]} {x['rating']}" for x in at_fy))

    if "governing_bodies" not in r:
        print("skip governance checks (module 'governance' is off)")
    else:
        by_type = {b["body_type"]: b for b in r["governing_bodies"]}
        mb, sb = by_type.get("management_board"), by_type.get("supervisory_board")
        if mb:
            ceos = [m["person_name"] for m in mb["memberships"] if "ceo" in m["roles"]]
            check("exactly one CEO on the Managing Board", len(ceos) == 1, ", ".join(ceos))
            check("every Managing Board member has date of birth", all(m["member"]["date_of_birth"] for m in mb["memberships"]))
        if sb:
            current = [m for m in sb["memberships"] if not m["left_on"]]
            rep = Counter(m["representation"] for m in current)
            # German Codetermination Act: supervisory board of a >20k-employee company is 50% employee representatives
            check("Supervisory Board parity (half employee representatives)",
                  rep["employee_representative"] * 2 == len(current), f"{dict(rep)} of {len(current)}")
            chairs = [m["person_name"] for m in current if "chair" in m["roles"]]
            check("exactly one Supervisory Board chair", len(chairs) == 1, ", ".join(chairs))
            check("every current member has plenary attendance",
                  all(any("supervisory board" in a["body_name"].lower() for a in m["attendance"]) for m in current))
        committees = [b for b in r["governing_bodies"] if b["body_type"] == "board_committee"]
        if not r["governing_bodies"]:
            skip("board checks", "no board tables mapped (mappers are Siemens two-tier layout only)")
        else:
            check("committees found", len(committees) > 0, ", ".join(f"{b['name']}({len(b['memberships'])})" for b in committees))
