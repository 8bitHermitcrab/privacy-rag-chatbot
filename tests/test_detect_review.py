"""탐지 검토 대기열: 검토 구간 → 토큰·가명 본문 위치, V6 검토 이유, 가명 문맥 조각 (DB 없이)"""
import pytest

from starter import v6_client


def test_v6_issues_keep_only_codes_and_positions():
    r = v6_client.to_spans({"status": "REVIEW_REQUIRED", "entities": [], "mask_intervals": [],
                            "issues": [{"code": "possible_uncovered_name_suffix", "start": 5, "end": 6, "text": "원문"},
                                       {"code": "span_overlap_discarded", "reason": "overlap", "dropped_label": "person"},
                                       {"rule": "no-code"}]})
    assert r["issues"] == [{"code": "possible_uncovered_name_suffix", "start": 5, "end": 6},
                           {"code": "span_overlap_discarded", "dropped_label": "person"}]


@pytest.fixture
def ingest():
    return pytest.importorskip("starter.ingest", reason="psycopg 가 있는 환경에서만")


def test_review_span_gets_overlapping_token(ingest):
    records = [{"start": 0, "end": 3, "token": "<PERSON_aaaaaaaa>"}, {"start": 10, "end": 23, "token": "<PHONE_bbbbbbbb>"}]
    rows = [{"doc_id": "H1", "start": 11, "end": 23, "label": "phone_number", "reason": "v6_only"},
            {"doc_id": "H1", "start": 30, "end": 33, "label": "person", "reason": "hybrid_only"},
            {"doc_id": "H2", "start": 0, "end": 3, "label": "person", "reason": "v6_only"},
            {"doc_id": "H1", "start": 1, "end": 2, "label": None, "reason": "v6_review_required"}]
    ingest.attach_review_tokens(rows, "H1", records)
    assert rows[0]["token"] == "<PHONE_bbbbbbbb>"
    assert all("token" not in r for r in rows[1:])


def test_masked_positions_point_at_same_text(ingest):
    raw = "담당 김민준이 010-1234-5678 로 연락함. 우편 06236"
    rec = [{"start": 3, "end": 6, "token": "<PERSON_aaaaaaaa>"}, {"start": 7, "end": 20, "token": "<PHONE_bbbbbbbb>"}]
    masked = raw[:3] + rec[0]["token"] + raw[6:7] + rec[1]["token"] + raw[20:]
    rows = [{"doc_id": "H", "start": 6, "end": 7, "reason": "v6_review_required"},
            {"doc_id": "H", "start": len(raw) - 5, "end": len(raw), "reason": "v6_review_required"},
            {"doc_id": "H", "start": 4, "end": 5, "reason": "v6_review_required"}]        # 이름 안쪽 → 토큰 전체
    ingest.attach_masked_positions(rows, "H", rec, ingest.chunk(masked), masked)
    assert [masked[r["masked_start"]:r["masked_end"]] for r in rows] == ["이", "06236", "<PERSON_aaaaaaaa>"]


def test_joined_position_survives_blank_line_chunk_split(ingest):
    masked = "가" * 10 + "\n\n" + "나" * 10 + "\nTARGET 끝"
    chunks = ingest.chunk(masked, 12)
    q = ingest.joined_pos(masked.index("TARGET"), chunks, masked)
    assert "\n".join(chunks)[q:q + 6] == "TARGET"


def test_snippet_masked_context_only():
    business_admin = pytest.importorskip("starter.business_admin")
    text = "가" * 100 + "<PERSON_aaaaaaaa> 고객이 문의함" + "나" * 100
    s = business_admin._snippet(text, "<PERSON_aaaaaaaa>", width=10)
    assert s["mark"] == "<PERSON_aaaaaaaa>" and s["before"].startswith("…") and s["after"].endswith("…")
    s = business_admin._snippet(text, None, width=20, start=100, end=100)
    assert s["mark"] == "" and s["after"].startswith("<PERSON_")
    assert business_admin._snippet("짧은 본문", None)["before"] == "짧은 본문"
