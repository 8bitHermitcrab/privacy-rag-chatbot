"""신규 문서 추가(starter.document_add)와 키 교체 중 차단(data_version.write_block_reason) 검증.

탐지 모델·임베딩 API·DB 없이 돌도록 적재 단계 함수를 바꿔 끼웁니다.
"""
import unittest
from unittest.mock import MagicMock, patch

from starter import config, data_version, document_add as da


def fake_prepared():
    rows = [{"chunk_id": "NEW#0", "doc_id": "NEW", "chunk_idx": 0, "doc_type": "공지", "masked_text": "담당 <PERSON_0a1b2c3d> 연락", "tokens": ["<PERSON_0a1b2c3d>"]},
            {"chunk_id": "NEW#1", "doc_id": "NEW", "chunk_idx": 1, "doc_type": "공지", "masked_text": "번호 <PHONE_11223344>", "tokens": ["<PHONE_11223344>"]}]
    return {"rows": rows, "mapping": {"<PERSON_0a1b2c3d>": {"label": "person", "normalized": "x", "originals": {"x"}}},
            "pseudo": [{"id": "NEW", "entities": [{"label": "person"}, {"label": "phone_number"}, {"label": "person"}]}],
            "collisions": set(), "review_rows": [{"doc_id": "NEW"}], "sources": {"hybrid": 1}}


class CleanTest(unittest.TestCase):
    def test_validation_messages(self):
        with self.assertRaises(da.DocumentAddError):
            da.clean("", "본문")
        with self.assertRaises(da.DocumentAddError):
            da.clean("공지", "   \r\n  ")
        with self.assertRaises(da.DocumentAddError) as e:
            da.clean("공지", "가" * (da.MAX_TEXT + 1))
        self.assertIn("나눠서", str(e.exception))
        self.assertEqual(da.clean("  공지 ", "첫 줄\r\n둘째 줄\r"), ("공지", "첫 줄\n둘째 줄"))


class AddTest(unittest.TestCase):
    def test_blocked_during_key_rotation_does_nothing(self):
        with patch.object(da, "prepare_docs") as prep, patch.object(da, "store_mapping") as sm:
            with self.assertRaises(da.DocumentAddError) as e:
                da.add("공지", "본문", block_reason=lambda: "키 교체 중")
        self.assertEqual(str(e.exception), "키 교체 중")
        prep.assert_not_called()
        sm.assert_not_called()

    def test_add_assigns_id_and_stores_mapping_first(self):
        order = []
        cur = MagicMock()
        cur.fetchone.return_value = (4,)            # 기존 N0004 까지 있음
        conn = MagicMock()
        conn.__enter__.return_value = conn
        conn.cursor.return_value.__enter__.return_value = cur
        with patch.object(da, "prepare_docs", return_value=fake_prepared()) as prep, \
             patch.object(da, "embed", return_value=["v0", "v1"]), \
             patch.object(da, "store_mapping", side_effect=lambda m: order.append("mapping")), \
             patch.object(da.db, "rag_conn", side_effect=lambda: order.append("rag") or conn), \
             patch.object(da, "store_chunks", side_effect=lambda c, docs, rows, vecs: order.append(("chunks", docs, rows, vecs))):
            res = da.add(" 공지 ", "담당 김민호 연락 010-1234-5678", block_reason=lambda: None)
        self.assertEqual(prep.call_args.args[0][0]["text"], "담당 김민호 연락 010-1234-5678")
        self.assertEqual(order[:2], ["mapping", "rag"])          # 매핑을 청크보다 먼저 저장
        _, docs, rows, vecs = order[2]
        self.assertEqual(docs[0]["id"], "N0005")
        self.assertEqual([r["chunk_id"] for r in rows], ["N0005#0", "N0005#1"])
        self.assertEqual({r["doc_id"] for r in rows}, {"N0005"})
        self.assertEqual(vecs, ["v0", "v1"])
        lock_sql = cur.execute.call_args_list[0].args
        self.assertIn("pg_advisory_xact_lock", lock_sql[0])       # 번호 부여와 저장을 같은 잠금 안에서
        self.assertEqual(res["document_id"], "N0005")
        self.assertEqual(res["chunks"], 2)
        self.assertEqual(res["entities"], {"person": 2, "phone_number": 1})
        self.assertEqual(res["review"], 1)
        self.assertNotIn("김민호", str(res))                         # 결과에 원문이 없음
        self.assertNotIn("010-1234-5678", str(res))

    def test_next_id_format(self):
        cur = MagicMock()
        cur.fetchone.return_value = (0,)
        self.assertEqual(da.next_id(cur), "N0001")
        cur.fetchone.return_value = (12345,)
        self.assertEqual(da.next_id(cur), "N12346")


class BlockReasonTest(unittest.TestCase):
    def engine(self, rows):
        c = MagicMock()
        c.exec_driver_sql.return_value.fetchall.return_value = rows
        e = MagicMock()
        e.connect.return_value.__enter__.return_value = c
        return e

    def test_states(self):
        with patch.object(config, "DATA_VERSION", "v1"):
            self.assertIsNone(data_version.write_block_reason(self.engine([("v1", "ACTIVE")])))
            self.assertIn("준비 중", data_version.write_block_reason(self.engine([("v1", "ACTIVE"), ("v2", "BUILDING")])))
            self.assertIn("준비 중", data_version.write_block_reason(self.engine([("v1", "ACTIVE"), ("v2", "READY")])))
            self.assertIn("전환 중", data_version.write_block_reason(self.engine([("v1", "ACTIVE"), ("v2", "ACTIVE")])))
        with patch.object(config, "DATA_VERSION", "v2"):
            self.assertIsNone(data_version.write_block_reason(self.engine([("v1", "RETIRED"), ("v2", "ACTIVE")])))
            self.assertIn("사용 중(ACTIVE)", data_version.write_block_reason(self.engine([("v1", "ACTIVE")])))


if __name__ == "__main__":
    unittest.main()
