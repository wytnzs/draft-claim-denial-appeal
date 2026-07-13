#!/usr/bin/env python3
"""Validate structure, evidence references, and version gates of an appeal package."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


VERSIONS = ("分析初稿", "待人工复核版本", "可递交版本")
REQUIRED_SECTIONS = (
    "一、申诉人基本信息",
    "二、申诉请求",
    "三、案件基本事实",
    "四、保险公司的拒赔理由",
    "五、申诉理由",
    "六、证据目录",
    "七、结论与请求",
)
PLACEHOLDER_PATTERNS = (
    r"\{\{.+?\}\}",
    r"\[待(?:补|核实)[^\]]*\]",
    r"未提供",
    r"存在矛盾",
)
OVERPROMISE_PATTERNS = (
    r"申诉一定成功",
    r"必然(?:赔付|胜诉|成功)",
    r"保险公司必须赔付",
    r"百分之百(?:赔付|成功|胜诉)",
)


def find_version(text: str) -> str:
    match = re.search(r"文书版本\s*[：:]\s*(分析初稿|待人工复核版本|可递交版本)", text)
    return match.group(1) if match else ""


def section_exists(text: str, title: str) -> bool:
    return bool(re.search(rf"(?m)^#{{2,6}}\s*{re.escape(title)}\s*$", text))


def evidence_definitions(text: str) -> list[str]:
    return re.findall(r"(?m)^\s*[-*]\s*(E\d{2})\b", text)


def evidence_references_before_directory(text: str) -> set[str]:
    match = re.search(r"(?m)^#{2,6}\s*六、证据目录\s*$", text)
    scope = text[: match.start()] if match else text
    return set(re.findall(r"(?<![A-Za-z0-9])E\d{2}(?!\d)", scope))


def appeal_reason_blocks(text: str) -> list[str]:
    pattern = (
        r"(?ms)^#{2,6}\s*申诉理由[一二三四五六七八九十\d]+[：:].*?"
        r"(?=^#{2,6}\s*申诉理由[一二三四五六七八九十\d]+[：:]|"
        r"^#{2,6}\s*六、证据目录\s*$|\Z)"
    )
    return re.findall(pattern, text)


def validate_text(text: str) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    version = find_version(text)
    if not version:
        errors.append("缺少有效的文书版本标记")
    elif version not in VERSIONS:
        errors.append(f"未知文书版本：{version}")

    for section in REQUIRED_SECTIONS:
        if not section_exists(text, section):
            errors.append(f"缺少申诉书章节：{section}")

    definitions = evidence_definitions(text)
    definition_set = set(definitions)
    duplicate_definitions = sorted({item for item in definitions if definitions.count(item) > 1})
    if duplicate_definitions:
        errors.append("证据编号重复定义：" + "、".join(duplicate_definitions))
    if not definitions:
        errors.append("证据目录未定义任何E编号")

    references = evidence_references_before_directory(text)
    missing_definitions = sorted(references - definition_set)
    if missing_definitions:
        errors.append("正文引用但证据目录不存在：" + "、".join(missing_definitions))
    unused_definitions = sorted(definition_set - references)
    if unused_definitions:
        warnings.append("证据目录已列但正文未引用：" + "、".join(unused_definitions))

    reason_blocks = appeal_reason_blocks(text)
    if not reason_blocks:
        errors.append("未识别到任何“申诉理由一/二……”段落")
    for index, block in enumerate(reason_blocks, 1):
        if not re.search(r"(?<![A-Za-z0-9])E\d{2}(?!\d)", block):
            errors.append(f"第{index}项申诉理由未绑定证据编号")

    for pattern in OVERPROMISE_PATTERNS:
        if re.search(pattern, text):
            errors.append(f"存在过度承诺表述：{pattern}")

    unresolved = []
    for pattern in PLACEHOLDER_PATTERNS:
        if re.search(pattern, text):
            unresolved.append(pattern)
    if unresolved:
        message = "存在待补、待核实、未提供、矛盾或模板占位内容"
        if version == "可递交版本":
            errors.append(message + "，不得标记为可递交版本")
        else:
            warnings.append(message)

    if version == "可递交版本":
        required_gates = (
            "法律核验状态：已核验",
            "判例核验状态：已核验",
            "质量检查结论：通过",
        )
        for gate in required_gates:
            if gate not in text:
                errors.append(f"可递交版本缺少门槛声明：{gate}")

    return {
        "version": version or "未识别",
        "passed": not errors,
        "errors": errors,
        "warnings": warnings,
        "evidence_defined": sorted(definition_set),
        "evidence_referenced": sorted(references),
        "appeal_reason_count": len(reason_blocks),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="检查保险拒赔申诉书结构和版本门槛")
    parser.add_argument("file", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.file.exists():
        print(f"文件不存在：{args.file}", file=sys.stderr)
        return 2
    text = args.file.read_text(encoding="utf-8-sig", errors="replace")
    result = validate_text(text)
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"文书版本：{result['version']}")
        print(f"检查结论：{'通过' if result['passed'] else '未通过'}")
        print(f"申诉理由数量：{result['appeal_reason_count']}")
        print(f"已定义证据：{len(result['evidence_defined'])}")
        for error in result["errors"]:
            print(f"[错误] {error}")
        for warning in result["warnings"]:
            print(f"[提示] {warning}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
