"""
Demonstration / test script for the two required test inputs:

  1. STANDARD request  -- clear, well-specified business request.
  2. COMPLEX request   -- ambiguous, multi-step, with missing/conflicting
                           information, forcing the agent to make its own
                           reasonable assumptions.

Run the API first (see README), then:
    python tests/test_client.py
"""
import json
import os
import sys

import requests

BASE_URL = os.getenv("AGENT_BASE_URL", "http://127.0.0.1:8000")

TEST_CASES = {
    "standard": (
        "Write meeting minutes for our weekly engineering sync. We discussed the "
        "Q3 sprint progress, decided to delay the payments API launch by one week "
        "due to a security review, and assigned Priya to finish the retry-logic "
        "fix by Friday."
    ),
    "complex": (
        "We need something for the new client onboarding initiative, make it look "
        "professional and exec-ready. Should probably cover timeline and budget "
        "but honestly we haven't finalized the client name, the budget keeps "
        "changing between finance and sales, and nobody has agreed on whether "
        "this launches in 4 weeks or 8 weeks -- just use your best judgment and "
        "put together whatever makes sense."
    ),
}


def run_case(name: str, request_text: str) -> None:
    print(f"\n{'=' * 70}\nTEST CASE: {name.upper()}\nREQUEST: {request_text}\n{'=' * 70}")
    resp = requests.post(f"{BASE_URL}/agent", json={"request": request_text}, timeout=60)
    resp.raise_for_status()
    data = resp.json()

    print(f"\nDocument type : {data['document_type']}")
    print(f"Title         : {data['title']}")
    print(f"LLM mode      : {data['llm_mode']}")
    print(f"Summary       : {data['summary']}")

    if data["assumptions"]:
        print("\nAssumptions made by the agent:")
        for a in data["assumptions"]:
            print(f"  - {a}")

    print("\nAgent-generated TODO / plan:")
    for i, step in enumerate(data["plan"], 1):
        print(f"  {i}. {step}")

    print("\nExecution log:")
    for step in data["execution_log"]:
        print(f"  [{step['status'].upper():8}] step {step['step']}: {step['name']} -- {step['detail']}")

    # Download the generated document next to this script for inspection.
    file_resp = requests.get(f"{BASE_URL}{data['download_url']}", timeout=30)
    out_path = os.path.join(os.path.dirname(__file__), "..", "outputs", f"DEMO_{name}_{data['file_name']}")
    out_path = os.path.abspath(out_path)
    with open(out_path, "wb") as f:
        f.write(file_resp.content)
    print(f"\nSaved document to: {out_path}")


if __name__ == "__main__":
    try:
        requests.get(f"{BASE_URL}/health", timeout=5).raise_for_status()
    except Exception as exc:
        print(f"Could not reach API at {BASE_URL}. Is it running? ({exc})")
        sys.exit(1)

    for name, text in TEST_CASES.items():
        run_case(name, text)

    print("\nAll test cases completed.")
