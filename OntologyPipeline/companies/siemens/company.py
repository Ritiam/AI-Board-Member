"""
Siemens: two-tier German board layout, attendance tables, subsidiary list and credit ratings.
The table readers live in governance.py and the extra verify checks in checks.py (both in this folder);
this class is the only thing the shared code talks to.
"""
from company_base import CompanyParser, load_sibling

_gov = load_sibling(__file__, "governance")
_checks = load_sibling(__file__, "checks")


class Parser(CompanyParser):
    has_governance_readers = True

    def board_members(self, table, **kw):
        return _gov.map_board_members_table(table, **kw)

    def attendance_table(self, table, **kw):
        return _gov.map_attendance_table(table, **kw)

    def holdings_tables(self, tables, **kw):
        return _gov.map_holdings_tables(tables, **kw)

    def is_rating_table(self, table):
        return _gov.is_rating_table(table)

    def rating_table(self, table, **kw):
        return _gov.map_rating_table(table, **kw)

    def checks(self, report, check, skip):
        _checks.run(report, check, skip)
