#!/usr/bin/env python3
"""Regression tests for the case-library search rules."""

import unittest

from search_case_library import (
    assess_reliability,
    classify_direction,
    keyword_mode_matches,
    normalize_case_number,
)


class DirectionTests(unittest.TestCase):
    def test_favorable_maintained_award(self):
        direction, _ = classify_direction(
            "驳回上诉，维持原判（赔197000元）", "", "", ""
        )
        self.assertEqual(direction, "favorable")

    def test_favorable_mediated_payment(self):
        direction, _ = classify_direction("调解（获赔40万元）", "", "", "")
        self.assertEqual(direction, "favorable")

    def test_adverse_insurer_wins(self):
        direction, _ = classify_direction(
            "驳回原告诉讼请求，保险公司不承担保险责任", "", "", ""
        )
        self.assertEqual(direction, "adverse")

    def test_insurer_victory_overrides_generic_victory(self):
        direction, _ = classify_direction(
            "胜诉（保险公司拒赔合理）", "", "", ""
        )
        self.assertEqual(direction, "adverse")

    def test_procedural_result_without_direction_is_unknown(self):
        direction, _ = classify_direction("驳回上诉，维持原判", "", "", "")
        self.assertEqual(direction, "unknown")

    def test_plain_mediation_is_neutral(self):
        direction, _ = classify_direction("调解", "", "", "")
        self.assertEqual(direction, "neutral")


class ReliabilityTests(unittest.TestCase):
    def test_official_case_is_a(self):
        level, citable, _ = assess_reliability(
            "(2025)浙0402民初14539号",
            "浙江省嘉兴市南湖区人民法院",
            "中国裁判文书网",
        )
        self.assertEqual(level, "A")
        self.assertTrue(citable)

    def test_specific_case_without_official_source_is_b(self):
        level, citable, _ = assess_reliability(
            "(2025)浙0402民初14539号",
            "浙江省嘉兴市南湖区人民法院",
            "课程材料",
        )
        self.assertEqual(level, "B")
        self.assertTrue(citable)

    def test_pending_case_is_not_citable(self):
        level, citable, _ = assess_reliability(
            "待确认", "待确认（二审法院）", "企查查公开"
        )
        self.assertEqual(level, "D")
        self.assertFalse(citable)

    def test_placeholder_case_number_is_not_specific(self):
        level, citable, _ = assess_reliability(
            "(2019)X民终XXXX号", "某地中级人民法院", "课程材料"
        )
        self.assertEqual(level, "D")
        self.assertFalse(citable)

    def test_single_x_case_number_is_not_specific(self):
        level, citable, _ = assess_reliability(
            "(2025)陕X民终123号", "陕西省西安市中级人民法院", "课程材料"
        )
        self.assertEqual(level, "C")
        self.assertFalse(citable)


class MatchingTests(unittest.TestCase):
    def test_any_requires_one_keyword(self):
        self.assertTrue(keyword_mode_matches(1, 3, "any"))
        self.assertFalse(keyword_mode_matches(0, 3, "any"))

    def test_all_requires_every_keyword(self):
        self.assertTrue(keyword_mode_matches(3, 3, "all"))
        self.assertFalse(keyword_mode_matches(2, 3, "all"))

    def test_rank_does_not_filter(self):
        self.assertTrue(keyword_mode_matches(0, 3, "rank"))

    def test_case_number_normalization(self):
        self.assertEqual(
            normalize_case_number("(2025)浙0402民初14539号"),
            "2025浙0402民初14539",
        )


if __name__ == "__main__":
    unittest.main()
