# 1. Imports
from typing import TypedDict, Optional
from langgraph.graph import StateGraph, START, END
from app.config import STORE_PATH
from app.ingest import load_store, build_matrix
from app.guardrail import check_financial_advice, escalation_advisor
from app.rag import retrieve, generate_answer, verify_citations, grade_answer
from app.pipeline import make_result

# 2. Load the CRA chunks once, when the file is imported
saved_chunks = load_store(STORE_PATH)
matrix = build_matrix(saved_chunks)

# 3. The state
from typing import TypedDict, Optional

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

def retrieve_node(state: TrueNorthState) -> dict:
    chunks = retrieve(state["question"], saved_chunks, matrix)
    return {"chunks": chunks}

# 4. Node functions (classify_node, refuse_node, retrieve_node, ...)
def classify_node(state: TrueNorthState) -> dict:
    classification=check_financial_advice(state["question"])
    if classification is None:
        return  {"category": None}
    review=escalation_advisor(state["question"],classification)
    review_low= review is None or review["confidence"]=="low"
    return {"category": classification["category"], "review_low": review_low} 

def refuse_node(state: TrueNorthState) -> dict:
    if state["category"] == "violation":
        answer="I can't give personal investment advice. Consider speaking with a licensed financial advisor."
    if state["category"] == "out_of_scope":
        answer="I can only answer questions about TFSAs."   

    return {"final_answer":answer, "needs_review":state["review_low"]}

def generate_node(state: TrueNorthState) -> dict:
    answer=generate_answer(state["question"],state["chunks"])
    return {"answer": answer}

def verify_node(state: TrueNorthState) -> dict:
    verification=verify_citations(state["answer"],state["chunks"])
    return {"verification":verification}

def grade_node(state: TrueNorthState)-> dict:
    grade=grade_answer(state["question"],state["chunks"],state["answer"])
    return {"grade": grade}

def decide_node(state: TrueNorthState)-> dict:
   grade = state.get("grade")
   needs_review = (state["review_low"]or
                   grade is None
                   or not state["verification"]["verified"]
                   or grade["confidence"]=="low")
   return {"final_answer": state["answer"]["answer"], "needs_review":needs_review}

def error_node(state: TrueNorthState)-> dict:
    final_answer="Something went wrong..."
    return {"final_answer":final_answer,"needs_review":True}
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

# 6. Build and compile the graph
from langgraph.graph import StateGraph, START, END

builder = StateGraph(TrueNorthState)
builder.add_node("classify", classify_node)
builder.add_node("refuse", refuse_node)
builder.add_node("retrieve", retrieve_node)
builder.add_node("generate", generate_node)
builder.add_node("verify", verify_node)
builder.add_node("grade", grade_node)
builder.add_node("decide",decide_node)
builder.add_node("error", error_node)

builder.add_edge(START, "classify")
builder.add_conditional_edges("classify", after_classify,
                              {"error": "error", "refuse": "refuse", "answer": "retrieve"})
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

graph = builder.compile()
# 7. orchestrate(question, member_id=None)
def orchestrate(question, member_id=None):
    state = graph.invoke({"question": question, "member_id": member_id})

    answer = state.get("answer")              
    verification = state.get("verification")
    
    return make_result(
        question,
        category=state.get("category"),
        answer=state.get("final_answer"),
        citations=answer["citations"] if answer else None,
        verified=verification["verified"] if verification else None,
        grade=state.get("grade"),
        needs_review=state.get("needs_review", False),
    )

