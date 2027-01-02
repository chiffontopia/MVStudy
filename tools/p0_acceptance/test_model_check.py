"""The #34 probe can only gather each question's pre-approved sources."""

from model_check import CASES, teaching_inputs


def test_mapping_cannot_read_a_different_section_or_another_course():
    case = next(case for case in CASES if case["id"] == "03")
    decision = {"intents": [{"tool": "read_course"}], "selected": ["10", "01", "07"],
                "locators": {"10": "让低对比度仪表更容易读", "01": "对照结果"}}
    messages, _ = teaching_inputs(case, decision)
    assert decision["teaching_sections"] == {"10": ["让低对比度仪表更容易读"]}
    assert len(messages) == 2
    assert messages[-1]["content"] == case["question"]
