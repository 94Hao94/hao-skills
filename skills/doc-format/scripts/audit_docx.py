#!/usr/bin/env python3
"""Audit a generated .docx deliverable against doc-format and doc-delivery checks.

Pure Python 3.10+ standard library for all structural, width, style, color,
ID, empty-cell, and banned-word checks, plus an optional python-docx open check
when python-docx is installed in the environment.
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import re
import sys
import zipfile
import xml.etree.ElementTree as ET


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DC_NS = "http://purl.org/dc/elements/1.1/"
NS = {"w": W_NS, "dc": DC_NS}

TWIPS_PER_CM = 566.929133858
DEFAULT_PAGE_WIDTH_CM = 17.0
DEFAULT_TOLERANCE_CM = 0.2

FEISHU_DROPPED_BLUES = {"1F4E79", "1F3864"}
ALLOWED_PALETTE = {"DEFAULT", "000000", "C00000", "245BDB", "9C6500", "595959"}
EXTERNAL_BANNED_PRESET = ["现网", "现有", "改造", "待定", "实测", "推断"]

PREFIX_NUM_RE = re.compile(r"^([A-Za-z0-9-]+-|[A-Za-z0-9-]*[A-Za-z])(\d+)$")
PURE_INT_RE = re.compile(r"^\d+$")
HEADING_NAME_RE = re.compile(r"^heading\s*(\d+)$", re.IGNORECASE)
HEADING_ID_RE = re.compile(r"^Heading(\d+)$", re.IGNORECASE)


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _node_text(elem: ET.Element) -> str:
    return "".join(node.text or "" for node in elem.findall(".//w:t", NS))


def _load_xml_parts(path: Path) -> tuple[dict, list[str]]:
    """Open docx zip, verify CRC, parse core XML parts, and run optional python-docx."""
    errors: list[str] = []
    if not path.is_file():
        return {}, [f"文件不存在：{path}"]
    try:
        with zipfile.ZipFile(path) as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                return {}, [f"zip 损坏成员：{bad_member}"]
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                return {}, ["缺少 word/document.xml，不是有效的 docx 包"]
            parts: dict = {
                "document": ET.fromstring(zf.read("word/document.xml")),
                "styles": (
                    ET.fromstring(zf.read("word/styles.xml"))
                    if "word/styles.xml" in names
                    else None
                ),
                "core": (
                    ET.fromstring(zf.read("docProps/core.xml"))
                    if "docProps/core.xml" in names
                    else None
                ),
                "headers": [],
                "footers": [],
                "python_docx_checked": False,
            }
            for name in sorted(names):
                if re.match(r"^word/header\d*\.xml$", name):
                    parts["headers"].append(_node_text(ET.fromstring(zf.read(name))).strip())
                elif re.match(r"^word/footer\d*\.xml$", name):
                    parts["footers"].append(_node_text(ET.fromstring(zf.read(name))).strip())
    except (zipfile.BadZipFile, ET.ParseError, OSError) as exc:
        return {}, [f"docx 解析失败：{exc}"]

    try:
        import docx  # type: ignore

        docx.Document(str(path))
        parts["python_docx_checked"] = True
    except ImportError:
        parts["python_docx_checked"] = False
    except Exception as exc:  # pragma: no cover - defensive when python-docx installed
        parts["python_docx_checked"] = True
        errors.append(f"python-docx 打开失败：{exc}")

    return parts, errors


def _heading_style_map(styles_root: ET.Element | None) -> dict[str, str]:
    """Map Word styleId -> canonical heading label (e.g. 'heading 1')."""
    mapping: dict[str, str] = {}
    if styles_root is None:
        return mapping
    for style in styles_root.findall(".//w:style", NS):
        style_id = style.attrib.get(_w("styleId"))
        name_el = style.find("w:name", NS)
        name_val = name_el.attrib.get(_w("val"), "") if name_el is not None else ""
        if style_id and HEADING_NAME_RE.match(name_val):
            mapping[style_id] = name_val.lower()
        elif style_id and HEADING_ID_RE.match(style_id):
            mapping[style_id] = f"heading {HEADING_ID_RE.match(style_id).group(1)}"
    return mapping


def _usable_width_cm(doc_root: ET.Element, override_cm: float | None) -> float:
    if override_cm is not None:
        return override_cm
    sect_pr = doc_root.find(".//w:sectPr", NS)
    if sect_pr is None:
        return DEFAULT_PAGE_WIDTH_CM
    pg_sz = sect_pr.find("w:pgSz", NS)
    pg_mar = sect_pr.find("w:pgMar", NS)
    if pg_sz is None or pg_mar is None:
        return DEFAULT_PAGE_WIDTH_CM
    try:
        page_w = int(pg_sz.attrib[_w("w")])
        left = int(pg_mar.attrib[_w("left")])
        right = int(pg_mar.attrib[_w("right")])
    except (KeyError, ValueError):
        return DEFAULT_PAGE_WIDTH_CM
    return round((page_w - left - right) / TWIPS_PER_CM, 4)


def _table_width_cm(tbl: ET.Element) -> float:
    grid_cols = tbl.findall("./w:tblGrid/w:gridCol", NS)
    if grid_cols:
        total = 0
        valid = True
        for col in grid_cols:
            raw = col.attrib.get(_w("w"))
            if raw is None:
                valid = False
                break
            total += int(raw)
        if valid:
            return total / TWIPS_PER_CM

    first_row = tbl.find("./w:tr", NS)
    if first_row is None:
        return 0.0
    total = 0
    for tc in first_row.findall("./w:tc", NS):
        tc_w = tc.find("./w:tcPr/w:tcW", NS)
        if tc_w is not None and tc_w.attrib.get(_w("type"), "dxa") == "dxa":
            raw = tc_w.attrib.get(_w("w"))
            if raw is not None:
                total += int(raw)
    return total / TWIPS_PER_CM


def _is_vmerge_continuation(tc: ET.Element) -> bool:
    vmerge = tc.find("./w:tcPr/w:vMerge", NS)
    if vmerge is None:
        return False
    return vmerge.attrib.get(_w("val"), "") != "restart"


def _effective_row_cells(tr: ET.Element) -> list[tuple[int, ET.Element]]:
    """Return (logical_col_index, tc) pairs accounting for gridSpan."""
    cells: list[tuple[int, ET.Element]] = []
    col_idx = 0
    for tc in tr.findall("./w:tc", NS):
        span_el = tc.find("./w:tcPr/w:gridSpan", NS)
        span = int(span_el.attrib.get(_w("val"), "1")) if span_el is not None else 1
        cells.append((col_idx, tc))
        col_idx += max(span, 1)
    return cells


def _collect_styles_and_colors(
    doc_root: ET.Element, heading_map: dict[str, str]
) -> dict:
    heading_counts: collections.Counter[str] = collections.Counter()
    heading_colors: collections.Counter[str] = collections.Counter()
    body_table_colors: collections.Counter[str] = collections.Counter()
    fake_headings: list[str] = []

    body_el = doc_root.find("./w:body", NS)
    top_paragraphs = body_el.findall("./w:p", NS) if body_el is not None else []
    table_paragraphs = (
        body_el.findall("./w:tbl//w:p", NS) if body_el is not None else []
    )

    for p in top_paragraphs:
        text = _node_text(p).strip()
        p_style_el = p.find("./w:pPr/w:pStyle", NS)
        style_id = p_style_el.attrib.get(_w("val")) if p_style_el is not None else None
        heading_label = None
        if style_id:
            heading_label = heading_map.get(style_id)
            if heading_label is None and HEADING_ID_RE.match(style_id):
                heading_label = f"heading {HEADING_ID_RE.match(style_id).group(1)}"

        if text and heading_label:
            heading_counts[heading_label] += 1
        elif text and len(text) <= 40:
            if _looks_like_fake_heading(p):
                fake_headings.append(text)

        bucket = heading_colors if heading_label else body_table_colors
        _count_paragraph_colors(p, bucket)

    for p in table_paragraphs:
        _count_paragraph_colors(p, body_table_colors)

    return {
        "heading_counts": dict(sorted(heading_counts.items())),
        "heading_colors": dict(heading_colors),
        "body_table_colors": dict(body_table_colors),
        "fake_headings": fake_headings,
    }


def _looks_like_fake_heading(p: ET.Element) -> bool:
    for r in p.findall("./w:r", NS):
        if not _node_text(r).strip():
            continue
        r_pr = r.find("./w:rPr", NS)
        if r_pr is None:
            continue
        b_el = r_pr.find("./w:b", NS)
        sz_el = r_pr.find("./w:sz", NS)
        is_bold = b_el is not None and b_el.attrib.get(_w("val"), "1") not in {"0", "false"}
        sz_val = 0
        if sz_el is not None:
            try:
                sz_val = int(sz_el.attrib.get(_w("val"), "0"))
            except ValueError:
                sz_val = 0
        if is_bold and sz_val >= 26:
            return True
    return False


def _count_paragraph_colors(p: ET.Element, counter: collections.Counter[str]) -> None:
    for r in p.findall(".//w:r", NS):
        if not _node_text(r).strip():
            continue
        color_el = r.find("./w:rPr/w:color", NS)
        val = "DEFAULT"
        if color_el is not None:
            raw = color_el.attrib.get(_w("val"), "").strip().upper()
            if raw and raw != "AUTO":
                val = raw
        counter[val] += 1


def _audit_tables(
    doc_root: ET.Element,
    usable_cm: float,
    tolerance_cm: float,
    allow_narrow_tables: set[int],
    allow_empty_cols: set[str],
    id_col: str,
    global_unique_ids: bool,
) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    tables = doc_root.findall("./w:body/w:tbl", NS)
    table_widths: list[dict] = []

    series_seen: dict[tuple[str, str], dict[str, int]] = collections.defaultdict(dict)
    global_seen: dict[str, list[tuple[int, tuple[str, str]]]] = collections.defaultdict(list)
    series_prefixed: dict[tuple[tuple[str, str], str], list[int]] = (
        collections.defaultdict(list)
    )
    table_integers: list[tuple[int, list[int]]] = []

    for tbl_idx, tbl in enumerate(tables, start=1):
        width_cm = round(_table_width_cm(tbl), 2)
        delta = width_cm - usable_cm
        table_widths.append({"table": tbl_idx, "width_cm": width_cm})
        if width_cm <= 0:
            errors.append(f"表 {tbl_idx} 未定义有效列宽（宽度 {width_cm} cm）")
        elif delta > tolerance_cm:
            errors.append(
                f"表 {tbl_idx} 宽度超限：{width_cm:.2f} cm > {usable_cm:.2f}±{tolerance_cm:.2f} cm"
            )
        elif delta < -tolerance_cm and tbl_idx not in allow_narrow_tables:
            errors.append(
                f"表 {tbl_idx} 宽度不足：{width_cm:.2f} cm < {usable_cm:.2f}±{tolerance_cm:.2f} cm"
            )

        rows = tbl.findall("./w:tr", NS)
        if not rows:
            continue
        header_cells = _effective_row_cells(rows[0])
        headers = [_node_text(tc).strip().replace("\n", "") for _, tc in header_cells]
        col0_hdr = headers[0] if headers else ""
        col1_hdr = headers[1] if len(headers) > 1 else ""
        is_id_table = col0_hdr == id_col
        series_key = (col0_hdr, col1_hdr)
        per_table_ints: list[int] = []

        for row_idx, row in enumerate(rows[1:], start=2):
            for col_pos, tc in _effective_row_cells(row):
                col_name = (
                    headers[col_pos] if col_pos < len(headers) else f"col{col_pos + 1}"
                )
                text = _node_text(tc).strip()
                if not text:
                    if not _is_vmerge_continuation(tc) and col_name not in allow_empty_cols:
                        errors.append(
                            f"表 {tbl_idx} 第 {row_idx} 行「{col_name}」存在空单元格"
                        )
                    continue
                if is_id_table and col_pos == 0:
                    if text in series_seen[series_key]:
                        first_tbl = series_seen[series_key][text]
                        errors.append(
                            f"同系列 {series_key} 编号重复：{text}（表 {first_tbl} 与表 {tbl_idx}）"
                        )
                    else:
                        series_seen[series_key][text] = tbl_idx
                    global_seen[text].append((tbl_idx, series_key))

                    pm = PREFIX_NUM_RE.match(text)
                    if pm:
                        prefix, num = pm.group(1), int(pm.group(2))
                        series_prefixed[(series_key, prefix)].append(num)
                    elif PURE_INT_RE.match(text):
                        per_table_ints.append(int(text))

        if per_table_ints:
            table_integers.append((tbl_idx, per_table_ints))

    for item_id, occs in sorted(global_seen.items()):
        distinct_series = {sk for _, sk in occs}
        if len(distinct_series) > 1:
            detail = "、".join(f"表{ti}({sk[0]}/{sk[1]})" for ti, sk in occs)
            msg = f"跨表系列编号复用：{item_id} 同时出现在 {detail}"
            if global_unique_ids:
                errors.append(msg)
            else:
                warnings.append(msg)

    for (series_key, prefix), nums in sorted(series_prefixed.items()):
        expected = list(range(1, max(nums) + 1))
        missing = sorted(set(expected) - set(nums))
        if missing:
            errors.append(
                f"系列 {series_key} 前缀「{prefix}」编号跳号，缺失：{missing}"
            )

    for tbl_idx, nums in table_integers:
        expected = list(range(1, max(nums) + 1))
        missing = sorted(set(expected) - set(nums))
        if missing:
            errors.append(f"表 {tbl_idx} 整数编号跳号，缺失：{missing}")

    return errors, warnings, {
        "table_count": len(tables),
        "table_widths": table_widths,
        "id_series_counts": {f"{k[0]}/{k[1]}": len(v) for k, v in series_seen.items()},
    }


def _collect_all_text(
    doc_root: ET.Element, headers: list[str], footers: list[str], core_root: ET.Element | None
) -> tuple[str, dict]:
    chunks = [_node_text(doc_root), *headers, *footers]
    title = ""
    creator = ""
    if core_root is not None:
        title_el = core_root.find(".//dc:title", NS)
        creator_el = core_root.find(".//dc:creator", NS)
        title = (title_el.text or "").strip() if title_el is not None else ""
        creator = (creator_el.text or "").strip() if creator_el is not None else ""
        chunks.extend([title, creator])
    return "\n".join(chunks), {
        "headers": headers,
        "footers": footers,
        "core_title": title,
        "core_creator": creator,
    }


def _load_banned_words(
    preset: str | None, extra_words: list[str], banned_files: list[str]
) -> list[str]:
    words: list[str] = []
    if preset == "external":
        words.extend(EXTERNAL_BANNED_PRESET)
    words.extend(extra_words)
    for file_str in banned_files:
        content = Path(file_str).read_text(encoding="utf-8")
        for line in content.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                words.append(stripped)
    seen: set[str] = set()
    unique: list[str] = []
    for word in words:
        if word and word not in seen:
            seen.add(word)
            unique.append(word)
    return unique


def audit_docx(
    path: Path,
    *,
    page_width_cm: float | None = None,
    width_tolerance_cm: float = DEFAULT_TOLERANCE_CM,
    allow_narrow_tables: set[int] | None = None,
    allow_empty_cols: set[str] | None = None,
    allow_no_headings: bool = False,
    id_col: str = "编号",
    global_unique_ids: bool = False,
    preset: str | None = None,
    banned: list[str] | None = None,
    banned_files: list[str] | None = None,
    require: list[str] | None = None,
    strict_colors: bool = False,
) -> dict:
    """Run all format and delivery checks on a .docx file and return structured results."""
    parts, errors = _load_xml_parts(path)
    warnings: list[str] = []
    if errors:
        return {"ok": False, "path": str(path), "errors": errors, "warnings": warnings}

    doc_root: ET.Element = parts["document"]
    heading_map = _heading_style_map(parts["styles"])
    style_info = _collect_styles_and_colors(doc_root, heading_map)

    if not allow_no_headings and not style_info["heading_counts"]:
        errors.append("未检测到任何内置 Heading 样式段落，飞书导入后将无大纲目录")
    for fake in style_info["fake_headings"]:
        warnings.append(f"疑似非 Heading 伪标题（加粗大字号短句）：{fake}")

    for color, count in style_info["body_table_colors"].items():
        if color in FEISHU_DROPPED_BLUES:
            errors.append(
                f"正文/表格存在飞书丢弃色 {color}（{count} 个 run），请改用 245BDB"
            )
        elif color not in ALLOWED_PALETTE:
            warnings.append(f"正文/表格存在非规范色值 {color}（{count} 个 run）")

    for color, count in style_info["heading_colors"].items():
        if color in FEISHU_DROPPED_BLUES:
            msg = f"标题存在飞书可能丢弃的深蓝 {color}（{count} 个 run）"
            if strict_colors:
                errors.append(msg)
            else:
                warnings.append(msg)
        elif color not in ALLOWED_PALETTE:
            warnings.append(f"标题存在非规范色值 {color}（{count} 个 run）")

    usable_cm = _usable_width_cm(doc_root, page_width_cm)
    tbl_errors, tbl_warnings, tbl_stats = _audit_tables(
        doc_root,
        usable_cm=usable_cm,
        tolerance_cm=width_tolerance_cm,
        allow_narrow_tables=allow_narrow_tables or set(),
        allow_empty_cols=allow_empty_cols or set(),
        id_col=id_col,
        global_unique_ids=global_unique_ids,
    )
    errors.extend(tbl_errors)
    warnings.extend(tbl_warnings)

    full_text, meta = _collect_all_text(
        doc_root, parts["headers"], parts["footers"], parts["core"]
    )
    banned_words = _load_banned_words(preset, banned or [], banned_files or [])
    banned_hits: dict[str, int] = {}
    for word in banned_words:
        cnt = full_text.count(word)
        if cnt > 0:
            banned_hits[word] = cnt
            errors.append(f"命中禁用词「{word}」共 {cnt} 次")

    for term in require or []:
        if term not in full_text:
            errors.append(f"缺少必要称谓或编号：「{term}」")

    return {
        "ok": not errors,
        "path": str(path),
        "python_docx_checked": parts["python_docx_checked"],
        "usable_width_cm": usable_cm,
        "styles": style_info["heading_counts"],
        "colors": {
            "heading": style_info["heading_colors"],
            "body_table": style_info["body_table_colors"],
        },
        "tables": tbl_stats,
        "metadata": meta,
        "banned_hits": banned_hits,
        "errors": errors,
        "warnings": warnings,
    }


def _parse_int_list(raw: str | None) -> set[int]:
    if not raw:
        return set()
    result: set[int] = set()
    for part in raw.split(","):
        stripped = part.strip()
        if stripped:
            result.add(int(stripped))
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit a .docx file against doc-format and doc-delivery standards."
    )
    parser.add_argument("path", help="Path to the .docx file to audit")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument(
        "--strict", action="store_true", help="Treat warnings as failures (exit 1)"
    )
    parser.add_argument(
        "--strict-colors",
        action="store_true",
        help="Treat Feishu-dropped blues inside Heading paragraphs as errors too",
    )
    parser.add_argument("--page-width-cm", type=float, default=None)
    parser.add_argument("--width-tolerance-cm", type=float, default=DEFAULT_TOLERANCE_CM)
    parser.add_argument(
        "--allow-narrow-table",
        default="",
        help="Comma-separated 1-based table indices allowed to be narrower than page width",
    )
    parser.add_argument(
        "--allow-empty-col",
        action="append",
        default=[],
        help="Column header name allowed to have empty body cells (repeatable)",
    )
    parser.add_argument("--allow-no-headings", action="store_true")
    parser.add_argument("--id-col", default="编号")
    parser.add_argument(
        "--global-unique-ids",
        action="store_true",
        help="Treat cross-series ID reuse as an error instead of a warning",
    )
    parser.add_argument("--preset", choices=["external"], default=None)
    parser.add_argument("--banned", action="append", default=[])
    parser.add_argument("--banned-file", action="append", default=[])
    parser.add_argument("--require", action="append", default=[])
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = audit_docx(
        Path(args.path),
        page_width_cm=args.page_width_cm,
        width_tolerance_cm=args.width_tolerance_cm,
        allow_narrow_tables=_parse_int_list(args.allow_narrow_table),
        allow_empty_cols=set(args.allow_empty_col),
        allow_no_headings=args.allow_no_headings,
        id_col=args.id_col,
        global_unique_ids=args.global_unique_ids,
        preset=args.preset,
        banned=args.banned,
        banned_files=args.banned_file,
        require=args.require,
        strict_colors=args.strict_colors,
    )
    passed = report["ok"] and not (args.strict and report["warnings"])
    report["passed"] = passed

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {report['path']}")
        if "tables" in report:
            print(
                f"  usable_width={report['usable_width_cm']}cm, "
                f"tables={report['tables']['table_count']}, "
                f"headings={report['styles']}"
            )
            print(
                f"  headers={report['metadata']['headers']}, "
                f"core_title={report['metadata']['core_title']!r}"
            )
        for err in report["errors"]:
            print(f"  ERROR: {err}")
        for warn in report["warnings"]:
            print(f"  WARN:  {warn}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
