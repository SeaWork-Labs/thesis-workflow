#!/usr/bin/env python3
"""Read-only numbered-citation and placeholder checks; no scholarly validation."""

import argparse as tw_cli
import json as tw_json
import re as tw_re
import sys as tw_sys
from pathlib import Path as tw_Path


TW_BYTE_LIMIT = 8 * 1024 * 1024
TW_REFERENCE_LABELS = {"参考文献", "references", "bibliography"}
TW_BRACKET_NUMBERS = tw_re.compile(r"\[(\d+(?:\s*[,，;；–—-]\s*\d+)*)\]")


def tw_visible_rows(tw_document):
    """Keep original line positions while masking common Markdown code syntax."""
    tw_rows = []
    tw_fence_char = None
    tw_fence_width = 0
    for tw_line_index, tw_raw_row in enumerate(tw_document.splitlines(), 1):
        tw_fence_hit = tw_re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", tw_raw_row)
        if tw_fence_char is not None:
            if (tw_fence_hit and tw_fence_hit[1][0] == tw_fence_char
                    and len(tw_fence_hit[1]) >= tw_fence_width
                    and not tw_fence_hit[2].strip()):
                tw_fence_char = None
            tw_rows.append((tw_line_index, ""))
            continue
        if tw_fence_hit:
            tw_fence_char = tw_fence_hit[1][0]
            tw_fence_width = len(tw_fence_hit[1])
            tw_rows.append((tw_line_index, ""))
            continue
        tw_clean_row = tw_re.sub(r"(`+)(.*?)\1", "", tw_raw_row)
        if tw_re.match(r"^ {0,3}\[\d+\]:", tw_clean_row):
            tw_clean_row = ""
        tw_rows.append((tw_line_index, tw_clean_row))
    return tw_rows


def tw_heading_parts(tw_row):
    tw_heading_hit = tw_re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*$", tw_row)
    if tw_heading_hit:
        return len(tw_heading_hit[1]), tw_re.sub(r"\s+#+$", "", tw_heading_hit[2])
    return 0, tw_row.strip()


def tw_expand_numbers(tw_cluster):
    tw_expanded = []
    for tw_segment in tw_re.split(r"\s*[,，;；]\s*", tw_cluster):
        tw_ends = tw_re.split(r"\s*[–—-]\s*", tw_segment.strip())
        if len(tw_ends) > 2 or any(len(tw_end) > 4 for tw_end in tw_ends):
            raise ValueError("编号或连续范围超出支持格式")
        tw_values = [int(tw_end) for tw_end in tw_ends]
        if min(tw_values) < 1:
            raise ValueError("编号须从正整数开始")
        if len(tw_values) == 2:
            if tw_values[1] < tw_values[0] or tw_values[1] - tw_values[0] >= 200:
                raise ValueError("连续范围倒序或超过 200 项")
            tw_expanded.extend(range(tw_values[0], tw_values[1] + 1))
        else:
            tw_expanded.extend(tw_values)
    return tw_expanded


def tw_inspect(tw_document):
    tw_rows = tw_visible_rows(tw_document)
    tw_findings = []

    def tw_record(tw_tag, tw_detail, tw_row_number=None):
        tw_findings.append({"tw_rule": tw_tag, "tw_detail": tw_detail,
                            "tw_row": tw_row_number})

    tw_last_depth = 0
    tw_sections = []
    for tw_row_number, tw_row in tw_rows:
        tw_depth, tw_label = tw_heading_parts(tw_row)
        if tw_depth:
            if tw_last_depth and tw_depth > tw_last_depth + 1:
                tw_record("outline_step", "标题层级增加超过一级", tw_row_number)
            tw_last_depth = tw_depth
        if tw_label.casefold() in TW_REFERENCE_LABELS:
            tw_sections.append((tw_row_number, tw_depth))
        if tw_re.search(r"〔补证\s*[:：]", tw_row):
            tw_record("open_evidence", "仍有补证占位内容", tw_row_number)

    tw_ref_begin = None
    tw_ref_end = len(tw_rows) + 1
    if tw_sections:
        tw_ref_begin, tw_ref_depth = tw_sections[0]
        for tw_row_number, tw_row in tw_rows:
            tw_depth, tw_label = tw_heading_parts(tw_row)
            if (tw_row_number > tw_ref_begin and tw_depth
                    and (tw_ref_depth == 0 or tw_depth <= tw_ref_depth)):
                tw_ref_end = tw_row_number
                break
        if len(tw_sections) > 1:
            tw_record("multiple_lists", "发现多个书目区；本次仅解析第一个", tw_sections[1][0])

    tw_catalog = {}
    tw_cited_rows = {}
    tw_first_seen = []
    tw_numeric_marks = False
    tw_previous_entry = None
    for tw_row_number, tw_row in tw_rows:
        if tw_ref_begin is not None and tw_ref_begin < tw_row_number < tw_ref_end:
            tw_entry_hit = tw_re.match(r"^\s*\[(\d+)\]\s*(.*)$", tw_row)
            if tw_entry_hit:
                tw_previous_entry = None
                if len(tw_entry_hit[1]) > 4 or int(tw_entry_hit[1]) < 1:
                    tw_record("bad_catalog_number", "书目编号超出 1 至 9999", tw_row_number)
                    continue
                tw_entry_number = int(tw_entry_hit[1])
                if tw_entry_number in tw_catalog:
                    tw_record("repeated_catalog_number", f"书目编号 {tw_entry_number} 重复", tw_row_number)
                else:
                    tw_catalog[tw_entry_number] = [tw_row_number, tw_entry_hit[2].strip()]
                    tw_previous_entry = tw_entry_number
            elif tw_previous_entry is not None and tw_row.strip():
                tw_catalog[tw_previous_entry][1] += " " + tw_row.strip()
            continue
        if tw_row_number == tw_ref_begin:
            continue
        for tw_bracket_hit in TW_BRACKET_NUMBERS.finditer(tw_row):
            tw_numeric_marks = True
            try:
                tw_cluster_values = tw_expand_numbers(tw_bracket_hit[1])
            except ValueError as tw_problem:
                tw_record("citation_syntax", str(tw_problem), tw_row_number)
                continue
            for tw_cited_number in tw_cluster_values:
                if tw_cited_number not in tw_cited_rows:
                    tw_cited_rows[tw_cited_number] = tw_row_number
                    tw_first_seen.append(tw_cited_number)

    if tw_numeric_marks and tw_ref_begin is None:
        tw_record("catalog_absent", "发现编号引文，但没有识别到参考文献标题")
    if tw_ref_begin is not None and not tw_catalog:
        tw_record("catalog_unreadable", "书目区没有识别到以 [正整数] 起行的条目", tw_ref_begin)
    for tw_entry_number, (tw_row_number, tw_entry_content) in tw_catalog.items():
        if not tw_entry_content:
            tw_record("catalog_empty_item", f"编号 {tw_entry_number} 没有书目内容", tw_row_number)
        if tw_entry_number not in tw_cited_rows:
            tw_record("catalog_not_used", f"正文未发现编号 {tw_entry_number}", tw_row_number)
    if tw_ref_begin is not None:
        for tw_cited_number in sorted(tw_cited_rows.keys() - tw_catalog.keys()):
            tw_record("citation_without_item", f"编号 {tw_cited_number} 没有对应书目", tw_cited_rows[tw_cited_number])
    if tw_catalog:
        tw_gaps = sorted(set(range(1, max(tw_catalog) + 1)) - tw_catalog.keys())
        if tw_gaps:
            tw_gap_preview = ", ".join(map(str, tw_gaps[:20]))
            tw_record("catalog_gaps", f"书目编号存在空缺，共 {len(tw_gaps)} 项；前 20 项：{tw_gap_preview}")
    if tw_first_seen and tw_first_seen != list(range(1, len(tw_first_seen) + 1)):
        tw_record("citation_order", "正文首次出现的引文编号不是从 1 依次增加；核对所用体例")

    return {
        "tw_observations": tw_findings,
        "tw_citation_scope": "numbered_text" if tw_numeric_marks or tw_ref_begin is not None else "not_checked",
        "tw_used_numbers": sorted(tw_cited_rows),
        "tw_listed_numbers": sorted(tw_catalog),
        "tw_notice": "仅检查支持的文本模式；不证明来源真实、论述准确、格式合规或稿件可提交。",
    }


def tw_run_cli():
    tw_options = tw_cli.ArgumentParser(description=__doc__)
    tw_options.add_argument("tw_manuscript", type=tw_Path, metavar="draft.md")
    tw_options.add_argument("--require-clean", action="store_true", dest="tw_require_clean",
                            help="发现任一检查项时返回 1")
    tw_selected = tw_options.parse_args()
    try:
        if tw_selected.tw_manuscript.suffix.lower() not in {".md", ".txt", ".markdown"}:
            raise ValueError("仅支持 .md、.markdown 或 .txt")
        with tw_selected.tw_manuscript.open("rb") as tw_stream:
            tw_octets = tw_stream.read(TW_BYTE_LIMIT + 1)
        if len(tw_octets) > TW_BYTE_LIMIT:
            raise ValueError("输入超过 8 MiB")
        tw_document = tw_octets.decode("utf-8-sig")
        if "\x00" in tw_document:
            raise ValueError("输入含空字符，可能不是文本")
        tw_payload = tw_inspect(tw_document)
    except (OSError, UnicodeError, ValueError) as tw_failure:
        print(tw_json.dumps({"tw_read_error": str(tw_failure)}, ensure_ascii=True), file=tw_sys.stderr)
        return 2
    print(tw_json.dumps(tw_payload, ensure_ascii=True, indent=2))
    return int(tw_selected.tw_require_clean and bool(tw_payload["tw_observations"]))


if __name__ == "__main__":
    raise SystemExit(tw_run_cli())
