#!/usr/bin/env python3
"""Search and rank cases in the physical insurance case-law library."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


DIRECTION_LABELS = {
    "favorable": "有利",
    "adverse": "不利",
    "neutral": "中性",
    "unknown": "未知",
}
RELIABILITY_ORDER = {"A": 4, "B": 3, "C": 2, "D": 1}
OFFICIAL_SOURCE_MARKERS = (
    "中国裁判文书网",
    "人民法院案例库",
    "中国法院网",
    "最高人民法院",
    "法院官网",
    "人民法院报",
)
PLACEHOLDER_MARKERS = ("待确认", "XXXX", "XXX", "某地", "某法院", "不详", "未知")


def default_library() -> Path:
    return Path(__file__).resolve().parents[4] / "02-Areas" / "判例库" / "按险种"


def strip_number(name: str) -> str:
    return re.sub(r"^\d+[-_]", "", name)


def split_frontmatter(text: str) -> tuple[str, str]:
    if not text.startswith("---"):
        return "", text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return "", text
    return parts[1], parts[2]


def scalar(meta: str, *keys: str) -> str:
    for key in keys:
        match = re.search(rf"(?m)^{re.escape(key)}\s*:\s*(.*?)\s*$", meta)
        if match and match.group(1):
            return match.group(1).strip().strip('"\'')
    return ""


def extract_section(body: str, headings: tuple[str, ...]) -> str:
    names = "|".join(re.escape(name) for name in headings)
    match = re.search(rf"(?ms)^##\s*(?:{names})\s*\n+(.+?)(?=\n##|\Z)", body)
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1)).strip()


def case_context(path: Path, library: Path) -> tuple[str, str]:
    rel = path.relative_to(library)
    parts = rel.parts
    product = strip_number(parts[0]) if parts else ""
    dispute = ""
    if len(parts) > 1 and parts[1] != "判例":
        dispute = strip_number(parts[1])
    return product, dispute


def normalize_case_number(case_no: str) -> str:
    return re.sub(r"\W+", "", case_no).removesuffix("号") if case_no else ""


def is_specific_case_number(case_no: str) -> bool:
    normalized = normalize_case_number(case_no).upper()
    if not normalized or any(marker.upper() in normalized for marker in PLACEHOLDER_MARKERS):
        return False
    if "X" in normalized or "某" in normalized:
        return False
    return bool(re.search(r"\d{4}", normalized))


def is_specific_court(court: str) -> bool:
    if not court or any(marker in court for marker in PLACEHOLDER_MARKERS):
        return False
    return "法院" in court


def assess_reliability(case_no: str, court: str, source: str) -> tuple[str, bool, list[str]]:
    valid_case_no = is_specific_case_number(case_no)
    valid_court = is_specific_court(court)
    official_source = any(marker in source for marker in OFFICIAL_SOURCE_MARKERS)
    reasons = []
    reasons.append("案号可核验" if valid_case_no else "案号缺失或待确认")
    reasons.append("法院明确" if valid_court else "法院缺失或待确认")
    reasons.append("官方案源" if official_source else "案源未达到官方来源标记")
    if valid_case_no and valid_court and official_source:
        return "A", True, reasons
    if valid_case_no and valid_court:
        return "B", True, reasons
    if valid_case_no or valid_court:
        return "C", False, reasons
    return "D", False, reasons


def classify_direction(result: str, title: str, decision: str, summary: str) -> tuple[str, str]:
    primary = f"{result} {title}"
    detail = f"{decision} {summary}"

    adverse_primary = (
        r"(?:客户|投保人|被保险人|受益人|原告).{0,8}败诉",
        r"保险公司.{0,8}胜诉",
        r"拒赔.{0,6}(?:合理|成立|有据)",
        r"(?:不承担|无需承担).{0,8}保险责任",
        r"(?:驳回|不予支持).{0,8}(?:原告|投保人|被保险人|受益人).{0,8}(?:请求|诉请)",
        r"合同解除.{0,6}(?:有效|成立)",
        r"不予赔付|无需赔付",
    )
    favorable_primary = (
        r"(?:客户|投保人|被保险人|受益人|原告).{0,8}胜诉",
        r"保险公司.{0,8}败诉",
        r"(?:判赔|获赔|赔付|支付保险金|支持赔付|部分支持)",
        r"赔\s*[\d一二三四五六七八九十百千万]",
        r"拒赔.{0,6}(?:不成立|无效)",
        r"合同解除.{0,6}(?:无效|不成立)",
        r"保险公司.{0,12}(?:返还保费|继续履行|承担保险责任)",
    )
    for pattern in adverse_primary:
        if re.search(pattern, primary):
            return "adverse", f"结果字段命中：{pattern}"
    for pattern in favorable_primary:
        if re.search(pattern, primary):
            return "favorable", f"结果字段命中：{pattern}"

    if "败诉" in primary:
        return "adverse", "结果字段标记败诉"
    if "胜诉" in primary:
        return "favorable", "结果字段标记胜诉"

    for pattern in adverse_primary:
        if re.search(pattern, detail):
            return "adverse", f"裁判正文命中：{pattern}"
    for pattern in favorable_primary:
        if re.search(pattern, detail):
            return "favorable", f"裁判正文命中：{pattern}"

    if re.search(r"调解|和解|撤诉", primary):
        return "neutral", "仅标记调解、和解或撤诉，未识别明确赔付方向"
    if re.search(r"驳回上诉|维持原判|改判", primary):
        return "unknown", "仅有程序结果，无法判断原判对哪一方有利"
    return "unknown", "未识别明确裁判方向"


def keyword_mode_matches(matched_count: int, total_count: int, mode: str) -> bool:
    if total_count == 0 or mode == "rank":
        return True
    if mode == "all":
        return matched_count == total_count
    return matched_count > 0


def score_case(
    path: Path,
    library: Path,
    text: str,
    product_query: str,
    dispute_query: str,
    keywords: list[str],
) -> dict:
    meta, body = split_frontmatter(text)
    product_path, dispute_path = case_context(path, library)
    title = path.stem
    product_meta = scalar(meta, "产品类型", "产品线", "产品")
    dispute_meta = scalar(meta, "争议类型", "类型")
    case_no = scalar(meta, "案号")
    court = scalar(meta, "审理法院", "法院")
    level = scalar(meta, "审级")
    year = scalar(meta, "判决年份", "裁判年份")
    result = scalar(meta, "结果分类", "裁判结果", "判决结果", "是否改判")
    source = scalar(meta, "来源/链接", "来源/案源", "来源")
    summary = extract_section(body, ("一句话梗概", "一句话案情", "案件摘要", "案情概要"))[:220]
    decision = extract_section(body, ("裁判结果", "判决结果", "法院判决", "法院认定"))[:1200]

    score = 0.0
    reasons: list[str] = []
    product_exact = not product_query or product_query in product_path
    product_meta_match = bool(product_query and product_query in product_meta)
    dispute_hay = f"{dispute_path} {dispute_meta}"
    dispute_exact = not dispute_query or dispute_query in dispute_hay or dispute_query in title or dispute_query in meta

    if product_query:
        if product_exact:
            score += 24
            reasons.append("险种目录匹配")
        elif product_meta_match:
            score += 8
            reasons.append("仅元数据险种匹配（跨目录）")
        else:
            score -= 8
    if dispute_query:
        if dispute_exact:
            score += 30
            reasons.append("争议类型匹配")
        else:
            tokens = [t for t in re.split(r"[\s/、，,]+", dispute_query) if len(t) >= 2]
            overlap = sum(1 for token in tokens if token in dispute_hay or token in text)
            score += overlap * 5

    matched_keywords = []
    for word in keywords:
        local_score = 0
        if word in title:
            local_score += 10
        if word in meta:
            local_score += 6
        count = body.count(word)
        if count:
            local_score += min(6, 2 + count)
        if local_score:
            matched_keywords.append(word)
            score += local_score
    if matched_keywords:
        reasons.append("关键词：" + "、".join(matched_keywords))

    reliability, citable, reliability_reasons = assess_reliability(case_no, court, source)
    reliability_adjustments = {"A": 4, "B": 1, "C": -8, "D": -15}
    score += reliability_adjustments[reliability]
    reasons.append(f"可信度{reliability}级")
    direction, direction_reason = classify_direction(result, title, decision, summary)

    return {
        "score": round(score, 1),
        "title": title,
        "product": product_path or product_meta,
        "dispute": dispute_path or dispute_meta,
        "case_no": case_no,
        "court": court,
        "level": level,
        "year": year,
        "result": result,
        "source": source,
        "summary": summary,
        "matched": reasons,
        "matched_keywords": matched_keywords,
        "keyword_match_count": len(matched_keywords),
        "keyword_total": len(keywords),
        "product_exact": product_exact,
        "dispute_exact": dispute_exact,
        "direction": direction,
        "direction_label": DIRECTION_LABELS[direction],
        "direction_reason": direction_reason,
        "favorable": direction == "favorable",
        "adverse": direction == "adverse",
        "reliability": reliability,
        "reliability_reasons": reliability_reasons,
        "citable": citable,
        "path": str(path.resolve()),
    }


def iter_case_files(library: Path):
    for path in library.rglob("*.md"):
        if path.parent.name == "判例":
            yield path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="检索本地保险拒赔判例主库")
    parser.add_argument("--library", type=Path, default=default_library())
    parser.add_argument("--product", default="", help="险种，如重疾险、医疗险、意外险")
    parser.add_argument("--dispute", default="", help="争议类型，如未如实告知拒赔")
    parser.add_argument("--keywords", default="", help="空格、逗号或顿号分隔的关键词")
    parser.add_argument("--match-mode", choices=("any", "all", "rank"), default="any")
    parser.add_argument("--strict-product", action="store_true", help="只保留险种目录匹配的案例")
    parser.add_argument("--strict-dispute", action="store_true", help="只保留争议类型明确匹配的案例")
    parser.add_argument(
        "--outcome",
        choices=("all", "favorable", "adverse", "neutral", "unknown"),
        default="all",
    )
    parser.add_argument(
        "--min-reliability",
        choices=("all", "A", "B", "C", "D"),
        default="all",
        help="最低可信度；A最高，正式引用建议B",
    )
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    library = args.library.resolve()
    if not library.exists():
        print(f"判例库不存在：{library}", file=sys.stderr)
        return 2
    keywords = [w for w in re.split(r"[\s,，、;；]+", args.keywords) if w]
    results = []
    read_errors = 0
    for path in iter_case_files(library):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            read_errors += 1
            continue
        item = score_case(path, library, text, args.product, args.dispute, keywords)
        if args.strict_product and args.product and not item["product_exact"]:
            continue
        if args.strict_dispute and args.dispute and not item["dispute_exact"]:
            continue
        if not keyword_mode_matches(item["keyword_match_count"], len(keywords), args.match_mode):
            continue
        if args.outcome != "all" and item["direction"] != args.outcome:
            continue
        if args.min_reliability != "all" and RELIABILITY_ORDER[item["reliability"]] < RELIABILITY_ORDER[args.min_reliability]:
            continue
        if item["score"] > 0 or not (args.product or args.dispute or keywords):
            results.append(item)

    results.sort(key=lambda item: (-item["score"], item["title"]))
    deduplicated = []
    seen_case_numbers = set()
    for item in results:
        normalized = normalize_case_number(item["case_no"])
        if item["citable"] and normalized in seen_case_numbers:
            continue
        if item["citable"] and normalized:
            seen_case_numbers.add(normalized)
        deduplicated.append(item)
        if len(deduplicated) >= max(1, args.limit):
            break
    results = deduplicated

    payload = {"library": str(library), "read_errors": read_errors, "results": results}
    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"判例主库：{library}")
    print(f"命中候选：{len(results)}（读取错误：{read_errors}）")
    for index, item in enumerate(results, 1):
        identity = item["case_no"] or item["title"]
        details = " / ".join(filter(None, [item["court"], item["year"], item["level"], item["result"]]))
        print(f"\n{index}. [{item['score']}] {identity}")
        if details:
            print(f"   {details}")
        print(
            f"   方向：{item['direction_label']}（{item['direction_reason']}）"
            f"；可信度：{item['reliability']}级；可正式引用：{'是' if item['citable'] else '否'}"
        )
        if item["matched"]:
            print(f"   匹配：{'；'.join(item['matched'])}")
        if item["summary"]:
            print(f"   摘要：{item['summary']}")
        print(f"   文件：{item['path']}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
