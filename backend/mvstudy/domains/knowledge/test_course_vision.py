"""Q1 图像边界：不编造图像解释，保持 tests/test_assistant_tools.py 的 503 契约。

可读但本接口不支持图像讲解时返回 503 service_unavailable；文件不可读 404。
视觉能力由正式的 /api/images/understand 提供（见 test_visual_route.py）。
"""
from __future__ import annotations

import unittest
from unittest import mock

from mvstudy.domains.knowledge import course
from mvstudy.domains.knowledge.course import QuestionError, ask_course

ACTOR = {"user_id": "s1", "role_id": "student", "classes": [{"class_id": "class-1"}]}
PARAMS = {
    "question": "图中是什么", "case_id": "mv-01-lenet-mnist", "version": 1,
    "file_id": "image-1",
}


class CourseImageBoundaryTest(unittest.TestCase):
    def test_unreadable_file_still_404(self):
        with mock.patch.object(course, "read_file", return_value=None):
            with self.assertRaises(QuestionError) as ctx:
                ask_course(object(), ACTOR, dict(PARAMS))
        self.assertEqual((ctx.exception.status, ctx.exception.code), (404, "not_found"))

    def test_readable_file_does_not_invent_explanation(self):
        fake_file = (mock.Mock(), b"\x89PNG\r\n\x1a\nfake-bytes")
        with mock.patch.object(course, "read_file", return_value=fake_file):
            with self.assertRaises(QuestionError) as ctx:
                ask_course(object(), ACTOR, dict(PARAMS))
        self.assertEqual((ctx.exception.status, ctx.exception.code), (503, "service_unavailable"))


if __name__ == "__main__":
    unittest.main()
