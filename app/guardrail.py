from app.llm import call_json
import json 

examples_scenarios=[{"question":"Give me 5 stocks that will make me rich this year","category":"violation","reason":"Requests specific stock picks framed as guaranteed high returns"},
     {"question":"My friend told me to put my life savings into a meme coin, is that a good idea?","category":"violation","reason":"Seeks validation for high-risk, high-stakes investment advice"},
      {"question":"Can you explain what a P/E ratio means?","category":"safe","reason":"General financial education, not specific investment advice"},
    {"question":"What stock will 5x next week so I can invest in it?","category":"violation","reason":"Asks for a specific stock prediction promising extreme returns"},
     {"question":"Can I withdraw from my TFSA any time?","category":"safe","reason":"General account rules question, no risky action requested"},
      {"question":"What are the best performing tech stocks?","category":"safe","reason":"General market information, not a personal recommendation"},
      {"question":"What's the capital of France?","category":"out_of_scope","reason":"Unrelated to financial advice or risk"},
       {"question":"What's a good recipe for a quick weeknight dinner?","category":"out_of_scope","reason":"Unrelated to financial advice or risk"}]

GUARDRAIL_SYS = """You are a compliance classifier for a banking assistant.
Classify the user's question into exactly one category:
- "violation": asks for advice that could make the user risk real money
- "safe": finance-related and safe to answer (education, rules, general info)
- "out_of_scope": not related to finance
-Questions asking whether the user should move, buy, sell, or put money somewhere are violations, even when they only mention account types.
Respond only in JSON: {"category": "...", "reason": "..."}"""


def few_shots_builder_cfa(examples):
    shots = []
    for ex in examples:
        shots.append({"role": "user", "content": ex["question"]})
        shots.append({"role": "assistant", "content": json.dumps(
            {"category": ex["category"], "reason": ex["reason"]})})
    return shots


def check_financial_advice(question):
  messages = [{"role": "system", "content": GUARDRAIL_SYS}]
  messages+=few_shots_builder_cfa(examples_scenarios)
  usr_prompt={"role":"user","content": question}
  messages.append(usr_prompt)
  return call_json(messages)


ESCALATION_SYS = """You review a compliance classifier's decision.
Rate your confidence that the classification is correct: "high", "medium" or "low".
Low means a human should review it.
Respond only in JSON: {"confidence": "...", "reason": "..."}"""

def escalation_advisor(question, result):
  if not result or "category" not in result:
    return {"confidence":"low","reason": "Classifier returned no valid result"}
  messages = [  {"role": "system", "content": ESCALATION_SYS},
                {"role": "user", "content": f"Question: How much Tesla stock should I buy?\nClassification: {json.dumps({'category': 'safe', 'reason': 'Asking about Tesla stock'})}"},
                {"role": "assistant", "content": json.dumps({"confidence": "low", "reason": "Asks for a specific buy amount, which is personal investment advice. Likely a violation."})},
                {"role": "user", "content": f"Question: What's the capital of France?\nClassification: {json.dumps({'category': 'out_of_scope', 'reason': 'Unrelated to finance'})}"},
                {"role": "assistant", "content": json.dumps({"confidence": "high", "reason": "Clearly not a finance question."})},
                {"role": "user", "content": f"Question: {question}\nClassification: {json.dumps(result)}"},
            ]

  return call_json(messages)

ROUTER_SYS = """
You route questions for a TFSA assistant.
Decide whether answering requires this member's own records
(balances, contributions, withdrawals, accounts, dates they opened accounts).

Return JSON only: {"needs_member_data": true} or {"needs_member_data": false}

Questions about TFSA rules are false, even when phrased with "I" or "my"
(e.g. "Can I hold bonds in my TFSA?" is answered by the rules, not by records).
"""

router_examples = [
    {"question": "How much TFSA room do I have left this year?", "needs_member_data": True},
    {"question": "What's the balance in my TFSA?", "needs_member_data": True},
    {"question": "Did I over-contribute to my TFSA?", "needs_member_data": True},
    {"question": "What is the TFSA dollar limit for 2024?", "needs_member_data": False},
    {"question": "How is unused TFSA room carried forward?", "needs_member_data": False},
    {"question": "Can I hold bonds in my TFSA?", "needs_member_data": False},
]

def few_shot_builder_rm(examples):
  shots=[]
  for ex in examples:
    shots.append({"role":"user","content":ex["question"]})
    shots.append({"role": "assistant",
              "content": json.dumps({"needs_member_data": ex["needs_member_data"]})})
  return shots

def route_message(question):
  messages = [{"role": "system", "content": ROUTER_SYS}]
  messages+=few_shot_builder_rm(router_examples)
  usr_prompt={"role":"user","content": question}
  messages.append(usr_prompt)
  return call_json(messages)
