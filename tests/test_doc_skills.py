"""Tests for document skills metadata, audit_docx.py, and publish_lark.sh."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape
import zipfile


ROOT = Path(__file__).resolve().parents[1]
AUDIT_SCRIPT = ROOT / "skills/doc-format/scripts/audit_docx.py"
PUBLISH_SCRIPT = ROOT / "skills/doc-archive/scripts/publish_lark.sh"

_AUDIT_SPEC = importlib.util.spec_from_file_location("audit_docx", AUDIT_SCRIPT)
assert _AUDIT_SPEC and _AUDIT_SPEC.loader
audit_mod = importlib.util.module_from_spec(_AUDIT_SPEC)
_AUDIT_SPEC.loader.exec_module(audit_mod)


CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
  <Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>
"""

PACKAGE_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>
"""

DOC_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
</Relationships>
"""

STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
  </w:style>
</w:styles>
"""


def _build_docx(
    dest: Path,
    *,
    paragraphs: list[tuple[str | None, str, str | None, bool, int | None]] | None = None,
    tables: list[dict] | None = None,
    header_text: str = "测试项目 · 确认书",
    footer_text: str = "第 1 页",
    core_title: str = "测试项目确认书",
    usable_twips: int = 9638,
    styles_xml: str = STYLES_XML,
) -> Path:
    """Create a minimal valid OOXML .docx archive using stdlib only."""
    body_chunks: list[str] = []
    for style_id, text, color, bold, sz in paragraphs or [
        ("Heading1", "一  总则", "000000", True, 30),
        (None, "正文内容。合同编号：ABC-2026-001。", "000000", False, 21),
    ]:
        p_pr = f'<w:pPr><w:pStyle w:val="{escape(style_id)}"/></w:pPr>' if style_id else ""
        r_pr_parts: list[str] = []
        if bold:
            r_pr_parts.append("<w:b/>")
        if sz is not None:
            r_pr_parts.append(f'<w:sz w:val="{sz}"/>')
        if color:
            r_pr_parts.append(f'<w:color w:val="{escape(color)}"/>')
        r_pr = f"<w:rPr>{''.join(r_pr_parts)}</w:rPr>" if r_pr_parts else ""
        body_chunks.append(
            f"<w:p>{p_pr}<w:r>{r_pr}<w:t>{escape(text)}</w:t></w:r></w:p>"
        )

    for tbl in tables or []:
        col_widths = tbl["col_twips"]
        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in col_widths)
        rows_xml: list[str] = []
        for row in tbl["rows"]:
            tcs: list[str] = []
            for idx, cell in enumerate(row):
                if isinstance(cell, dict):
                    txt = cell.get("text", "")
                    color = cell.get("color")
                    vmerge = cell.get("vmerge")
                else:
                    txt = str(cell)
                    color = None
                    vmerge = None
                vm_xml = ""
                if vmerge == "restart":
                    vm_xml = '<w:vMerge w:val="restart"/>'
                elif vmerge == "continue":
                    vm_xml = "<w:vMerge/>"
                w_tw = col_widths[idx] if idx < len(col_widths) else col_widths[-1]
                r_pr = (
                    f'<w:rPr><w:color w:val="{escape(color)}"/></w:rPr>'
                    if color
                    else ""
                )
                run_xml = f"<w:r>{r_pr}<w:t>{escape(txt)}</w:t></w:r>" if txt else ""
                tcs.append(
                    f'<w:tc><w:tcPr><w:tcW w:w="{w_tw}" w:type="dxa"/>{vm_xml}</w:tcPr>'
                    f"<w:p>{run_xml}</w:p></w:tc>"
                )
            rows_xml.append(f"<w:tr>{''.join(tcs)}</w:tr>")
        body_chunks.append(
            f"<w:tbl><w:tblGrid>{grid}</w:tblGrid>{''.join(rows_xml)}</w:tbl>"
        )

    pg_w = usable_twips + 2268
    sect_pr = (
        f'<w:sectPr><w:pgSz w:w="{pg_w}" w:h="16838"/>'
        f'<w:pgMar w:top="1247" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr>'
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body_chunks)}{sect_pr}</w:body></w:document>"
    )
    header_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:p><w:r><w:t>{escape(header_text)}</w:t></w:r></w:p></w:hdr>"
    )
    footer_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:p><w:r><w:t>{escape(footer_text)}</w:t></w:r></w:p></w:ftr>"
    )
    core_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{escape(core_title)}</dc:title>"
        "<dc:creator>Test</dc:creator></cp:coreProperties>"
    )
    with zipfile.ZipFile(dest, "w") as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", PACKAGE_RELS_XML)
        zf.writestr("word/_rels/document.xml.rels", DOC_RELS_XML)
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/styles.xml", styles_xml)
        zf.writestr("word/header1.xml", header_xml)
        zf.writestr("word/footer1.xml", footer_xml)
        zf.writestr("docProps/core.xml", core_xml)
    return dest


def _parse_frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        return {}
    result: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            result[k.strip()] = v.strip().strip('"').strip("'")
    return result


class SkillStructureTests(unittest.TestCase):
    def test_bundled_skills_metadata_size_and_links(self):
        skills_dir = ROOT / "skills"
        found = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
        self.assertEqual(found, ["doc-archive", "doc-delivery", "doc-format", "hao"])

        for skill_path in sorted(skills_dir.iterdir()):
            if not skill_path.is_dir():
                continue
            skill_md = skill_path / "SKILL.md"
            self.assertTrue(skill_md.is_file(), f"missing {skill_md}")
            text = skill_md.read_text(encoding="utf-8")
            fm = _parse_frontmatter(text)
            self.assertEqual(fm.get("name"), skill_path.name)
            desc = fm.get("description", "")
            self.assertTrue(desc, f"empty description in {skill_path.name}")
            self.assertLessEqual(len(desc), 1536)
            self.assertLessEqual(len(text.splitlines()), 500)

            for link_match in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                if link_match.startswith(("http://", "https://", "#")):
                    continue
                target = (skill_path / link_match).resolve()
                self.assertTrue(
                    target.exists(),
                    f"broken relative link {link_match} in {skill_md}",
                )

            for entry in skill_path.rglob("*"):
                self.assertFalse(
                    entry.is_symlink(), f"symlink forbidden inside package: {entry}"
                )

        hao_bytes = (skills_dir / "hao/SKILL.md").read_bytes()
        self.assertLessEqual(len(hao_bytes), 2500)


class StatusWordTests(unittest.TestCase):
    def test_recommended_status_words_pass_external_preset(self):
        for name in ("SKILL.md", "references/docx.md", "references/pitfalls.md"):
            text = (ROOT / "skills/doc-format" / name).read_text(encoding="utf-8")
            groups = re.findall(r"如「([^」]+ / [^」]+)」", text)
            groups += re.findall(r"写明「([^」]+ / [^」]+)」", text)
            self.assertTrue(groups, name)
            for word in " / ".join(groups).split(" / "):
                for banned in audit_mod.EXTERNAL_BANNED_PRESET:
                    self.assertNotIn(banned, word, name)


class AuditDocxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run_cli(self, docx_path: Path, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(AUDIT_SCRIPT), str(docx_path), *extra],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_compliant_docx_passes_and_emits_valid_json(self):
        p = _build_docx(
            self.dir / "ok.docx",
            tables=[
                {
                    "col_twips": [2000, 3000, 4638],
                    "rows": [
                        ["编号", "功能项", "说明"],
                        ["A-01", "新增班级", {"text": "支持新增", "color": "245BDB"}],
                        ["A-02", "编辑班级", {"text": "支持编辑", "color": "C00000"}],
                    ],
                }
            ],
        )
        res = self._run_cli(p, "--json", "--require", "ABC-2026-001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        self.assertTrue(payload["passed"])
        self.assertEqual(payload["errors"], [])

    def test_missing_heading_fails_unless_allowed(self):
        p = _build_docx(
            self.dir / "no_heading.docx",
            paragraphs=[(None, "一  没有内置样式", "000000", True, 30)],
        )
        self.assertEqual(self._run_cli(p).returncode, 1)
        self.assertEqual(self._run_cli(p, "--allow-no-headings").returncode, 0)

    def test_table_width_overflow_and_underflow(self):
        overflow = _build_docx(
            self.dir / "wide.docx",
            tables=[{"col_twips": [5000, 5200], "rows": [["甲", "乙"], ["1", "2"]]}],
        )
        self.assertEqual(self._run_cli(overflow).returncode, 1)

        narrow = _build_docx(
            self.dir / "narrow.docx",
            tables=[{"col_twips": [3000, 3000], "rows": [["甲", "乙"], ["1", "2"]]}],
        )
        self.assertEqual(self._run_cli(narrow).returncode, 1)
        self.assertEqual(self._run_cli(narrow, "--allow-narrow-table", "1").returncode, 0)

    def test_empty_cells_and_vmerge_continuation(self):
        p = _build_docx(
            self.dir / "empty.docx",
            tables=[
                {
                    "col_twips": [2000, 3000, 4638],
                    "rows": [
                        ["编号", "功能项", "确认意见"],
                        [{"text": "A-01", "vmerge": "restart"}, "项目一", ""],
                        [{"text": "", "vmerge": "continue"}, "项目二", ""],
                    ],
                }
            ],
        )
        self.assertEqual(self._run_cli(p).returncode, 1)
        res = self._run_cli(p, "--allow-empty-col", "确认意见")
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_id_uniqueness_same_series_vs_cross_series_and_gaps(self):
        dup_same = _build_docx(
            self.dir / "dup_same.docx",
            tables=[
                {
                    "col_twips": [2000, 7638],
                    "rows": [["编号", "功能项"], ["A-01", "甲"], ["A-01", "乙"]],
                }
            ],
        )
        self.assertEqual(self._run_cli(dup_same).returncode, 1)

        cross_series = _build_docx(
            self.dir / "cross.docx",
            tables=[
                {
                    "col_twips": [2000, 7638],
                    "rows": [["编号", "功能项"], ["G-01", "功能一"]],
                },
                {
                    "col_twips": [2000, 7638],
                    "rows": [["编号", "缺口"], ["G-01", "缺口一"]],
                },
            ],
        )
        res_default = self._run_cli(cross_series, "--json")
        self.assertEqual(res_default.returncode, 0)
        self.assertTrue(
            any("跨表系列编号复用" in w for w in json.loads(res_default.stdout)["warnings"])
        )
        self.assertEqual(self._run_cli(cross_series, "--global-unique-ids").returncode, 1)

        gap_prefix = _build_docx(
            self.dir / "gap_prefix.docx",
            tables=[
                {
                    "col_twips": [2000, 7638],
                    "rows": [["编号", "功能项"], ["A-01", "一"], ["A-03", "三"]],
                }
            ],
        )
        self.assertEqual(self._run_cli(gap_prefix).returncode, 1)

        gap_compound = _build_docx(
            self.dir / "gap_compound.docx",
            tables=[
                {
                    "col_twips": [2000, 7638],
                    "rows": [["编号", "需求条目"], ["R1-A1", "一"], ["R1-A3", "三"]],
                }
            ],
        )
        self.assertEqual(self._run_cli(gap_compound).returncode, 1)

        gap_int = _build_docx(
            self.dir / "gap_int.docx",
            tables=[
                {
                    "col_twips": [2000, 7638],
                    "rows": [["编号", "规则"], ["1", "一"], ["3", "三"]],
                }
            ],
        )
        self.assertEqual(self._run_cli(gap_int).returncode, 1)

    def test_banned_words_and_require(self):
        p = _build_docx(
            self.dir / "banned.docx",
            paragraphs=[
                ("Heading1", "一  说明", "000000", True, 30),
                (None, "现网仅支持删除，内部代号 OLD-SYS。", "000000", False, 21),
            ],
        )
        self.assertEqual(self._run_cli(p, "--preset", "external").returncode, 1)
        self.assertEqual(self._run_cli(p, "--banned", "OLD-SYS").returncode, 1)
        self.assertEqual(self._run_cli(p, "--require", "缺少的编号").returncode, 1)

    def test_dropped_blue_body_error_vs_heading_warning(self):
        body_blue = _build_docx(
            self.dir / "body_blue.docx",
            paragraphs=[
                ("Heading1", "一  说明", "000000", True, 30),
                (None, "正文用了丢弃深蓝", "1F4E79", False, 21),
            ],
        )
        self.assertEqual(self._run_cli(body_blue).returncode, 1)

        heading_blue = _build_docx(
            self.dir / "heading_blue.docx",
            paragraphs=[
                ("Heading2", "1.1  小节", "1F3864", True, 25),
                (None, "正文黑色", "000000", False, 21),
            ],
        )
        self.assertEqual(self._run_cli(heading_blue).returncode, 0)
        self.assertEqual(self._run_cli(heading_blue, "--strict-colors").returncode, 1)

    def test_corrupt_zip_fails_cleanly(self):
        bad = self.dir / "corrupt.docx"
        bad.write_bytes(b"not a zip archive")
        res = self._run_cli(bad)
        self.assertEqual(res.returncode, 1)
        self.assertIn("FAIL", res.stdout)


class PublishLarkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run_sh(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(PUBLISH_SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_help_and_missing_args(self):
        help_res = self._run_sh("--help")
        self.assertEqual(help_res.returncode, 0)
        self.assertIn("--dry-run", help_res.stdout)

        bad_res = self._run_sh("--dry-run")
        self.assertNotEqual(bad_res.returncode, 0)

    def test_dry_run_docx_pptx_and_pdf(self):
        docx_file = _build_docx(self.dir / "确认书.docx")
        res_docx = self._run_sh(
            "--dry-run",
            "--file",
            str(docx_file),
            "--space-id",
            "sp123",
            "--index-node",
            "nd456",
            "--version",
            "V1.0",
            "--date",
            "2026-12",
            "--ref-no",
            "HT-001",
            "--summary",
            "测试说明",
        )
        self.assertEqual(res_docx.returncode, 0, res_docx.stderr)
        for token in (
            "drive +import",
            "--type docx",
            "wiki +move",
            "docs +update",
            "docs +media-insert",
            "docs +media-download",
            "| [确认书](<wiki_url>) | V1.0 | 2026-12 | HT-001 | 测试说明 |",
        ):
            self.assertIn(token, res_docx.stdout)

        pptx_file = self.dir / "汇报.pptx"
        pptx_file.write_bytes(b"fake pptx bytes")
        res_pptx = self._run_sh(
            "--dry-run",
            "--file",
            str(pptx_file),
            "--space-id",
            "sp123",
            "--index-node",
            "nd456",
        )
        self.assertEqual(res_pptx.returncode, 0, res_pptx.stderr)
        for token in (
            "drive +import",
            "--type slides",
            "wiki +move",
            "drive +upload",
            "--wiki-token \"nd456\"",
        ):
            self.assertIn(token, res_pptx.stdout)

        pdf_file = self.dir / "合同.pdf"
        pdf_file.write_bytes(b"%PDF-1.4")
        res_pdf = self._run_sh(
            "--dry-run",
            "--file",
            str(pdf_file),
            "--space-id",
            "sp123",
            "--index-node",
            "nd456",
        )
        self.assertEqual(res_pdf.returncode, 0, res_pdf.stderr)
        self.assertIn("drive +upload", res_pdf.stdout)
        self.assertIn('--wiki-token "nd456"', res_pdf.stdout)
        self.assertNotIn("drive +import", res_pdf.stdout)


if __name__ == "__main__":
    unittest.main()
