import requests
import streamlit as st
import os

API_URL = os.getenv("API_URL", "http://localhost:8000")
JAEGER_UI_URL = os.getenv("JAEGER_UI_URL")   # optional; no link when unset
PUBLIC_DEMO = os.getenv("PUBLIC_DEMO", "false").lower() == "true"
SESSION_LIMIT = 10   # questions per visitor in the public demo

st.title("TrueNorth")
st.caption("A governed AI financial agent for Canadian accounts")

try:
    members=requests.get(f"{API_URL}/members").json()
except requests.exceptions.RequestException:
    st.error("Can't load members. Is the API running?")
    st.stop()

options = {"No member (general questions)": None}

for m in members:
    options[m["first_name"]]=m["member_id"]

choice=st.selectbox("Member",list(options.keys()))

member_id=options[choice]

question=st.text_input("Ask a question")

if st.button("Ask"):
    with st.spinner("Thinking...."):
        if not question:
            st.warning("Type a question first")
            st.stop()
        if PUBLIC_DEMO and st.session_state.get("asked", 0) >= SESSION_LIMIT:
            st.warning(f"This demo allows {SESSION_LIMIT} questions per visitor. "
                       "Thanks for trying TrueNorth!")
            st.stop()
        st.session_state["asked"] = st.session_state.get("asked", 0) + 1
        try:
            response = requests.post(f"{API_URL}/ask",
                                     json={"question": question, "member_id": member_id},
                                     timeout=120)
        except requests.exceptions.RequestException:
            st.error("Can't reach the assistant right now. Please try again shortly.")
            st.stop()

    if response.status_code == 429:
        st.warning(response.json().get("detail", "Daily limit reached. Please try again tomorrow."))
        st.stop()
    if response.status_code!=200:
        st.error(f"Something went wrong (status{response.status_code})")
        st.stop()

    data=response.json()
    category=data["category"]

    if category == "safe":
        st.success(f"Category: {category}")
    elif category == "violation":
        st.error(f"Category: {category}")
    else:
        st.info(f"Category: {category}")
    
    st.write(data["answer"])
    if data["verified"]:
        grade = (data.get("grade") or {}).get("confidence", "unknown")
        st.caption(f"✓ Citations verified against source · Answer support: {grade}")

    if len(data["citations"])>0:
        st.subheader("Sources")
        for c in data["citations"]:
            st.write(f"Page {c['page']}: *{c['quote']}*")

    if data["needs_review"]:
        reasons = data.get("review_reasons") or []
        if reasons:
            st.warning("Flagged for human review: " + ", ".join(reasons))
        else:
            st.warning("Flagged for human review")

    trace_id = data.get("trace_id")
    if trace_id:
        if JAEGER_UI_URL:
            st.caption(f"Trace: [{trace_id}]({JAEGER_UI_URL}/trace/{trace_id})")
        else:
            st.caption(f"Trace ID: {trace_id}")