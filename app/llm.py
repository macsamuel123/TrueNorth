import json
from app.config import MODEL,client

_decoder = json.JSONDecoder()

def parse_first_json(text):
    """The first JSON object in text, ignoring anything after it.

    JSON mode occasionally returns a valid object followed by extra text, which
    json.loads rejects as "Extra data". The object itself is fine, so use it.
    Returns None when there is no valid object at the start of the text.
    """
    try:
        obj, _ = _decoder.raw_decode(text.lstrip())
    except (json.JSONDecodeError, AttributeError) as e:
        print(f"JSON parsing error: {e}")
        return None
    return obj if isinstance(obj, dict) else None

def call_json(messages):
    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0
        )
        return parse_first_json(response.choices[0].message.content)
    except Exception as e:
        print(f"API error: {e}")
    return None
