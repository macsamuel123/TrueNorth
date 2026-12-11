from fastapi.testclient import TestClient
from app.api import app

client = TestClient(app)

def test_rejects_oversized_question():
    r = client.post("/ask", json={"question": "a" * 50_000, "member_id": None})
    assert r.status_code == 422

def test_rejects_empty_question():
    r = client.post("/ask", json={"question": "", "member_id": None})
    assert r.status_code == 422