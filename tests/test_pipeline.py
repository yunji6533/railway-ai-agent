import unittest

from app.question_parser import parse_question, apply_conversation_context
from app.rag.rag_retriever import RagRetriever


class QuestionParserTest(unittest.TestCase):
    # 부재와 균열폭 추출을 검증하는 함수
    def test_parse_psc_girder_width(self):
        parsed = parse_question("PSC 거더에서 0.4mm 균열이 발견됐습니다.")

        self.assertEqual(parsed.component_type, "PSC_GIRDER")
        self.assertEqual(parsed.width_mm, 0.4)
        self.assertTrue(parsed.measurable)

    # 전체 질문 목록 요청 의도를 검증하는 함수
    def test_parse_question_history_request(self):
        parsed = parse_question("현재까지 한 질문들 정리해서 전부 보여줘")

        self.assertEqual(parsed.intent, "question_history")

    def test_history_inherits_location(self):
        previous = [{"location": "P4", "component_type": "PIER", "width_mm": 0.2}]
        follow = parse_question("같은 위치의 균열 폭은 0.3mm")
        result = apply_conversation_context(follow, previous)
        self.assertEqual((result.component_type, result.location), ("PIER", "P4"))
        self.assertEqual(result.width_mm, 0.3)

    def test_other_component_not_used_as_evidence(self):
        docs = [{"id": "x", "title": "가상 교각 자료", "category": "component_threshold",
                 "component": "교각", "keywords": ["균열"]}]
        retriever = RagRetriever(docs)
        self.assertEqual(retriever.retrieve("균열", "PIER", "component_threshold"), docs)
        self.assertEqual(retriever.retrieve("균열", "RC_DECK", "component_threshold"), [])

    def test_evidence_order_is_stable(self):
        retriever = RagRetriever([{"id": key, "title": "부재 관측"} for key in ("c", "a", "b")])
        self.assertEqual([doc["id"] for doc in retriever.retrieve("관측", top_k=2)], ["a", "b"])
        self.assertEqual(retriever.retrieve("관측", top_k=0), [])

    def test_missing_and_unregistered_components_do_not_borrow_thresholds(self):
        docs = [{"id": "doc", "component": "교각", "category": "component_threshold",
                 "title": "교각 균열"}]
        search = RagRetriever(docs)
        for part in ("OTHER", "", None):
            with self.subTest(part=part):
                self.assertEqual(search.retrieve("균열", part, "component_threshold"), [])
        self.assertEqual(search.retrieve("균열", "OTHER"), [])
        self.assertEqual(search.retrieve("균열"), docs)
