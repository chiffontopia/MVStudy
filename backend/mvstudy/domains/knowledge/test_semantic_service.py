"""反馈 2：正式问答默认走语义检索（不再是关键词）。

用注入的假嵌入器验证语义路径被真正调用，避免加载 6-7GB 模型；
同时验证权限过滤先于打分、无依据题阈值拒绝、retriever 留痕。
"""
import unittest
from unittest import mock

from flask import Flask

from .fixtures import COURSE_MATERIALS, STUDENT, TEACHER
from .models import Material
from .routes import knowledge_api
from .service import DEFAULT_RETRIEVER, answer_question


class FakeEmbedder:
    """可控假嵌入器：主题文本给同向向量，无依据问题给零向量（余弦为 0）。"""

    model_id = "fake:semantic"

    def __init__(self):
        self.calls = []

    def embed(self, text):
        self.calls.append(text)
        hits = ("高阈值", "边缘", "双阈值", "canny", "滤波", "降噪")
        if any(k in text for k in hits):
            return (1.0, 0.0)
        # 无关文本（如"量子纠缠"）给零向量：归一后余弦为 0，必被阈值拒绝。
        return (0.0, 0.0)


class SemanticServiceTest(unittest.TestCase):
    def test_default_retriever_is_semantic(self):
        self.assertEqual(DEFAULT_RETRIEVER, "semantic")

    def test_answer_uses_semantic_path_with_injected_embedder(self):
        """默认路径调用语义检索：注入的 embedder 收到查询文本。"""
        import mvstudy.domains.knowledge.semantic_service as ss

        fake = FakeEmbedder()
        orig_embedder, orig_cache = ss._EMBEDDER, dict(ss._INDEX_CACHE)
        try:
            ss._EMBEDDER = fake
            ss._INDEX_CACHE.clear()
            result = answer_question("高阈值的作用", COURSE_MATERIALS, STUDENT)
            self.assertEqual(result["status"], "answered")
            self.assertEqual(result["retriever"], "semantic")
            self.assertTrue(fake.calls, "语义嵌入器应收到查询文本")
        finally:
            ss._EMBEDDER, ss._INDEX_CACHE = orig_embedder, orig_cache

    def test_no_basis_rejected_by_threshold(self):
        """无依据题：所有片段相似度低于阈值，正确拒绝。"""
        import mvstudy.domains.knowledge.semantic_service as ss

        fake = FakeEmbedder()
        orig_embedder, orig_cache = ss._EMBEDDER, dict(ss._INDEX_CACHE)
        try:
            ss._EMBEDDER = fake
            ss._INDEX_CACHE.clear()
            result = answer_question("量子纠缠的哲学意义", COURSE_MATERIALS, STUDENT)
            self.assertEqual(result["status"], "insufficient_evidence")
        finally:
            ss._EMBEDDER, ss._INDEX_CACHE = orig_embedder, orig_cache

    def test_staff_answer_not_visible_to_student(self):
        """权限过滤先于打分：学生检索不会命中 staff 答案片段。"""
        import mvstudy.domains.knowledge.semantic_service as ss

        fake = FakeEmbedder()
        orig_embedder, orig_cache = ss._EMBEDDER, dict(ss._INDEX_CACHE)
        try:
            ss._EMBEDDER = fake
            ss._INDEX_CACHE.clear()
            result = answer_question("高阈值", COURSE_MATERIALS, STUDENT)
            for citation in result["citations"]:
                self.assertNotEqual(citation["material_id"], "m-answer")
        finally:
            ss._EMBEDDER, ss._INDEX_CACHE = orig_embedder, orig_cache

    def test_missing_model_falls_back_to_keyword(self):
        """无模型时不打 500：降级关键词检索并在结果里如实留痕。"""
        import mvstudy.domains.knowledge.semantic_service as ss

        orig_embedder, orig_cache = ss._EMBEDDER, dict(ss._INDEX_CACHE)
        try:
            ss._EMBEDDER = None
            ss._INDEX_CACHE.clear()
            with mock.patch.object(ss, "get_embedder", side_effect=ss.SemanticModelUnavailable("no weights")):
                result = answer_question("高阈值的作用", COURSE_MATERIALS, STUDENT)
            self.assertEqual(result["status"], "answered")
            self.assertEqual(result["retriever"], "keyword")
            self.assertTrue(result["citations"])
        finally:
            ss._EMBEDDER, ss._INDEX_CACHE = orig_embedder, orig_cache

    def test_index_cache_is_isolated_by_case_version_and_content(self):
        """缓存键不得用 id(materials)：同一列表对象换案例/版本/正文必须失效。"""
        import mvstudy.domains.knowledge.semantic_service as ss

        class TopicEmbedder:
            model_id = "fake:topic"

            def embed(self, text):
                if "高阈值" in text:
                    return (1.0, 0.0)
                if "量子" in text:
                    return (0.0, 1.0)
                return (0.0, 0.0)

        orig_embedder, orig_cache = ss._EMBEDDER, dict(ss._INDEX_CACHE)
        try:
            ss._EMBEDDER = TopicEmbedder()
            ss._INDEX_CACHE.clear()
            # 故意复用同一个 list 对象，id(materials) 始终相同。
            materials = [Material("m-a", "case-a", 1, "lecture", "A", "course", "高阈值决定起头")]
            first = answer_question("高阈值", materials, STUDENT, case_id="case-a", version=1)
            self.assertEqual(first["status"], "answered")
            self.assertEqual(first["citations"][0]["material_id"], "m-a")

            # 换案例/版本 + 换正文：旧索引绝不能被复用，否则会串出上一版答案。
            materials[:] = [Material("m-b", "case-b", 2, "lecture", "B", "course", "量子纠缠")]
            second = answer_question("高阈值", materials, STUDENT, case_id="case-b", version=2)
            self.assertEqual(second["status"], "insufficient_evidence")
            self.assertEqual(second["citations"], [])
            self.assertEqual(len(ss._INDEX_CACHE), 2)
        finally:
            ss._EMBEDDER, ss._INDEX_CACHE = orig_embedder, orig_cache


class SemanticRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Flask(__name__)
        cls.app.extensions["knowledge_materials"] = COURSE_MATERIALS
        cls.app.extensions["knowledge_actor"] = STUDENT
        # 路由默认 semantic；用 app 覆盖为 keyword 验证可注入降级。
        cls.app.extensions["knowledge_retriever"] = "keyword"
        cls.app.register_blueprint(knowledge_api)
        cls.client = cls.app.test_client()

    def test_http_injects_keyword_retriever(self):
        response = self.client.post("/api/questions", json={"question": "高阈值的作用"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["retriever"], "keyword")

    def test_retriever_default_is_semantic_without_override(self):
        """未覆盖时路由应走默认语义（不设 knowledge_retriever）。"""
        app = Flask(__name__)
        app.extensions["knowledge_materials"] = COURSE_MATERIALS
        app.extensions["knowledge_actor"] = STUDENT
        import mvstudy.domains.knowledge.semantic_service as ss

        fake = FakeEmbedder()
        orig_embedder, orig_cache = ss._EMBEDDER, dict(ss._INDEX_CACHE)
        try:
            ss._EMBEDDER = fake
            ss._INDEX_CACHE.clear()
            app.register_blueprint(knowledge_api)
            resp = app.test_client().post("/api/questions", json={"question": "高阈值的作用"})
            self.assertEqual(resp.get_json()["retriever"], "semantic")
        finally:
            ss._EMBEDDER, ss._INDEX_CACHE = orig_embedder, orig_cache


if __name__ == "__main__":
    unittest.main()
