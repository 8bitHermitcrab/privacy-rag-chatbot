"""탐지 검토 대기열(rag.detect_review) — 관리자 화면 '탐지 검토'.

적재할 때 두 탐지기(하이브리드·V6) 중 한쪽만 잡은 구간과, V6 가 문서 전체 검토를 요청한 문서를 1행씩 남깁니다.
- 그 구간은 이미 가려서 적재했습니다. 이 표는 '정말 개인정보였는지·종류가 맞는지'를 사람이 판정한 기록입니다.
- 원문은 저장하지 않습니다. 구간이 바뀐 토큰과 원문 위치(start_pos·end_pos, 숫자)만 둡니다.
- 판정(decision): keep(맞게 가림) · not_pii(개인정보 아님) · relabel(종류가 다름, new_label) · issue(문서 단위 문제 있음)
- 판정은 기록·내보내기용입니다(탐지기 개선 근거). 가명 본문을 바로 바꾸지는 않습니다.
- 적재 계정(rag_user)이 소유합니다. doc_id·decided_by 는 계정 분리 설계상 논리 참조입니다.
"""
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('''CREATE TABLE rag.detect_review (
        review_id bigint GENERATED ALWAYS AS IDENTITY CONSTRAINT detect_review_pkey PRIMARY KEY,
        data_version text NOT NULL DEFAULT 'v1' CONSTRAINT detect_review_version_check CHECK (data_version ~ '^v[1-9][0-9]{0,2}$'),
        doc_id text NOT NULL CONSTRAINT detect_review_doc_check CHECK (btrim(doc_id) <> ''),
        source text NOT NULL CONSTRAINT detect_review_source_check CHECK (source IN ('v6_only','hybrid_only','v6_review_required')),
        label text,
        token text CONSTRAINT detect_review_token_check CHECK (token IS NULL OR token ~ '^<[A-Z]+_[0-9a-f]{8}>$'),
        start_pos integer,
        end_pos integer,
        status text NOT NULL DEFAULT 'PENDING' CONSTRAINT detect_review_status_check CHECK (status IN ('PENDING','DECIDED')),
        decision text CONSTRAINT detect_review_decision_check CHECK (decision IN ('keep','not_pii','relabel','issue')),
        new_label text,
        note text CONSTRAINT detect_review_note_check CHECK (note IS NULL OR length(note) <= 500),
        decided_by bigint,
        decided_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT detect_review_decided_check CHECK ((status = 'DECIDED') = (decision IS NOT NULL)),
        CONSTRAINT detect_review_relabel_check CHECK (decision IS DISTINCT FROM 'relabel' OR new_label IS NOT NULL),
        CONSTRAINT detect_review_doc_level_check CHECK ((source = 'v6_review_required') = (token IS NULL)),
        CONSTRAINT detect_review_decision_kind_check CHECK (decision IS NULL OR CASE WHEN source = 'v6_review_required'
            THEN decision IN ('keep','issue') ELSE decision IN ('keep','not_pii','relabel') END)
    )''')
    op.execute('''CREATE UNIQUE INDEX ux_detect_review_item ON rag.detect_review
        (data_version, doc_id, source, (COALESCE(token, '')), (COALESCE(label, '')))''')
    op.execute("CREATE INDEX ix_detect_review_pending ON rag.detect_review (data_version, status)")
    op.execute('ALTER TABLE rag.detect_review OWNER TO rag_user')


def downgrade():
    op.execute('DROP TABLE IF EXISTS rag.detect_review')
