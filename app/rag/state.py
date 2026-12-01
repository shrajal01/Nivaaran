from typing import List, Literal, Optional
from typing_extensions import TypedDict
from pydantic import BaseModel, Field, field_validator
from langchain_core.documents import Document


class RouteDecision(BaseModel):
    route: Literal["kb", "ticket", "direct"] = Field(
        description="kb for IT/support questions; ticket if user explicitly asks to raise/create an IT ticket; direct for greetings/simple chat"
    )


class EvidenceGrade(BaseModel):
    grade: Literal["good", "weak"] = Field(description="Whether evidence is sufficient to answer")


class TicketDraft(BaseModel):
    title: str = Field(description="Concise IT issue summary title")
    category: str = Field(
        default="General IT",
        description="Must be one of: Network/VPN, Access/Identity, Hardware, Software, Security, General IT",
    )
    priority: str = Field(
        default="P3",
        description="Must be one of: P1, P2, P3, P4",
    )
    description: str = Field(description="Detailed issue context and troubleshooting already attempted")

    @field_validator("category", mode="before")
    @classmethod
    def normalize_category(cls, v: str) -> str:
        val = str(v or "").lower()
        if "vpn" in val or "network" in val:
            return "Network/VPN"
        if "access" in val or "password" in val or "mfa" in val or "login" in val:
            return "Access/Identity"
        if "hardware" in val or "laptop" in val or "device" in val:
            return "Hardware"
        if "soft" in val or "outlook" in val or "app" in val or "teams" in val:
            return "Software"
        if "sec" in val or "phish" in val or "stolen" in val:
            return "Security"
        return "General IT"

    @field_validator("priority", mode="before")
    @classmethod
    def normalize_priority(cls, v: str) -> str:
        val = str(v or "").upper().strip()
        for p in ("P1", "P2", "P3", "P4"):
            if p in val:
                return p
        return "P3"


class AgentState(TypedDict):
    question: str
    history: List[dict]
    current_query: str
    kb_docs: List[Document]
    web_results: str
    kb_grade: str
    web_grade: str
    answer: str
    source_used: str
    retry_count: int
    trace: List[str]
    citations: List[dict]
    ticket: Optional[dict]