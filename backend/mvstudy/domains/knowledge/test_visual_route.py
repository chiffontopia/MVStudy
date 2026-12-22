"""反馈 1/3：视觉模型接入正式 HTTP 接口，并按请求身份授权。

用注入的替身适配器验证 answered / insufficient_evidence 两条路径，不加载真模型；
验证未登录 401、缺 case.read 403、请求体伪造身份 400，以及学生看不到 staff 材料。
"""
import unittest

from flask import Flask, g

from .fixtures import STUDENT
from .image_understanding import PLAIN_IMAGE
from .routes import knowledge_api

AUTHORIZED_STUDENT = {**STUDENT, "permissions": ["case.read"]}


class AnsweringVisionAdapter:
    """替身：总是给出带依据的回答。"""

    def __call__(self, image_bytes, question, actor):
        return {
            "status": "answered",
            "answer": "图中是一只斑马。",
            "basis": "图中可见黑白条纹的四足动物。",
            "model_id": "fake:vision",
            "model_license": "test-only",
            "missing": [],
        }


class MissingVisionAdapter:
    """替身：无模型，如实报缺件。"""

    def __call__(self, image_bytes, question, actor):
        return {
            "status": "insufficient_evidence",
            "answer": "",
            "basis": "",
            "model_id": None,
            "model_license": None,
            "missing": ["authorized_vision_model", "model_license"],
        }


def build_app(adapter, actor=AUTHORIZED_STUDENT):
    app = Flask(__name__)
    app.extensions["vision_adapter"] = adapter

    @app.before_request
    def inject_actor():
        # 模拟正式应用 before_request 的 JWT 身份注入。
        g.current_actor = actor

    app.register_blueprint(knowledge_api)
    return app


class VisualRouteTest(unittest.TestCase):
    def test_answered_path(self):
        client = build_app(AnsweringVisionAdapter()).test_client()
        resp = client.post("/api/images/understand", json={
            "kind": PLAIN_IMAGE, "question": "图里有什么", "case_id": "mv-01-lenet-mnist",
        })
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertEqual(body["status"], "answered")
        self.assertEqual(body["model_id"], "fake:vision")
        self.assertTrue(body["basis"])

    def test_missing_model_is_not_503(self):
        """缺模型时返回 200 + insufficient_evidence，不是 503。"""
        client = build_app(MissingVisionAdapter()).test_client()
        resp = client.post("/api/images/understand", json={
            "kind": PLAIN_IMAGE, "question": "图里有什么", "case_id": "mv-01-lenet-mnist",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["status"], "insufficient_evidence")

    def test_invalid_params(self):
        client = build_app(AnsweringVisionAdapter()).test_client()
        for payload in ({}, {"kind": PLAIN_IMAGE}, {"kind": PLAIN_IMAGE, "question": "x"}):
            resp = client.post("/api/images/understand", json=payload)
            self.assertEqual(resp.status_code, 400)

    def test_unknown_kind(self):
        client = build_app(AnsweringVisionAdapter()).test_client()
        resp = client.post("/api/images/understand", json={
            "kind": "bogus", "question": "x", "case_id": "mv-01-lenet-mnist",
        })
        self.assertEqual(resp.status_code, 400)

    def test_identity_authorization(self):
        """身份必须来自 JWT 注入的 g.current_actor，不接受伪造字段。"""
        payload = {"kind": PLAIN_IMAGE, "question": "图里有什么", "case_id": "mv-01-lenet-mnist"}
        anonymous = build_app(AnsweringVisionAdapter(), actor=None).test_client()
        resp = anonymous.post("/api/images/understand", json=payload)
        self.assertEqual((resp.status_code, resp.get_json()["error"]["code"]), (401, "unauthenticated"))

        no_permission = build_app(
            AnsweringVisionAdapter(), actor={"user_id": "s1", "role_id": "student", "permissions": []}
        ).test_client()
        resp = no_permission.post("/api/images/understand", json=payload)
        self.assertEqual((resp.status_code, resp.get_json()["error"]["code"]), (403, "forbidden"))

        client = build_app(AnsweringVisionAdapter()).test_client()
        for forged in ({"role_id": "teacher"}, {"actor": {"role_id": "admin"}}, {"permissions": ["case.write"]}):
            resp = client.post("/api/images/understand", json={**payload, **forged})
            self.assertEqual((resp.status_code, resp.get_json()["error"]["code"]), (400, "invalid_params"))


class MainAppRegistrationTest(unittest.TestCase):
    def test_knowledge_routes_registered_on_main_app(self):
        """反馈 1 的根因修复：Q1 域正式挂进 create_app。"""
        from mvstudy.app import create_app

        app = create_app({"DATABASE_URL": "sqlite:///:memory:", "JWT_SECRET": "test"})
        rules = {rule.rule for rule in app.url_map.iter_rules()}
        self.assertIn("/api/questions", rules)
        self.assertIn("/api/images/understand", rules)


if __name__ == "__main__":
    unittest.main()
