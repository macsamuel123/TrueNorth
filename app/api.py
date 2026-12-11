from app.tracing import setup_tracing
setup_tracing("truenorth-api")

from pydantic import BaseModel,Field
from fastapi import FastAPI
from app.graph import orchestrate
from app.tools import list_members
from app.db import get_connection
from app.tracing import setup_tracing
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

app =FastAPI(title="TFSA Assistant")
FastAPIInstrumentor.instrument_app(app)

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    member_id: int | None =None

@app.post("/ask")
def ask(request: AskRequest):
    return orchestrate(request.question, request.member_id)

@app.get("/health")
def health():
    return {"status":"ok"}

@app.get("/members")
def members():
    with get_connection() as conn:
        return list_members(conn)


