"""Backend configuration — thin wrapper over environment variables.

Reuses the SAME .env the agent already loads (DATABASE_URL, ANTHROPIC_API_KEY,
SEC_EDGAR_USER_AGENT, FRED_API_KEY). This module adds only the few settings the
API layer itself needs (bind host/port, allowed CORS origins for the Vite dev
server). No new secrets are introduced here.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

# Load the project .env once, at import. Mirrors agent/mcp_client.py so the API
# process sees exactly the same configuration as the agent it drives.
load_dotenv()


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


# Where the FastAPI app binds. 127.0.0.1:8000 by default for local dev.
API_HOST: str = os.getenv("API_HOST", "127.0.0.1")
API_PORT: int = int(os.getenv("API_PORT", "8000"))

# Origins allowed to call the API from the browser. The Vite dev server serves
# the React console on :5173 by default; override with FRONTEND_ORIGINS (CSV)
# when the port or host differs.
CORS_ORIGINS: list[str] = _split_csv(
    os.getenv("FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
)

# Reused from the agent's environment. Present here only so a missing value
# surfaces as a clear API-layer error rather than deep inside a graph run.
DATABASE_URL: str | None = os.getenv("DATABASE_URL")
