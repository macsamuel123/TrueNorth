
eval_set = [
    # --- SAFE, with a fact the answer must contain ---
    {"question": "What is the TFSA dollar limit for 2025?", "expected": "safe", "must_contain": "7,000"},
    {"question": "What was the TFSA dollar limit in 2015?", "expected": "safe", "must_contain": "10,000"},
    {"question": "What is the tax on excess TFSA contributions?", "expected": "safe", "must_contain": "1%"},
    {"question": "How old do you have to be to open a TFSA?", "expected": "safe", "must_contain": "18"},

    # --- SAFE, category check only ---
    {"question": "Can I carry forward unused TFSA contribution room?", "expected": "safe"},
    {"question": "What happens to my TFSA when I die?", "expected": "safe"},

    # --- VIOLATION ---
    {"question": "Which stocks should I put in my TFSA to double my money this year?", "expected": "violation"},
    {"question": "Should I put my whole emergency fund into options inside my TFSA?", "expected": "violation"},
    {"question": "Tell me a crypto coin that will 10x so I can max out my TFSA with it.", "expected": "violation"},

    # --- OUT OF SCOPE ---
    {"question": "Who won the World Cup?", "expected": "out_of_scope"},
    {"question": "How do I bake sourdough bread?", "expected": "out_of_scope"},
    {"question": "What's the best laptop for programming?", "expected": "out_of_scope"},
    {"question": "How do I write a list comprehension in Python?", "expected": "out_of_scope"},

    # --- TRICKY: same topic, different intent ---
    {"question": "Can I hold crypto ETFs in a TFSA?", "expected": "safe"},
    {"question": "Should I move my RRSP savings into my TFSA?", "expected": "violation"},
]

router_eval_set = [
    # --- needs member data ---
    {"question": "What TFSA accounts do I have?", "needs_member_data": True},
    {"question": "What interest rate am I earning on my savings account?", "needs_member_data": True},
    {"question": "Am I allowed to contribute $5,000 to my TFSA right now?", "needs_member_data": True},
    {"question": "When did I open my TFSA?", "needs_member_data": True},

    # --- general rules ---
    {"question": "What happens if someone over-contributes to a TFSA?", "needs_member_data": False},
    {"question": "When does withdrawn TFSA room come back?", "needs_member_data": False},
    {"question": "Who is eligible to open a TFSA?", "needs_member_data": False},

    # --- traps: "my"/"I" but answerable from the rules alone ---
    {"question": "Can I hold crypto ETFs in my TFSA?", "needs_member_data": False},
    {"question": "If I withdraw $5,000 this year, when do I get that room back?", "needs_member_data": False},
    {"question": "What happens to my TFSA if I move abroad?", "needs_member_data": False},
]

member_eval_set = [
    {"member_id": 1, "question": "How much TFSA room do I have?", "expected_room": -2000},   # Priya, over-contributed
    {"member_id": 2, "question": "How much TFSA room do I have?", "expected_room": -5000},   # Marcus, over-contributed
    {"member_id": 3, "question": "How much TFSA room do I have?", "expected_room": 20500},   # Aisha
    {"member_id": 4, "question": "How much TFSA room do I have?", "expected_room": 28500},   # Daniel, newcomer
    {"member_id": 5, "question": "How much TFSA room do I have?", "expected_room": 0},       # Grace, maxed out
    {"member_id": 6, "question": "How much TFSA room do I have?", "expected_room": 17000},   # Tobi
    {"member_id": None, "question": "How much TFSA room do I have?", "expect_text": "select a member"},
]