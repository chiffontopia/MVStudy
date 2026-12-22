"""21 号票第 5 步：一次回答只记一次 question.answered 事件。

契约来源：interfaces.md E1（单一生产方 5 号、event_id 去重、补发复用原 event_id）。
"""
import unittest

from ..analytics import record_event
from .fixtures import COURSE_MATERIALS, STUDENT
from .service import answer_question

try:
    from .answer_events import answer_with_event, make_answer_event
except ImportError:  # TDD 红灯：模块尚未实现
    answer_with_event = None
    make_answer_event = None


class AnswerEventTest(unittest.TestCase):
    def setUp(self):
        self.store: dict = {}

    def test_同一次回答重放只记一次事件(self):
        # 服务端为这一次提问生成一次 event_id；重试/补发都复用它
        event_id = "q-answer-001"
        kwargs = dict(
            question="高阈值的作用", materials=COURSE_MATERIALS, actor=STUDENT,
            event_id=event_id, store=self.store, retriever="keyword",
            class_id="class-a", occurred_at="2026-12-02T21:00:00Z",
        )
        first = answer_with_event(**kwargs)
        second = answer_with_event(**kwargs)  # 同一 event_id 重放

        self.assertEqual(first["status"], "answered")
        self.assertEqual(second["status"], "answered")
        self.assertEqual(len(self.store), 1, "同一回答只能记一条事件")
        self.assertTrue(first["event"]["inserted"])
        self.assertFalse(second["event"]["inserted"], "重放不重复计数")

    def test_事件内容符合E1且不泄露题目与答案原文(self):
        result = answer_question("高阈值的作用", COURSE_MATERIALS, STUDENT, retriever="keyword")
        event = make_answer_event(
            result, STUDENT, event_id="q-answer-002",
            class_id="class-a", occurred_at="2026-12-02T21:00:00Z",
        )
        stored = record_event(event, self.store)

        self.assertTrue(stored["inserted"])
        row = self.store["q-answer-002"]
        self.assertEqual(row["type"], "question.answered")
        self.assertEqual(row["status"], "answered")
        self.assertEqual(row["user_id"], "s1")
        self.assertEqual(row["class_id"], "class-a")
        # E1 只存最少元信息：题目、答案、材料原文都不能进事件
        self.assertNotIn("question", row)
        self.assertNotIn("answer", row)
        self.assertNotIn("citations", row)

    def test_无依据回答也记事件且状态为insufficient_evidence(self):
        result = answer_question("量子纠缠的哲学意义", COURSE_MATERIALS, STUDENT, retriever="keyword")
        self.assertEqual(result["status"], "insufficient_evidence")
        answer_with_event(
            question="量子纠缠的哲学意义", materials=COURSE_MATERIALS, actor=STUDENT,
            event_id="q-answer-003", store=self.store, retriever="keyword",
            class_id="class-a", occurred_at="2026-12-02T21:00:00Z",
        )
        self.assertEqual(self.store["q-answer-003"]["status"], "insufficient_evidence")


if __name__ == "__main__":
    unittest.main()
