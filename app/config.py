"""
Central configuration for the autonomous agent.

All values are read from environment variables so the service can be
reconfigured without touching code (12-factor style). Sensible defaults
are provided so the app runs out-of-the-box in fully offline / fallback
mode with zero API keys.
"""
import os
from dotenv import load_dotenv

load_dotenv()  # loads .env if present, no-op otherwise


class Settings:
    # --- LLM provider settings -------------------------------------------------
    # Groq offers a generous free tier and an OpenAI-compatible /chat/completions
    # endpoint, so it is used as the primary provider. If GROQ_API_KEY is not
    # set (or the call fails after retries), the agent automatically falls back
    # to a deterministic local planner/writer -- see app/llm_client.py.
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
    GROQ_BASE_URL: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1/chat/completions")

    # --- Retry & fallback (the mandatory engineering improvement) --------------
    LLM_MAX_RETRIES: int = int(os.getenv("LLM_MAX_RETRIES", "3"))
    LLM_BACKOFF_BASE_SECONDS: float = float(os.getenv("LLM_BACKOFF_BASE_SECONDS", "0.75"))
    LLM_TIMEOUT_SECONDS: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "20"))

    # --- Request guardrails ------------------------------------------------
    MIN_REQUEST_LENGTH: int = 6
    MAX_REQUEST_LENGTH: int = 4000

    # --- Output ---------------------------------------------------------------
    OUTPUT_DIR: str = os.getenv("OUTPUT_DIR", os.path.join(os.path.dirname(__file__), "..", "outputs"))


settings = Settings()
os.makedirs(settings.OUTPUT_DIR, exist_ok=True)
