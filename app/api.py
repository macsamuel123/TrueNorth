from app.tracing import setup_tracing
setup_tracing("truenorth-api")

import os
import threading
from datetime import date

from pydantic import BaseModel,Field
from fastapi import FastAPI, HTTPException
from app.graph import orchestrate
from app.tools import list_members
from app.db import get_connection
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

app =FastAPI(title="TFSA Assistant")
FastAPIInstrumentor.instrument_app(app)

# Spend cap for the public demo: at most this many /ask calls per day (0 = no cap).
# Kept in memory, so it resets if the container restarts; provider-side budgets
# and the AWS budget alarm are the backstop.
DAILY_ASK_LIMIT = int(os.getenv("DAILY_ASK_LIMIT", "0"))
_usage = {"day": date.today(), "count": 0}
_usage_lock = threading.Lock()

def take_daily_slot() -> bool:
    if DAILY_ASK_LIMIT <= 0:
        return True
    with _usage_lock:
        today = date.today()
        if _usage["day"] != today:
            _usage["day"], _usage["count"] = today, 0
        if _usage["count"] >= DAILY_ASK_LIMIT:
            return False
        _usage["count"] += 1
        return True

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    member_id: int | None =None

@app.post("/ask")
def ask(request: AskRequest):
    if not take_daily_slot():
        raise HTTPException(status_code=429,
                            detail="The demo has reached today's question limit. Please try again tomorrow.")
    return orchestrate(request.question, request.member_id)

@app.get("/health")
def health():
    return {"status":"ok"}

@app.get("/members")
def members():
    with get_connection() as conn:
        return list_members(conn)
