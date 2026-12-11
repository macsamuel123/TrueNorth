from app.llm import parse_first_json


def test_parses_plain_object():
    assert parse_first_json('{"category": "violation"}') == {"category": "violation"}


def test_ignores_text_after_the_object():
    # The real CI failure: a valid object followed by more output ("Extra data")
    text = '{"category": "violation", "reason": "asks for picks"}\n{"category": "safe"}'
    assert parse_first_json(text) == {"category": "violation", "reason": "asks for picks"}


def test_leading_whitespace():
    assert parse_first_json('\n  {"confidence": "high"}') == {"confidence": "high"}


def test_invalid_or_non_object_fails_closed():
    assert parse_first_json("not json") is None
    assert parse_first_json("") is None
    assert parse_first_json(None) is None
    assert parse_first_json('["a list"]') is None
