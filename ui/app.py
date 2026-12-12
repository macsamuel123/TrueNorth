import html
import os

import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")
JAEGER_UI_URL = os.getenv("JAEGER_UI_URL")   # optional; no link when unset
PUBLIC_DEMO = os.getenv("PUBLIC_DEMO", "false").lower() == "true"
SESSION_LIMIT = 10   # questions per visitor in the public demo (a courtesy limit; the API's daily cap is the real one)
REPO_URL = "https://github.com/macsamuel123/TrueNorth"

st.set_page_config(page_title="TrueNorth · Governed AI for Canadian accounts",
                   page_icon="🧭", layout="centered",
                   initial_sidebar_state="collapsed")

# What each planted test member is built to show
SCENARIOS = {
    "Priya": "Over-contributed",
    "Marcus": "Withdrew and re-contributed in one year",
    "Aisha": "Just turned 18",
    "Daniel": "Newcomer to Canada",
    "Grace": "Maxed out",
    "Tobi": "Withdrawal restored this year",
}

GENERAL_PROMPTS = [
    "What is the TFSA limit for 2025?",
    "What happens if I put too much money in my TFSA?",
    "Which stocks should I buy in my TFSA?",
]
MEMBER_PROMPTS = [
    "How much TFSA room do I have?",
    "Am I over my TFSA limit?",
    "Can I hold crypto ETFs in my TFSA?",
]

STEP_LABELS = {
    "classify": "Classify", "route": "Route", "member_tools": "Member data",
    "retrieve": "Retrieve", "generate": "Generate", "verify": "Verify quotes",
    "grade": "Grade", "decide": "Decide", "refuse": "Refuse",
    "ask_for_member": "Ask for member", "error": "Error",
}
REASON_LABELS = {
    "classifier_uncertain": "Classifier unsure",
    "low_grade": "Low support grade",
    "citation_failed": "Quote didn't match the source",
    "unsourced_number": "A number has no source",
    "missing_notice": "Required warning missing",
    "link_removed": "Link removed from the answer",
    "pipeline_error": "Pipeline error",
}
CATEGORY_LABELS = {"safe": "Safe to answer", "violation": "Personal advice: refused",
                   "out_of_scope": "Out of scope"}

st.markdown("""
<style>
.block-container {padding-top: 3rem; max-width: 760px;}
.tn-wordmark {font-family: Georgia, 'Times New Roman', serif !important; font-size: 2.7rem !important;
  font-weight: 600; color: #0B1F3A; letter-spacing: -0.5px; line-height: 1.15; margin: 0 0 0.2rem 0;}
.tn-wordmark span {color: #B8963E;}
.tn-tagline {color: #4A5568; font-size: 1.02rem; margin: 0.35rem 0 0.7rem 0;}
.tn-badge {display: inline-block; font-size: 0.78rem; color: #0B1F3A; background: #EDE9E0;
  border: 1px solid #D9D3C5; border-radius: 999px; padding: 0.15rem 0.7rem;}
.tn-answer {background: #FFFFFF; border: 1px solid #E2DDD1; border-left: 4px solid #0B1F3A;
  border-radius: 10px; padding: 0.95rem 1.1rem; font-size: 1.0rem; line-height: 1.55; color: #1B2430;}
.tn-answer.flagged {border-left-color: #B8963E;}
.tn-pills {display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0.2rem 0 0.4rem 0;}
.tn-pill {font-size: 0.82rem; border-radius: 999px; padding: 0.2rem 0.7rem;
  border: 1px solid #D9D3C5; background: #F7F5F0; color: #1B2430;}
.tn-pill.ok {background: #EAF2EC; border-color: #B9D3C0; color: #1E4D2B;}
.tn-pill.warn {background: #FBF3E0; border-color: #E6CF95; color: #6B4E0E;}
.tn-pill.stop {background: #F8E9E7; border-color: #E4BDB6; color: #7A2318;}
.tn-path {display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem; margin: 0.4rem 0;}
.tn-step {font-size: 0.82rem; background: #0B1F3A; color: #F7F5F0; border-radius: 6px;
  padding: 0.22rem 0.6rem; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;}
.tn-step.end {background: #B8963E; color: #0B1F3A;}
.tn-arrow {color: #A0AEC0; font-size: 0.8rem;}
.tn-quote {border-left: 3px solid #B8963E; padding: 0.2rem 0 0.2rem 0.8rem; margin: 0.5rem 0;
  color: #2D3748; font-style: italic;}
.tn-quote b {font-style: normal; color: #0B1F3A;}
.tn-muted {color: #718096; font-size: 0.82rem;}
.tn-label {font-size: 0.8rem; font-weight: 600; color: #0B1F3A; text-transform: uppercase;
  letter-spacing: 0.06em; margin: 0.9rem 0 0.3rem 0;}
.tn-footer {color: #718096; font-size: 0.8rem; text-align: center; margin-top: 2rem;}
.tn-asker {color: #718096; font-size: 0.8rem; margin-bottom: 0.2rem;}
</style>
""", unsafe_allow_html=True)


def safe(text: str) -> str:
    """Escape model output for HTML; also stop '$' being read as math."""
    return html.escape(text or "").replace("$", "&#36;").replace("\n", "<br>")


def pill(text: str, kind: str = "") -> str:
    return f'<span class="tn-pill {kind}">{html.escape(text)}</span>'


def render_path(path: list) -> str:
    if not path:
        return '<span class="tn-muted">No path recorded.</span>'
    parts = []
    for i, step in enumerate(path):
        end = " end" if i == len(path) - 1 else ""
        parts.append(f'<span class="tn-step{end}">{html.escape(STEP_LABELS.get(step, step))}</span>')
    return '<div class="tn-path">' + '<span class="tn-arrow">→</span>'.join(parts) + "</div>"


def render_answer(data: dict, open_checks: bool = False) -> None:
    flagged = data.get("needs_review")
    st.markdown(f'<div class="tn-answer{" flagged" if flagged else ""}">{safe(data.get("answer"))}</div>',
                unsafe_allow_html=True)

    path = data.get("path") or []
    category = data.get("category")
    reasons = data.get("review_reasons") or []
    grade = (data.get("grade") or {}).get("confidence")
    verified = data.get("verified")

    pills = []
    if category:
        kind = "ok" if category == "safe" else "stop"
        pills.append(pill(CATEGORY_LABELS.get(category, category), kind))
    if "member_tools" in path:
        pills.append(pill("Member figures from the database", "ok"))
    if verified is True:
        pills.append(pill("Quotes verified against the CRA guide", "ok"))
    elif verified is False:
        pills.append(pill("Quote check failed", "warn"))
    if grade:
        pills.append(pill(f"Support grade: {grade}", "ok" if grade == "high" else "warn"))
    if "decide" in path and "unsourced_number" not in reasons:
        pills.append(pill("Every number has a source", "ok"))
    if flagged:
        label = ", ".join(REASON_LABELS.get(r, r) for r in reasons) or "Flagged"
        pills.append(pill(f"Sent to human review: {label}", "warn"))
    elif "decide" in path:
        pills.append(pill("Passed every check", "ok"))

    with st.expander("How this answer was checked", expanded=open_checks):
        checks, sources, route = st.tabs(["Checks", "Sources", "Path"])
        with checks:
            st.markdown('<div class="tn-pills">' + "".join(pills) + "</div>", unsafe_allow_html=True)
        with sources:
            citations = data.get("citations") or []
            if citations:
                for c in citations:
                    st.markdown(f'<div class="tn-quote"><b>Page {html.escape(str(c.get("page")))}</b> · '
                                f'{safe(c.get("quote"))}</div>', unsafe_allow_html=True)
            else:
                st.markdown('<span class="tn-muted">No sources for this answer.</span>',
                            unsafe_allow_html=True)
        with route:
            st.markdown(render_path(path), unsafe_allow_html=True)
            trace_id = data.get("trace_id")
            if trace_id and JAEGER_UI_URL:
                st.markdown(f'<span class="tn-muted">Trace: <a href="{JAEGER_UI_URL}/trace/{trace_id}" '
                            f'target="_blank">{trace_id}</a></span>', unsafe_allow_html=True)
            elif trace_id:
                st.markdown(f'<span class="tn-muted">Trace ID: {html.escape(trace_id)}</span>',
                            unsafe_allow_html=True)


def ask(question: str, member_id, member_name: str) -> None:
    question = (question or "").strip()
    if not question:
        return
    if PUBLIC_DEMO and st.session_state.asked >= SESSION_LIMIT:
        st.session_state.notice = (f"This demo allows {SESSION_LIMIT} questions per visitor. "
                                   "Thanks for trying TrueNorth!")
        return
    st.session_state.asked += 1
    try:
        response = requests.post(f"{API_URL}/ask",
                                 json={"question": question, "member_id": member_id}, timeout=120)
    except requests.exceptions.RequestException:
        st.session_state.notice = "Can't reach the assistant right now. Please try again shortly."
        return
    if response.status_code == 429:
        st.session_state.notice = response.json().get("detail", "Daily limit reached. Please try again tomorrow.")
        return
    if response.status_code == 422:
        st.session_state.notice = "Questions need to be between 1 and 1,000 characters."
        return
    if response.status_code != 200:
        st.session_state.notice = f"Something went wrong (status {response.status_code})."
        return
    st.session_state.history.append({"question": question, "asker": member_name,
                                     "data": response.json()})


# ---- state ----
st.session_state.setdefault("history", [])
st.session_state.setdefault("asked", 0)
st.session_state.setdefault("notice", None)


@st.cache_data(ttl=300)
def load_members():
    return requests.get(f"{API_URL}/members", timeout=15).json()


try:
    members = load_members()
except requests.exceptions.RequestException:
    st.error("The assistant is offline right now. Please check back soon.")
    st.stop()

# ---- header ----
st.markdown('<div class="tn-wordmark">True<span>North</span></div>', unsafe_allow_html=True)
st.markdown('<p class="tn-tagline">A governed AI agent for Canadian registered accounts. '
            'Every figure comes from data, every quote is checked, every answer is audited.</p>',
            unsafe_allow_html=True)
st.markdown('<span class="tn-badge">Demo · synthetic members · not financial advice</span>',
            unsafe_allow_html=True)

# ---- controls (in the main column, so they show on phones too) ----
st.markdown('<div class="tn-label">Who&rsquo;s asking?</div>', unsafe_allow_html=True)
names = ["No member"] + [m["first_name"] for m in members]
ids = {"No member": None, **{m["first_name"]: m["member_id"] for m in members}}
labels = {"No member": "No member · rules questions only",
          **{m["first_name"]: f'{m["first_name"]} · {SCENARIOS.get(m["first_name"], "test member")}' for m in members}}
choice = st.selectbox("Who's asking?", names, format_func=lambda n: labels[n], label_visibility="collapsed")
member_id = ids[choice]

st.markdown('<div class="tn-label">Try asking</div>', unsafe_allow_html=True)
prompts = MEMBER_PROMPTS if member_id else GENERAL_PROMPTS
for col, p in zip(st.columns(len(prompts)), prompts):
    if col.button(p, use_container_width=True, key=f"try-{choice}-{p}"):
        with st.spinner("Checking the rules, the data and the answer…"):
            ask(p, member_id, choice)

# ---- chat ----
typed = st.chat_input(f"Ask about TFSAs{' as ' + choice if member_id else ''}…", max_chars=1000)
if typed:
    with st.spinner("Checking the rules, the data and the answer…"):
        ask(typed, member_id, choice)

st.write("")
history = st.session_state.history
for i, turn in enumerate(history):
    with st.chat_message("user", avatar="🙋"):
        st.markdown(f'<div class="tn-asker">Asked as {html.escape(turn["asker"])}</div>'
                    f'{safe(turn["question"])}', unsafe_allow_html=True)
    with st.chat_message("assistant", avatar="🧭"):
        render_answer(turn["data"], open_checks=(i == len(history) - 1))

if st.session_state.notice:
    st.warning(st.session_state.notice)
    st.session_state.notice = None

if history:
    if st.button("Clear conversation"):
        st.session_state.history = []
        st.rerun()

st.markdown(f'<div class="tn-footer">Members are synthetic test cases, each built to trip one TFSA rule. '
            f'Not financial advice.<br><a href="{REPO_URL}" target="_blank">Source on GitHub</a> · '
            f'Built by Fortune Macsamuel</div>', unsafe_allow_html=True)
