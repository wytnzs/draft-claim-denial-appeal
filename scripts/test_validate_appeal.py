#!/usr/bin/env python3
"""Regression tests for appeal validation rules."""

import unittest

from validate_appeal import validate_text


def sample(version="待人工复核版本", body_extra="", gate_extra=""):
    return f"""# 关于模拟保险理赔案件的申诉书

> 文书版本：{version}

## 一、申诉人基本信息
- 投保人：张某

## 二、申诉请求
请求重新审核。

## 三、案件基本事实
事实见E01。

## 四、保险公司的拒赔理由
拒赔理由见E02。

## 五、申诉理由
### 申诉理由一：拒赔事实依据不足
本项事实由E01和E02证明。{body_extra}

## 六、证据目录
- E01 保险合同：证明合同关系
- E02 拒赔通知：证明拒赔理由

## 七、结论与请求
请求重新审核。

{gate_extra}
"""


class AppealValidationTests(unittest.TestCase):
    def test_review_version_passes(self):
        result = validate_text(sample())
        self.assertTrue(result["passed"])

    def test_missing_evidence_fails(self):
        result = validate_text(sample(body_extra="另见E03。"))
        self.assertFalse(result["passed"])
        self.assertTrue(any("E03" in item for item in result["errors"]))

    def test_reason_without_evidence_fails(self):
        text = sample().replace("本项事实由E01和E02证明。", "本项没有证据。")
        result = validate_text(text)
        self.assertFalse(result["passed"])
        self.assertTrue(any("未绑定证据编号" in item for item in result["errors"]))

    def test_submit_ready_requires_gates(self):
        result = validate_text(sample(version="可递交版本"))
        self.assertFalse(result["passed"])
        self.assertTrue(any("门槛声明" in item for item in result["errors"]))

    def test_submit_ready_with_gates_passes(self):
        gates = "法律核验状态：已核验\n判例核验状态：已核验\n质量检查结论：通过"
        result = validate_text(sample(version="可递交版本", gate_extra=gates))
        self.assertTrue(result["passed"])

    def test_overpromise_fails(self):
        result = validate_text(sample(body_extra="本案申诉一定成功。"))
        self.assertFalse(result["passed"])
        self.assertTrue(any("过度承诺" in item for item in result["errors"]))


if __name__ == "__main__":
    unittest.main()
