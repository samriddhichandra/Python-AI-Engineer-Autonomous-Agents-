# Autonomous Document Agent

A small autonomous AI agent, exposed as a FastAPI service, that takes a
natural-language request, **plans its own task list**, **executes each
step**, and returns a polished **Microsoft Word (.docx)** document
(proposal, meeting minutes, project plan, business report, technical
design, SOP, or product spec).

Built for the *Python AI Engineer – Autonomous Agents – 60-Minute Build
Challenge*.

---

## 1. Quick Start

### Requirements
- Python 3.10+
- (Optional) a free Groq API key — the app works fully **without** one,
  in deterministic fallback mode.

### Install

```bash
cd autonomous_docx_agent
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Configure (optional — for "live" LLM mode)

```bash
cp .env.example .env
# then edit .env and paste a free key from https://console.groq.com/keys
```

If you skip this step, `GROQ_API_KEY` is empty and the agent automatically
runs in **fallback mode** — fully functional, zero cost, no signup. This
is intentional (see "Mandatory Engineering Improvement" below) and lets a
grader run the whole assignment with no external dependency at all.

### Run the API

```bash
uvicorn app.main:app --reload --port 8000
```

The API is now live at `http://127.0.0.1:8000`. Interactive Swagger docs:
`http://127.0.0.1:8000/docs`.

### Call it

```bash
curl -X POST http://127.0.0.1:8000/agent \
  -H "Content-Type: application/json" \
  -d '{"request": "Write meeting minutes for our weekly engineering sync. We discussed Q3 sprint progress and delayed the payments API launch by one week."}'
```

The JSON response includes the agent's generated TODO list, a
step-by-step execution log, any assumptions it made, and a
`download_url` for the generated `.docx`, e.g.:

```bash
curl -O http://127.0.0.1:8000/download/Meeting_Minutes_8ab8a32b.docx
```

### Run the two required test cases automatically

With the server running in one terminal, run this in another:

```bash
python tests/test_client.py
```

This sends **one standard request** and **one deliberately ambiguous /
conflicting request**, prints the agent's generated plan and execution
log for each, and saves both resulting `.docx` files into `outputs/`
(prefixed `DEMO_standard_...` and `DEMO_complex_...` — already included
in this submission for convenience, generated in fallback mode).

---

## 2. Architecture

```
                     POST /agent {"request": "..."}
                                │
                                ▼
                     ┌─────────────────────┐
                     │  Guardrail / input   │  app/main.py
                     │  validation          │
                     └──────────┬──────────┘
                                ▼
                     ┌─────────────────────┐
                     │  Planner            │  app/planner.py
                     │  - classify doc type │
                     │  - outline sections  │
                     │  - record assumptions│
                     └──────────┬──────────┘
                                ▼
                     ┌─────────────────────┐
                     │  Executor           │  app/executor.py
                     │  - runs each section │
                     │    step-by-step      │
                     │  - execution log     │
                     └──────────┬──────────┘
                                ▼
                     ┌─────────────────────┐
                     │  Docx Builder       │  app/docx_builder.py
                     │  - python-docx       │
                     │  - title page,       │
                     │    headings, tables, │
                     │    bullets, footer   │
                     └──────────┬──────────┘
                                ▼
                     JSON response + downloadable .docx

  Every LLM call (planning AND per-section writing) is routed through:
                     ┌─────────────────────┐
                     │  LLMClient           │  app/llm_client.py
                     │  - retry w/ backoff  │
                     │  - fallback to local │
                     │    deterministic     │
                     │    generator         │
                     └─────────────────────┘
```

**Modules**
- `app/main.py` — FastAPI app, request validation, orchestrates the pipeline, `/agent`, `/download/{file}`, `/health`.
- `app/schemas.py` — Pydantic contracts for the API and the internal plan (used to validate whatever the LLM returns before it's acted on).
- `app/planner.py` — turns the request into a `DocumentPlan` (document type, title, audience, assumptions, section outline) and a human-readable TODO list. Contains both the LLM-prompted planner and a keyword-driven fallback planner with five outline templates (meeting minutes, SOP, project plan, technical design, product spec, business report, and a general proposal default).
- `app/executor.py` — walks the plan section-by-section, generating content per section (LLM or fallback writer), and builds a step-by-step execution log.
- `app/docx_builder.py` — assembles the final Word document with `python-docx`: title page with assumptions and the original request, styled headings, bullet lists, tables, and a footer.
- `app/llm_client.py` — the **retry & fallback** engine described below.
- `tests/test_client.py` — end-to-end demo script with the two required test cases.

### Agent workflow (autonomous planning + execution)
1. **Understand** — the natural-language request is validated (length, basic prompt-injection guardrail) then handed to the planner.
2. **Plan** — the LLM (or fallback heuristic) decides the *document type*, *title*, *audience*, and a 5–8 section *outline*, each with a one-line goal and a rendering `kind` (paragraph / bullets / table). If the request is ambiguous or missing information, the planner is explicitly instructed to make a reasonable assumption and record it — these assumptions are returned in the API response **and** printed on the document's own title page, so the output is transparent about what it inferred.
3. **Execute** — each planned section is generated independently (its own LLM call, its own fallback path, its own log entry), so one weak section can't take down the whole run. A final "self-check" log step confirms every planned section produced non-empty content before assembly.
4. **Produce artifact** — `python-docx` renders a polished document: centered title page, colored heading styles, real Word bullet lists and tables (not literal `•`/`|` characters), and a footer.
5. **Respond** — the API returns the plan, execution log, assumptions, and a download link in one JSON payload.

---

## 3. Mandatory Engineering Improvement — Retry & Fallback Logic

**What I implemented:** every call to the LLM (both the planning call and
each per-section content-generation call) goes through `LLMClient` in
`app/llm_client.py`, which:
1. Retries transient failures (timeouts, connection errors, HTTP 429/5xx)
   up to `LLM_MAX_RETRIES` times with **exponential backoff + jitter**.
2. Does **not** waste retries on permanent errors (e.g. HTTP 400/401) —
   it fails fast to fallback instead.
3. If retries are exhausted, or no `GROQ_API_KEY` is configured at all,
   it transparently calls a **deterministic local fallback function**
   (a keyword-driven planner, or a template-based section writer) so the
   pipeline **always** completes and **always** returns a valid,
   schema-conformant document — never a bare 500 error.
4. Reports which mode was used per step (`success` vs `fallback`) in the
   execution log, and overall (`llm_mode: "live" | "fallback"`) in the
   response, so the behavior is observable, not silent.

**Why I chose this improvement:** free-tier LLM APIs are the most likely
single point of failure in this exact assignment — rate limits, key
misconfiguration, or a grading environment with no internet/API access
at all. An agent that just throws a 500 whenever the model hiccups isn't
actually "autonomous" in any meaningful sense. Retry+fallback also
directly serves the assignment's own constraint ("no API credits should
be required") — with this design the whole system is fully demonstrable
with **zero** API key, while still being production-shaped code that
would talk to a real model the moment a key is added.

**How it improves the agent:** it converts a hard dependency (the LLM)
into a soft one. Availability goes from "as reliable as one external
API" to "always returns a usable document," while accuracy/quality
degrades gracefully (from LLM-authored prose to clean template text)
instead of the whole feature disappearing.

---

## 4. The Two Required Test Cases

Both are wired into `tests/test_client.py`.

1. **Standard request** — clear and well-specified:
   > "Write meeting minutes for our weekly engineering sync. We discussed
   > the Q3 sprint progress, decided to delay the payments API launch by
   > one week due to a security review, and assigned Priya to finish the
   > retry-logic fix by Friday."

   → Agent classifies this as **Meeting Minutes**, plans 6 sections
   (Overview, Attendees, Agenda Items, Decisions, Action Items, Next
   Meeting), notes it had to assume attendees/date, and produces
   `outputs/DEMO_standard_...docx`.

2. **Complex / ambiguous request** — multi-step, missing and
   conflicting information, requires the agent to pick its own plan:
   > "We need something for the new client onboarding initiative, make
   > it look professional and exec-ready. Should probably cover timeline
   > and budget but honestly we haven't finalized the client name, the
   > budget keeps changing between finance and sales, and nobody has
   > agreed on whether this launches in 4 weeks or 8 weeks — just use
   > your best judgment and put together whatever makes sense."

   → Agent classifies this as a **Project Plan**, builds a 7-section
   outline (Overview, Objectives, Scope, Milestones & Timeline,
   Resources & Budget, Risks & Mitigations, Next Steps), and explicitly
   records the assumption it made about the missing client name (and, in
   live LLM mode, typically also flags the conflicting 4-vs-8-week
   timeline and picks one). Produces `outputs/DEMO_complex_...docx`.

Sample generated documents from both test cases are already included in
`outputs/` (produced in fallback mode, so the submission is reviewable
without any API key).

---

## 5. Debugging Insight

**Issue:** early on, the per-step execution log always reported
`"Generated via LLM"` for every section — even when running with **no**
API key at all, where every single call should have hit the fallback
path.

**Root cause:** `LLMClient` tracked fallback usage with a single
cumulative `self.used_fallback` boolean that, once flipped to `True` by
the *planning* call (which ran first and always fell back when no key is
set), stayed `True` for the rest of the object's life. The executor's
per-step check was `used_fallback_now = llm.used_fallback and not
was_fallback_before` — but `was_fallback_before` was already `True`
before the very first section ran, so `used_fallback_now` was always
`False` after that point, even though every section call was, in fact,
falling back.

**Fix:** changed `complete_text` / `complete_json` to return a tuple —
`(result, used_fallback_for_this_specific_call)` — instead of relying on
a shared mutable flag to signal what happened on the *current* call. The
cumulative `self.used_fallback` flag is kept separately, purely to
compute the overall `llm_mode` for the API response. This is a classic
lesson in why shared mutable state is a poor way to communicate the
outcome of an individual operation — the fix was to make each call
return its own explicit result instead of asking the caller to diff two
snapshots of shared state.

---

## 6. Tradeoff Discussion

**Chosen tradeoff: Autonomous Planning vs. Deterministic Workflows.**

The agent could have hard-coded a fixed pipeline ("always produce these
exact 6 sections for any request"). Instead, the planner asks the LLM
(with a rule-based fallback that mimics the same decision) to *decide*
the document type and section structure from the request itself.

- **Pro (chosen):** the same `/agent` endpoint sensibly handles wildly
  different requests — meeting minutes, a technical design doc, an SOP —
  without new code paths, and it can absorb ambiguous/conflicting
  requests by making and *disclosing* an assumption rather than
  rejecting the request outright. This is what "autonomous" actually
  buys you.
- **Con:** less predictable output shape than a deterministic template
  per document type — two runs of the exact same request in live LLM
  mode can produce slightly different section orderings or counts, which
  is harder to unit-test and harder to guarantee visually consistent
  output for. The fallback planner mitigates this somewhat (it's fully
  deterministic per document type), but the live LLM path intentionally
  keeps some flexibility.
- **Mitigation used here:** the `DocumentPlan` / `SectionPlan` Pydantic
  schema constrains *what shape* a plan can take (so downstream code
  never has to guess), even though it doesn't constrain the *content* of
  that plan. That's the balance point I chose: structural determinism,
  content autonomy.

---

## 7. API Reference

| Method | Path | Description |
|---|---|---|
| `POST` | `/agent` | Body `{"request": "..."}` → runs the full plan/execute/build pipeline, returns plan + execution log + `download_url`. |
| `GET` | `/download/{file_name}` | Streams the generated `.docx`. |
| `GET` | `/health` | Liveness probe. |
| `GET` | `/docs` | Interactive Swagger UI (auto-generated by FastAPI). |

---

## 8. Project Structure

```
autonomous_docx_agent/
├── app/
│   ├── main.py           # FastAPI app & routes
│   ├── config.py          # env-based settings
│   ├── schemas.py          # Pydantic request/response/plan models
│   ├── llm_client.py       # retry + fallback LLM wrapper (mandatory improvement)
│   ├── planner.py          # autonomous plan/TODO-list generation
│   ├── executor.py         # step-by-step execution + logging
│   └── docx_builder.py     # python-docx document assembly
├── tests/
│   └── test_client.py      # standard + complex/ambiguous test cases
├── outputs/                 # generated .docx files land here
├── requirements.txt
├── .env.example
└── README.md
```
