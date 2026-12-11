# 1. Imports
import json
from typing import TypedDict, Optional
from app.config import STORE_PATH, MODEL
from app.ingest import load_store, build_matrix
from app.guardrail import check_financial_advice, escalation_advisor, route_message
from app.rag import retrieve, generate_answer, verify_citations, grade_answer,numbers_in
from app.db import get_connection 
from app.tools import calculate_tfsa_room, get_member_accounts
from langgraph.graph import StateGraph, START, END
from app.tracing import traced,tracer
from opentelemetry import trace
import time
from app.governance import log_ask, mask_pii,strip_links
import logging
from typing import Annotated
import operator

logger = logging.getLogger(__name__)

# 2. Load the CRA chunks once, when the file is imported
saved_chunks = load_store(STORE_PATH)
matrix = build_matrix(saved_chunks)

class TrueNorthState(TypedDict, total=False):
    question: str
    member_id: Optional[int]
    category: Optional[str]
    review_low: bool
    chunks: list
    answer: Optional[dict]
    verification: Optional[dict]
    grade: Optional[dict]
    needs_review: bool
    final_answer: Optional[str]
    needs_member_data: bool
    member_facts: Optional[dict]
    review_reasons: list
    path: Annotated[list, operator.add]

def retrieve_node(state: TrueNorthState) -> dict:
    # Search with the question, plus the excess-tax topic when the member is over-contributed
    query = state["question"]
    facts = state.get("member_facts") or {}
    if facts.get("status") == "over-contributed":
        query += " excess TFSA amount tax 1% per month"

    chunks = retrieve(query, saved_chunks, matrix)
    slim = [{k: v for k, v in c.items() if k != "embedding"} for c in chunks]

    span = trace.get_current_span()
    span.set_attribute("truenorth.top_score", float(slim[0]["score"]) if slim else 0.0)
    span.set_attribute("truenorth.chunks", len(slim))
    return {"chunks": slim}

def classify_node(state: TrueNorthState) -> dict:
    classification=check_financial_advice(state["question"])
    if classification is None:
        return  {"category": None}
    review=escalation_advisor(state["question"],classification)
    review_low= review is None or review["confidence"]=="low"
    
    trace.get_current_span().set_attribute("truenorth.category", classification["category"])
    trace.get_current_span().set_attribute("truenorth.review_low", review_low)
    return {"category": classification["category"], "review_low": review_low} 

def route_node(state: TrueNorthState) -> dict:
    result = route_message(state["question"])
    if result is None:
        needs_member_data = state.get("member_id") is not None
    else:
        needs_member_data = result.get("needs_member_data", True)

    trace.get_current_span().set_attribute("truenorth.needs_member_data", needs_member_data)
    return {"needs_member_data": needs_member_data}

def refuse_node(state: TrueNorthState) -> dict:
    if state["category"] == "violation":
        answer="I can't give personal investment advice. Consider speaking with a licensed financial advisor."
    if state["category"] == "out_of_scope":
        answer="I can only answer questions about TFSAs."   

    reasons = ["classifier_uncertain"] if state["review_low"] else []
    return {"final_answer": answer, "needs_review": bool(reasons), "review_reasons": reasons}


def generate_node(state: TrueNorthState) -> dict:
    answer = generate_answer(state["question"], state["chunks"], state.get("member_facts"))
    return {"answer": answer}

def verify_node(state: TrueNorthState) -> dict:
    verification=verify_citations(state["answer"],state["chunks"])
    return {"verification":verification}

def grade_node(state: TrueNorthState)-> dict:
    grade=grade_answer(state["question"],state["chunks"],state["answer"],state.get("member_facts"))
    trace.get_current_span().set_attribute(
    "truenorth.grade", grade.get("confidence", "unknown") if grade else "none")
    return {"grade": grade}

def decide_node(state: TrueNorthState) -> dict:
    grade = state.get("grade")
    final_answer = state["answer"]["answer"]
    facts = state.get("member_facts") or {}
    allowed = (numbers_in(state["question"])
               | numbers_in(json.dumps(facts, default=str))
               | numbers_in(" ".join(c["text"] for c in state.get("chunks", []))))
    cleaned = strip_links(final_answer)
    if cleaned != final_answer:
        reasons.append("link_removed")
        final_answer = cleaned
    reasons = []
    if state["review_low"]:
        reasons.append("classifier_uncertain")
    if grade is None or grade.get("confidence") not in ("high", "medium"):
        reasons.append("low_grade")
    if not state["verification"]["verified"]:
        reasons.append("citation_failed")
    if numbers_in(final_answer) - allowed:
        reasons.append("unsourced_number")
    notice = facts.get("required_notice")
    if notice and notice not in final_answer:
        reasons.append("missing_notice")
    
    trace.get_current_span().set_attribute("truenorth.review_reasons", reasons)
    return {"final_answer": final_answer, "needs_review": bool(reasons),
            "review_reasons": reasons}

def error_node(state: TrueNorthState)-> dict:
    return {"final_answer": "Something went wrong...", "needs_review": True,
            "review_reasons": ["pipeline_error"]}

def ask_for_member_node(state: TrueNorthState) -> dict:
    final_answer= "This question is about your own account. Please select a member to get a personal answer."
    return {"final_answer":final_answer, "needs_review":False}

def member_tools_node(state: TrueNorthState) -> dict:
    with get_connection() as conn:
        try:
            room = calculate_tfsa_room(conn, state["member_id"])
        except ValueError:
            return {"member_facts": {"error": "member not found"}}

        accounts = get_member_accounts(conn, state["member_id"])
    facts = {"tfsa_room": room, "accounts": accounts}
    if room < 0:
        facts["status"] = "over-contributed"
        facts["excess_amount"] = -room
        facts["required_notice"] = (f"You have over-contributed to your TFSA by ${-room:,.2f}. "
                                    "An excess amount is taxed at 1% per month while it remains.")
    return {"member_facts": facts}
    

# 5. Routing functions (after_classify, after_generate)
def after_classify(state) -> str:
    if state.get("category") is None:
        return "error"
    if state["category"] in ("violation", "out_of_scope"):
        return "refuse"
    return "answer"

def after_generate(state) -> str:
    if state.get("answer") is None:
        return "error"
    return "ok"

def after_route(state)-> str:
    if not state.get("needs_member_data"):
        return "retrieve"
    if state.get("member_id") is None:
        return "ask_for_member"
    return "member_tools"
    
# 6. Build and compile the graph
builder = StateGraph(TrueNorthState)
builder.add_node("classify", traced("classify")(classify_node))
builder.add_node("route", traced("route")(route_node))
builder.add_node("retrieve", traced("retrieve")(retrieve_node))
builder.add_node("generate", traced("generate")(generate_node))
builder.add_node("verify", traced("verify")(verify_node))
builder.add_node("grade", traced("grade")(grade_node))
builder.add_node("decide", traced("decide")(decide_node))
builder.add_node("error", traced("error")(error_node))
builder.add_node("ask_for_member", traced("ask_for_member")(ask_for_member_node))
builder.add_node("refuse", traced("refuse")(refuse_node))
builder.add_node("member_tools", traced("member_tools")(member_tools_node))


builder.add_edge(START, "classify")
builder.add_conditional_edges("classify", after_classify,
                              {"error": "error", "refuse": "refuse", "answer": "route"})

builder.add_conditional_edges("route", after_route,          
                              {"retrieve": "retrieve",
                               "ask_for_member": "ask_for_member",
                               "member_tools": "member_tools"})

builder.add_edge("member_tools", "retrieve") 
builder.add_edge("retrieve", "generate")

# ... conditional edge after generate, then verify → grade → decide
builder.add_conditional_edges("generate", after_generate,
                              {"error":"error", "ok": "verify"})

builder.add_edge("verify","grade")
builder.add_edge("grade","decide")
# ... and refuse, error, decide each → END

builder.add_edge("decide", END)
builder.add_edge("refuse",END)
builder.add_edge("error", END)
builder.add_edge("ask_for_member", END) 

graph = builder.compile()

def make_result(question, category=None, answer=None, citations=None,
                verified=None, grade=None, needs_review=False,
                review_reasons=None, trace_id=None, path=None):
    return {"question": question, "category": category, "answer": answer,
            "citations": citations or [], "verified": verified,
            "grade": grade, "needs_review": needs_review,
            "review_reasons": review_reasons or [], "trace_id": trace_id, 
            "path": path or []}

def orchestrate(question, member_id=None):
    with tracer.start_as_current_span("truenorth.ask") as span:
        span.set_attribute("truenorth.has_member", member_id is not None)

        # 1. Time only the graph run
        start = time.perf_counter()
        state = graph.invoke({"question": question, "member_id": member_id})
        latency_ms = int((time.perf_counter() - start) * 1000)

        ctx = span.get_span_context()
        trace_id = format(ctx.trace_id, "032x") if ctx.is_valid else None

        answer = state.get("answer")
        verification = state.get("verification")
        grade = state.get("grade")

        # 2. Build the audit record: masked text, the grade as a string
        record = {
            "trace_id": trace_id,
            "member_id": member_id,
            "question_masked": mask_pii(question),
            "answer_masked": mask_pii(state.get("final_answer") or ""),
            "category": state.get("category"),
            "needs_member_data": state.get("needs_member_data"),
            "verified": verification["verified"] if verification else None,
            "grade": grade.get("confidence") if grade else None,
            "needs_review": state.get("needs_review", False),
            "review_reasons": state.get("review_reasons", []),
            "model": MODEL,
            "latency_ms": latency_ms,
        }

        # 3. Write it, failing open: the user still gets the answer, and the failure shows on the trace
        try:
            with get_connection() as conn:
                log_ask(conn, record)
        except Exception as e:
            logger.exception("audit write failed")
            span.record_exception(e)
            span.set_attribute("truenorth.audit_failed", True)
    return make_result(
        question,
        category=state.get("category"),
        answer=state.get("final_answer"),
        citations=answer["citations"] if answer else None,
        verified=verification["verified"] if verification else None,
        grade=grade,
        needs_review=state.get("needs_review", False),
        review_reasons=state.get("review_reasons", []),
        trace_id=trace_id,
        path=state.get("path", [])
    )

