from app.governance import mask_pii


def test_pii_masking_redacts_sin_and_account():
    raw_payload = {
        "member_id": 1,
        "sin": "123-456-789",
        "email": "jane.doe@example.ca",
        "account_id": 987654321,
        "notes": "Client SIN is 987 654 321",
    }

    masked = mask_pii(raw_payload)

    assert masked["sin"] == "[MASKED]"
    assert masked["email"] == "[MASKED]"
    assert masked["account_id"] == "****4321"
    assert "[REDACTED-SIN]" in masked["notes"]

def test_email_in_free_text_is_redacted():
    masked = mask_pii("Reach me at jane.doe+tfsa@mail.example.ca today")
    assert "jane.doe" not in masked
    assert "[REDACTED-EMAIL]" in masked


def test_masking_is_linear_on_hostile_input():
    # ReDoS regression: a long run with no "@" took quadratic time with the old pattern
    import time
    start = time.perf_counter()
    mask_pii("a" * 50_000)
    assert time.perf_counter() - start < 0.5
