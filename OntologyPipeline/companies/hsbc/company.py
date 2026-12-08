"""
HSBC: statements have header rows without a colon ('Interest income' ... 'Net interest income'). A row whose label
starts with one of the words below ends the section above it, so later rows do not inherit the prefix.
The row itself keeps the prefix. (Shared statement parsing lives in table_mappers.py.)
"""
import re

from company_base import CompanyParser

SUBTOTAL_ROW = re.compile(
    r"^(total\b|net cash\b|net (increase|decrease)\b|other comprehensive income.{0,30}for the year)", re.I)


class Parser(CompanyParser):
    def closes_section(self, label: str) -> bool:
        return bool(SUBTOTAL_ROW.match(label))
