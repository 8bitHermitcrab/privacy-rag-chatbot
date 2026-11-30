"""탐지 검토: V6 문서 검토 이유와 가명 본문 위치 (rag.detect_review 칸 추가).

V6 가 문서 전체 확인을 요청할 때(REVIEW_REQUIRED) 함께 주는 검토 이유(issues)를 이유마다 1행으로 남깁니다.
- issue_code  : V6 이유 코드 (예: possible_uncovered_name_suffix, review_trailing_postcode, entity_touches_chunk_edge)
- issue_detail: 규칙 이름·버린 라벨 등 부가 정보 (원문 없음)
- masked_start·masked_end: 가명 본문 기준 위치. 화면이 원문 없이 문제 자리를 표시하는 데 씁니다.
같은 문서에 이유가 여러 개일 수 있어 중복 방지 기준에 이유 코드와 위치를 더합니다.
"""
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('ALTER TABLE rag.detect_review ADD COLUMN issue_code text, ADD COLUMN issue_detail text, '
               'ADD COLUMN masked_start integer, ADD COLUMN masked_end integer')
    op.execute('DROP INDEX rag.ux_detect_review_item')
    op.execute('''CREATE UNIQUE INDEX ux_detect_review_item ON rag.detect_review
        (data_version, doc_id, source, (COALESCE(token, '')), (COALESCE(label, '')),
         (COALESCE(issue_code, '')), (COALESCE(start_pos, -1)))''')


def downgrade():
    op.execute('DROP INDEX rag.ux_detect_review_item')
    op.execute("DELETE FROM rag.detect_review a USING rag.detect_review b WHERE a.review_id > b.review_id "
               "AND a.data_version=b.data_version AND a.doc_id=b.doc_id AND a.source=b.source "
               "AND COALESCE(a.token,'')=COALESCE(b.token,'') AND COALESCE(a.label,'')=COALESCE(b.label,'')")
    op.execute('''CREATE UNIQUE INDEX ux_detect_review_item ON rag.detect_review
        (data_version, doc_id, source, (COALESCE(token, '')), (COALESCE(label, '')))''')
    op.execute('ALTER TABLE rag.detect_review DROP COLUMN issue_code, DROP COLUMN issue_detail, '
               'DROP COLUMN masked_start, DROP COLUMN masked_end')
