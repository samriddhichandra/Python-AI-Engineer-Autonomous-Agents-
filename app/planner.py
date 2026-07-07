"""
Planner: turns a free-form natural language request into a structured,
validated DocumentPlan (document type, title, assumptions, section outline)
plus a human-readable TODO list -- this is the "autonomous planning" part
of the assignment.

Two paths produce a plan, and both are exercised depending on LLM
availability:

  1. LIVE:      ask the LLM to think through the request and return JSON.
  2. FALLBACK:  a small rule-based classifier inspects keywords in the
                request to pick a document type and instantiate one of a
                handful of hand-written outline templates. This keeps the
                service fully functional with zero external dependencies.

Ambiguous / underspecified requests are handled by explicitly asking the
model (or the fallback heuristic) to record any assumption it had to make
in `assumptions`, which are surfaced back to the user and printed inside
the generated document.
"""
from __future__ import annotations

from typing import List

from app.llm_client import LLMClient
from app.schemas import DocumentPlan, SectionPlan

PLANNER_SYSTEM_PROMPT = """You are an autonomous business-documentation planning agent.
Given a user's natural language request, decide:
  - the best-fitting business document type (e.g. proposal, meeting minutes,
    project plan, business report, technical design, SOP, product spec)
  - a concise, professional title
  - the intended audience
  - a list of section headings that make sense for that document type, each
    with a one-line "goal" describing what that section must accomplish, and
    a "kind" of either "paragraph", "bullets", or "table"
  - if the request is ambiguous, missing information, or has conflicting
    requirements, make the most reasonable professional assumption and add
    a short plain-English note to "assumptions" explaining what you assumed
    and why (e.g. missing client name, missing budget, missing deadline).

Respond with ONLY a JSON object, no prose, no markdown fences, in this exact
shape:
{
  "document_type": "string",
  "title": "string",
  "audience": "string",
  "assumptions": ["string", ...],
  "sections": [
    {"heading": "string", "goal": "string", "kind": "paragraph|bullets|table"}
  ]
}
Produce between 5 and 8 sections. Always include an Executive Summary /
Overview first and a Next Steps / Conclusion last."""


def _fallback_plan(request_text: str) -> dict:
    """
    Deterministic, keyword-driven planner used when the LLM is unavailable.
    This guarantees the /agent endpoint never fails outright.
    """
    text = request_text.lower()

    def has(*words):
        return any(w in text for w in words)

    assumptions: List[str] = []

    if has("meeting minutes", "minutes of the meeting", "mom "):
        doc_type = "Meeting Minutes"
        title = "Meeting Minutes"
        sections = [
            ("Meeting Overview", "Date, time, location/platform, and purpose of the meeting.", "paragraph"),
            ("Attendees", "List attendees and their roles.", "bullets"),
            ("Agenda Items Discussed", "Summarize each agenda item and key discussion points.", "bullets"),
            ("Decisions Made", "Record decisions reached during the meeting.", "bullets"),
            ("Action Items", "Owner, task, and due date for each action item.", "table"),
            ("Next Meeting", "Proposed date/time for the follow-up meeting.", "paragraph"),
        ]
        assumptions.append("No attendee list or date was supplied, so placeholder attendees and today's date were used.")

    elif has("sop", "standard operating procedure", "procedure for"):
        doc_type = "Standard Operating Procedure"
        title = "Standard Operating Procedure"
        sections = [
            ("Purpose", "State why this SOP exists and what it governs.", "paragraph"),
            ("Scope", "Define what is and is not covered.", "paragraph"),
            ("Roles & Responsibilities", "List roles involved and their responsibilities.", "bullets"),
            ("Procedure Steps", "Step-by-step instructions in execution order.", "bullets"),
            ("Tools & Resources", "Systems, tools, or templates required.", "bullets"),
            ("Review & Revision History", "Version, date, author, and change summary.", "table"),
        ]

    elif has("project plan", "roadmap", "timeline", "milestones"):
        doc_type = "Project Plan"
        title = "Project Plan"
        sections = [
            ("Project Overview", "Summarize the project goal and business context.", "paragraph"),
            ("Objectives", "List measurable objectives.", "bullets"),
            ("Scope", "In-scope and out-of-scope items.", "paragraph"),
            ("Milestones & Timeline", "Key milestones with target dates.", "table"),
            ("Resources & Budget", "Team, tools, and estimated budget.", "table"),
            ("Risks & Mitigations", "Key risks and how they will be mitigated.", "bullets"),
            ("Next Steps", "Immediate next actions and owners.", "bullets"),
        ]
        if not has("budget", "cost", "$", "inr", "rs."):
            assumptions.append("No budget was specified, so an estimated placeholder budget range was used.")
        if not has("deadline", "by ", "week", "month", "date"):
            assumptions.append("No timeline was specified, so a standard 8-week phased timeline was assumed.")

    elif has("technical design", "design doc", "architecture", "system design"):
        doc_type = "Technical Design Document"
        title = "Technical Design Document"
        sections = [
            ("Overview", "Problem statement and goals of the design.", "paragraph"),
            ("Requirements", "Functional and non-functional requirements.", "bullets"),
            ("Proposed Architecture", "High-level architecture and components.", "paragraph"),
            ("Data Model / Key Interfaces", "Core entities, APIs, or contracts.", "bullets"),
            ("Alternatives Considered", "Other approaches and why they were rejected.", "bullets"),
            ("Risks & Open Questions", "Known risks and unresolved questions.", "bullets"),
            ("Rollout Plan", "Phased rollout and rollback strategy.", "paragraph"),
        ]

    elif has("product spec", "product specification", "prd", "feature spec"):
        doc_type = "Product Specification"
        title = "Product Specification"
        sections = [
            ("Overview", "Problem, target user, and goal of the feature.", "paragraph"),
            ("User Stories", "Key user stories in 'As a ... I want ... so that ...' form.", "bullets"),
            ("Functional Requirements", "What the product/feature must do.", "bullets"),
            ("Non-Functional Requirements", "Performance, security, scalability constraints.", "bullets"),
            ("Success Metrics", "How success will be measured.", "table"),
            ("Out of Scope", "Explicitly excluded items.", "bullets"),
            ("Next Steps", "Immediate next actions.", "bullets"),
        ]

    elif has("business report", "quarterly report", "performance report", "status report"):
        doc_type = "Business Report"
        title = "Business Report"
        sections = [
            ("Executive Summary", "High-level summary of findings and recommendations.", "paragraph"),
            ("Background", "Context for why this report was produced.", "paragraph"),
            ("Key Findings", "Main data points and insights.", "bullets"),
            ("Performance Metrics", "Quantitative results.", "table"),
            ("Risks & Challenges", "Issues identified during the period.", "bullets"),
            ("Recommendations", "Recommended actions going forward.", "bullets"),
            ("Conclusion", "Summary and next steps.", "paragraph"),
        ]

    else:
        # Default to a business proposal -- the most common ambiguous case.
        doc_type = "Business Proposal"
        title = "Business Proposal"
        sections = [
            ("Executive Summary", "One-paragraph summary of the proposal.", "paragraph"),
            ("Problem Statement", "The problem or opportunity being addressed.", "paragraph"),
            ("Proposed Solution", "Description of the proposed approach.", "paragraph"),
            ("Scope of Work", "What is included in this engagement.", "bullets"),
            ("Timeline", "Key phases and estimated dates.", "table"),
            ("Budget", "Estimated cost breakdown.", "table"),
            ("Next Steps", "What happens if the proposal is accepted.", "bullets"),
        ]
        assumptions.append(
            "The request did not clearly map to a specific document type, so a general "
            "Business Proposal format was assumed as the most broadly useful structure."
        )

    if not any("client" in a.lower() for a in assumptions) and has("client") and not has("acme", "inc", "ltd", "corp"):
        assumptions.append("No specific client name was given, so a placeholder client name ('the Client') was used.")

    return {
        "document_type": doc_type,
        "title": title,
        "audience": "internal and external stakeholders",
        "assumptions": assumptions,
        "sections": [{"heading": h, "goal": g, "kind": k} for h, g, k in sections],
    }


def build_plan(request_text: str, llm: LLMClient) -> tuple[DocumentPlan, bool]:
    """Returns (plan, used_fallback_for_planning_step)."""
    raw, used_fallback = llm.complete_json(
        system_prompt=PLANNER_SYSTEM_PROMPT,
        user_prompt=f"User request:\n\"\"\"{request_text}\"\"\"",
        fallback_fn=lambda: _fallback_plan(request_text),
    )
    try:
        sections = [SectionPlan(**s) for s in raw["sections"]]
        plan = DocumentPlan(
            document_type=raw["document_type"],
            title=raw["title"],
            audience=raw.get("audience", "internal stakeholders"),
            assumptions=raw.get("assumptions", []),
            sections=sections,
        )
    except Exception:
        # Model returned JSON that doesn't match our schema -- degrade to
        # the deterministic fallback rather than propagate a 500 error.
        raw = _fallback_plan(request_text)
        used_fallback = True
        llm.used_fallback = True
        sections = [SectionPlan(**s) for s in raw["sections"]]
        plan = DocumentPlan(
            document_type=raw["document_type"],
            title=raw["title"],
            audience=raw["audience"],
            assumptions=raw["assumptions"],
            sections=sections,
        )
    return plan, used_fallback


def plan_to_todo_list(plan: DocumentPlan) -> List[str]:
    """Human-readable TODO list the agent generated for itself (shown in API response)."""
    todo = [
        f"Classify request -> document type: {plan.document_type}",
        f"Define title and audience: '{plan.title}' for {plan.audience}",
    ]
    if plan.assumptions:
        todo.append(f"Resolve ambiguity by recording {len(plan.assumptions)} assumption(s)")
    for s in plan.sections:
        todo.append(f"Draft section: {s.heading}")
    todo.append("Assemble sections into a formatted .docx document")
    todo.append("Run self-check on generated document before returning response")
    return todo
