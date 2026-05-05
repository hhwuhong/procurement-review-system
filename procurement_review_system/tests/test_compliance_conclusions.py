import unittest

from app.utils.constants import (
    COMPLIANCE_CONCLUSIONS,
    normalize_compliance_conclusion,
    resolve_compliance_conclusion_filter,
)


class ComplianceConclusionTests(unittest.TestCase):
    def test_conclusions_are_action_oriented(self):
        self.assertEqual(COMPLIANCE_CONCLUSIONS, ["符合要求", "建议修改", "建议补充", "需人工确认"])

    def test_legacy_conclusions_are_normalized(self):
        self.assertEqual(normalize_compliance_conclusion("通过"), "符合要求")
        self.assertEqual(normalize_compliance_conclusion("不通过"), "建议修改")
        self.assertEqual(normalize_compliance_conclusion("未提及"), "建议补充")
        self.assertEqual(normalize_compliance_conclusion("存疑"), "需人工确认")

    def test_filter_includes_legacy_values(self):
        self.assertEqual(resolve_compliance_conclusion_filter("建议修改"), {"建议修改", "不通过"})
        self.assertEqual(resolve_compliance_conclusion_filter("需人工确认"), {"需人工确认", "存疑"})


if __name__ == "__main__":
    unittest.main()
