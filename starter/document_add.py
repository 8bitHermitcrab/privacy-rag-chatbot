"""업무 관리자 화면의 '신규 문서 추가'.

문서 1건을 명령어 적재(starter.ingest)와 같은 순서로 넣습니다: 탐지 → 가명처리 → 청크 → 임베딩 → 저장.
- 원문은 이 처리 안에서만 쓰고 저장하지 않습니다. DB 에는 가명 본문·토큰·임베딩과 토큰 매핑(vault)만 들어갑니다.
- 문서 번호는 N0001 부터 자동으로 붙입니다. 적재한 기본 문서(H0001~)와 겹치지 않습니다.
  서버 두 대가 동시에 추가해도 번호가 겹치지 않도록 번호를 정하고 저장하는 동안 DB 잠금을 겁니다.
- 키 교체가 진행 중이면 추가하지 않습니다. 한쪽 데이터 버전에만 들어가기 때문입니다 (data_version.write_block_reason).
- 인물사전(동명이인 연결)은 여기서 다시 만들지 않습니다. 새 문서의 이름은 기본 토큰으로 들어가고,
  같은 사람·동명이인 판단은 인물사전을 다시 돌릴 때 반영됩니다.
- 담당 팀·직원 지정과 확정은 이 모듈이 아니라 business_admin(업무 관리자 DB 계정)이 합니다.
"""
from collections import Counter

from . import db
from .embed import embed
from .ingest import prepare_docs, store_chunks, store_mapping

ID_PREFIX = "N"
ID_LOCK = 74932107       # 문서 번호 부여용 잠금 번호 (business_admin 의 LOCK_ID 와 다른 값)
MAX_TEXT = 20000         # 한 번에 받는 본문 길이. 청크마다 임베딩 API 를 부르므로 요청이 너무 길어지지 않게 제한
MAX_CHARS = 600          # 청크 크기. 명령어 적재 기본값과 같게
PREVIEW = 3000           # 화면에 돌려줄 가명 본문 미리보기 길이


class DocumentAddError(ValueError):
    """화면에 그대로 보여 줄 수 있는 오류 (원문·키를 담지 않음)."""


def clean(document_type, text):
    document_type = (document_type or "").strip()
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not 1 <= len(document_type) <= 50:
        raise DocumentAddError("문서 유형을 1~50자로 적어 주세요.")
    if not text:
        raise DocumentAddError("본문이 비어 있습니다.")
    if len(text) > MAX_TEXT:
        raise DocumentAddError(f"본문은 한 번에 {MAX_TEXT:,}자까지 추가할 수 있어요. 지금 {len(text):,}자라 나눠서 추가해 주세요.")
    return document_type, text


def next_id(cur):
    cur.execute(r"""SELECT coalesce(max(substring(document_id from 2)::int), 0)
                    FROM rag.document_info WHERE document_id ~ '^N[0-9]+$'""")
    return f"{ID_PREFIX}{cur.fetchone()[0] + 1:04d}"


def add(document_type, text, block_reason=None):
    """문서 1건을 추가하고 결과 요약을 돌려줍니다. 문서는 '미확정(PENDING)'으로 등록됩니다.

    block_reason: 키 교체 중인지 확인하는 함수 (테스트에서 바꿔 끼움). 기본은 data_version.write_block_reason.
    """
    document_type, text = clean(document_type, text)
    if block_reason is None:
        from .data_version import write_block_reason as block_reason
    reason = block_reason()
    if reason:
        raise DocumentAddError(reason)

    # 번호는 저장할 때 정하므로 처리 중에는 임시 번호를 씁니다 (탐지·가명처리는 문서 번호와 무관).
    doc = {"id": "NEW", "doc_type": document_type, "text": text}
    p = prepare_docs([doc], MAX_CHARS)
    rows = p["rows"]
    vecs = embed([r["masked_text"] for r in rows])

    # 매핑을 먼저 저장합니다. 이 단계 뒤에 실패해도 남는 것은 쓰이지 않는 토큰 매핑뿐이고 문서는 생기지 않습니다.
    store_mapping(p["mapping"])
    with db.rag_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (ID_LOCK,))
        doc_id = next_id(cur)
        doc["id"] = doc_id
        for r in rows:
            r["doc_id"] = doc_id
            r["chunk_id"] = f"{doc_id}#{r['chunk_idx']}"
        store_chunks(cur, [doc], rows, vecs)

    entities = Counter(e["label"] for e in p["pseudo"][0]["entities"])
    masked = "\n".join(r["masked_text"] for r in rows)
    return {"document_id": doc_id, "document_type": document_type, "chunks": len(rows),
            "characters": len(text), "entities": dict(sorted(entities.items())),
            "review": len(p["review_rows"]), "detector": sorted(p["sources"]),
            "masked_preview": masked[:PREVIEW], "preview_truncated": len(masked) > PREVIEW}
