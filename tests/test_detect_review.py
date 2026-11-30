"""탐지 검토 대기열: 검토 구간 → 토큰 연결, 가명 문맥 조각 (DB 없이)"""
import pytest

pytest.importorskip("psycopg")
pytest.importorskip("fastapi")

from starter.ingest import attach_review_tokens   # noqa: E402
from starter.business_admin import _snippet       # noqa: E402


def test_review_span_gets_overlapping_token():
    records = [{"start": 0, "end": 3, "token": "<PERSON_aaaaaaaa>"}, {"start": 10, "end": 23, "token": "<PHONE_bbbbbbbb>"}]
    rows = [{"doc_id": "H1", "start": 11, "end": 23, "label": "phone_number"},     # 경계가 조금 달라도 겹치면 연결
            {"doc_id": "H1", "start": 30, "end": 33, "label": "person"},           # 가명처리 구간과 안 겹치면 토큰 없음
            {"doc_id": "H2", "start": 0, "end": 3, "label": "person"},             # 다른 문서는 건드리지 않음
            {"doc_id": "H1", "start": None, "end": None, "label": None}]           # 문서 단위 항목
    attach_review_tokens(rows, "H1", records)
    assert rows[0]["token"] == "<PHONE_bbbbbbbb>"
    assert "token" not in rows[1] and "token" not in rows[2] and "token" not in rows[3]


def test_snippet_masked_context_only():
    text = "가" * 100 + "<PERSON_aaaaaaaa> 고객이 문의함" + "나" * 100
    s = _snippet(text, "<PERSON_aaaaaaaa>", width=10)
    assert "<PERSON_aaaaaaaa>" in s and s.startswith("…") and s.endswith("…")
    assert len(s) < 60
    assert _snippet("짧은 본문", None) == "짧은 본문"
