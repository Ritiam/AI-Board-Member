"""
MODULE governance: boards, committees, who sits where, attendance.
Answers: board composition & independence, committee chairs, joiners/leavers, attendance, interlocks.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .base import ModuleSpec, ReportField
from .core import FIBO, Person, SourceRef, edge


class BodyType(str, Enum):
    UNITARY_BOARD = "unitary_board"          # Anglo-American board of directors (Apple, HSBC)
    MANAGEMENT_BOARD = "management_board"    # German Vorstand (Siemens "Managing Board")
    SUPERVISORY_BOARD = "supervisory_board"  # German Aufsichtsrat
    BOARD_COMMITTEE = "board_committee"      # audit, nomination, compensation, ...


class BoardRole(str, Enum):
    CHAIR = "chair"
    DEPUTY_CHAIR = "deputy_chair"
    CEO = "ceo"                  # FIBO ChiefExecutiveOfficer
    CFO = "cfo"                  # FIBO ChiefFinancialOfficer
    EXECUTIVE_MEMBER = "executive_member"          # FIBO ExecutiveBoardMember
    NON_EXECUTIVE_MEMBER = "non_executive_member"  # FIBO NonExecutiveBoardMember
    MEMBER = "member"


class Representation(str, Enum):
    """German co-determination: half of a Supervisory Board represents employees."""
    SHAREHOLDER = "shareholder_representative"
    EMPLOYEE = "employee_representative"
    NOT_APPLICABLE = "not_applicable"


class MeetingAttendance(BaseModel):
    """Meetings attended out of meetings held, per board or committee."""
    model_config = ConfigDict(is_entity=False)

    body_name: str = Field(description="Plenary board or committee name")
    attended: int
    held: int


class BoardMembership(BaseModel):
    """FIBO BoardMembership: the situation linking one person to one governing body."""
    model_config = ConfigDict(graph_id_fields=["body_key", "person_name"])

    body_key: str = Field(
        description="'<company short name> / <body name>'",
        examples=["Siemens / Supervisory Board", "Siemens / Audit Committee", "Apple / Board of Directors"],
    )
    person_name: str = Field(examples=["Roland Busch", "Jim Hagemann Snabe"])
    member: Person = edge("IS_HELD_BY", description="The person holding this seat")
    roles: List[BoardRole] = Field(default_factory=list)
    position_title: Optional[str] = Field(None, description="Title as written", examples=["President and CEO"])
    representation: Optional[Representation] = Field(None, description="None = not stated / unknown")
    is_independent: Optional[bool] = None
    first_appointed: Optional[date] = None
    term_expires: Optional[str] = Field(None, description="Date or year as written")
    left_on: Optional[date] = Field(None, description="Set if the person left during the period")
    attendance: List[MeetingAttendance] = Field(default_factory=list)
    source: Optional[SourceRef] = None


class GoverningBody(BaseModel):
    """FIBO BoardOfDirectors, specialised by body_type to cover two-tier boards and committees."""
    model_config = ConfigDict(graph_id_fields=["body_key"])

    body_key: str = Field(
        description="'<company short name> / <body name>'",
        examples=["Siemens / Managing Board", "Siemens / Supervisory Board", "HSBC / Audit Committee"],
    )
    company_name: str
    name: str = Field(examples=["Supervisory Board", "Audit Committee"])
    body_type: BodyType
    parent_body_name: Optional[str] = Field(None, description="For committees: the board they belong to")
    meetings_held: Optional[int] = None
    memberships: List[BoardMembership] = edge("HAS_MEMBERSHIP", default_factory=list)
    source: Optional[SourceRef] = None


EXEC = FIBO + "BE/OwnershipAndControl/Executives/"
MODULE = ModuleSpec(
    name="governance",
    description="Boards, committees, memberships, attendance",
    report_fields=[ReportField("governing_bodies", List[GoverningBody], "HAS_GOVERNING_BODY")],
    routes=[(r"managing board|supervisory board|board of directors|committee|corporate governance|"
             r"directors'? report", ["GoverningBody", "BoardMembership", "Person"])],
    part_routes={
        "supervisory_board_report": ["GoverningBody", "BoardMembership", "Person"],
        "corporate_governance_statement": ["GoverningBody", "BoardMembership", "Person"],
    },
    alignment={
        "GoverningBody": (EXEC + "BoardOfDirectors", "specializes"),
        "BoardMembership": (EXEC + "BoardMembership", "equivalent"),
        "BoardRole.ceo": (EXEC + "ChiefExecutiveOfficer", "equivalent"),
        "BoardRole.cfo": (EXEC + "ChiefFinancialOfficer", "equivalent"),
        "BoardRole.executive_member": (EXEC + "ExecutiveBoardMember", "equivalent"),
        "BoardRole.non_executive_member": (EXEC + "NonExecutiveBoardMember", "equivalent"),
    },
)
