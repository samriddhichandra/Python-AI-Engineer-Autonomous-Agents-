"""
Pydantic models: the API contract and the internal "plan" structure that
the LLM (or the fallback planner) must produce.

Keeping this schema explicit lets the executor validate the LLM's JSON
output before acting on it -- if the model hallucinates a malformed plan,
validation fails fast and the retry/fallback path kicks in instead of the
agent silently executing garbage.
"""
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class AgentRequest(BaseModel):
    request: str = Field(..., description="Natural language request from the user")

    @field_validator("request")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("request must not be empty")
        return v.strip()


class SectionPlan(BaseModel):
    heading: str
    goal: str  # short instruction describing what this section must accomplish
    kind: str = "paragraph"  # "paragraph" | "bullets" | "table"


class DocumentPlan(BaseModel):
    document_type: str
    title: str
    audience: Optional[str] = "internal stakeholders"
    assumptions: List[str] = Field(default_factory=list)
    sections: List[SectionPlan]


class TaskStep(BaseModel):
    step: int
    name: str
    status: str  # "success" | "fallback" | "failed"
    detail: str = ""


class AgentResponse(BaseModel):
    request: str
    document_type: str
    title: str
    assumptions: List[str]
    plan: List[str]              # human-readable TODO list the agent generated
    execution_log: List[TaskStep]
    llm_mode: str                # "live" | "fallback"
    file_name: str
    download_url: str
    summary: str
