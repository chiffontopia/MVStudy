"""C1 真实案例导入的离线契约测试（不依赖数据库）。"""
import unittest

from .seed_course_cases import build_payloads


class SeedCourseCasesTest(unittest.TestCase):
    def test_payloads_cover_15_cases_with_correct_visibility(self):
        by_case = build_payloads()
        self.assertEqual(len(by_case), 15)
        all_ids = []
        course_count = staff_count = 0
        for case_id, payloads in by_case.items():
            self.assertEqual(len(payloads), 4, case_id)
            kinds = [p.item.kind for p in payloads]
            self.assertEqual(kinds.count("lecture"), 2, case_id)
            self.assertEqual(kinds.count("exercise"), 1, case_id)
            self.assertEqual(kinds.count("answer"), 1, case_id)
            for payload in payloads:
                self.assertEqual(payload.item.case_id, case_id)
                self.assertEqual(payload.item.version, 1)
                self.assertTrue(payload.item.content.strip())
                self.assertTrue(payload.filename.endswith(".md"))
                all_ids.append(payload.item.material_id)
                if payload.item.visibility == "staff":
                    self.assertEqual(payload.item.kind, "answer")
                    staff_count += 1
                else:
                    self.assertEqual(payload.item.visibility, "course")
                    course_count += 1
        self.assertEqual(len(set(all_ids)), 60)
        self.assertEqual((course_count, staff_count), (45, 15))


if __name__ == "__main__":
    unittest.main()
