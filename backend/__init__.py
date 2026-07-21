"""MarketPulse streaming API backend (FastAPI).

Sits ALONGSIDE the existing agent/, reviewer_ui/ (Streamlit), and mcp_servers/
code — it does not replace them. Phase 0 lays down the skeleton; Phase 1 adds
the streaming run endpoints (POST /runs, GET /runs/{id}/stream, POST resume).
"""
