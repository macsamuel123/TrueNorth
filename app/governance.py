import json
import re
from functools import wraps
from app.db import get_connection

MD_LINK = re.compile(r"\[[^\]]*\]\([^)]*\)")      # [text](anything)
BARE_URL = re.compile(r"(https?://|www\.)\S+")

# Bounded quantifiers (RFC 5321 length limits) keep matching linear: an unbounded
# [..]+@ retries from every position, so a long run with no "@" took quadratic time (ReDoS)
SIN_PATTERN = re.compile(r"\b\d{3}[-\s]?\d{3}[-\s]?\d{3}\b")
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9_.+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}")

def strip_links(text: str) -> str:
    """Remove markdown links and bare URLs from model output."""
    text = MD_LINK.sub("", text)
    text = BARE_URL.sub("", text)
    return text.strip()

def mask_pii(data):
    """Recursively mask sensitive PII fields and regex patterns before sending to the LLM."""
    if isinstance(data, str):
        # Mask Canadian SIN patterns (e.g., 123-456-789 or 123 456 789)
        data = SIN_PATTERN.sub('[REDACTED-SIN]', data)
        # Mask email addresses
        data = EMAIL_PATTERN.sub('[REDACTED-EMAIL]', data)
        return data
    elif isinstance(data, dict):
        masked = {}
        sensitive_keys = {'sin', 'ssn', 'email', 'phone', 'address', 'date_of_birth', 'birth_year'}
        for k, v in data.items():
            if k.lower() in sensitive_keys:
                masked[k] = '[MASKED]'
            elif k.lower() == 'account_id' and isinstance(v, (int, str)):
                s = str(v)
                masked[k] = f"****{s[-4:]}" if len(s) > 4 else "****"
            else:
                masked[k] = mask_pii(v)
        return masked
    elif isinstance(data, list):
        return [mask_pii(item) for item in data]
    return data

def set_rls_context(connection, actor_member_id: str | int):
    """Bind the current database transaction to a specific member ID for Postgres RLS."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('app.current_member_id', %s, true);",
            (str(actor_member_id),)
        )

def log_agent_action(session_id: str, actor_member_id: int | None, tool_name: str, input_payload: dict, output_summary: str, status: str):
    """Write an immutable audit entry to Postgres."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO agent_audit_log (session_id, actor_member_id, tool_name, input_payload, output_summary, status)
                VALUES (%s, %s, %s, %s::jsonb, %s, %s)
                """,
                (
                    session_id,
                    actor_member_id,
                    tool_name,
                    json.dumps(mask_pii(input_payload)),
                    str(output_summary)[:500],
                    status,
                ),
            )
        conn.commit()
    finally:
        conn.close()

def log_ask(conn, record: dict) -> None:
    """Write one masked audit record for an /ask request. Caller owns the connection."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ask_audit_log (
                trace_id, member_id, question_masked, answer_masked,
                category, needs_member_data, verified, grade,
                needs_review, review_reasons, model, latency_ms
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                record.get("trace_id"),
                record.get("member_id"),
                record["question_masked"],
                record.get("answer_masked"),
                record.get("category"),
                record.get("needs_member_data"),
                record.get("verified"),
                record.get("grade"),
                record["needs_review"],
                record.get("review_reasons", []),
                record.get("model"),
                record.get("latency_ms"),
            ),
        )
    conn.commit()