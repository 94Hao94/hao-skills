---
name: doc-format
description: Hao 的 Word/PPT 正式文档格式规范。生成或修改 .docx/.pptx 正式文档时使用：用脚本生成不手改成品、常量集中文件头、标题用内置 Heading、颜色用飞书兼容色值并带文字兜底、表宽贴合页面可用宽度，交付前运行 scripts/audit_docx.py。临时草稿或纯 Markdown 不适用。
---

# 正式文档格式规范（`doc-format`）

本 skill 约束对外报送或对内归档的正式文档（`.docx` 为主；`.pptx` 规范待真实素材补充）的**版式生成与技术自检**。不负责内容口径、对外改写或飞书归档（分别见 `doc-delivery` 与 `doc-archive`）。

## 核心原则

1. **一律脚本生成，不手改成品**：生成器放在项目 `tools/make_*_doc.py`，成品输出到 `output/`。任何内容或样式修改都改脚本重跑，不在 Word/WPS 中手动微调 `.docx`。
2. **常量集中到文件头**：项目名称、双方主体、版本号、日期、合同编号与名称、输出路径等易变信息统一放在生成脚本顶部常量区。
3. **标题必须用内置样式**：使用 `Heading 1/2/3`（Word 内置标题样式），禁止用普通正文加粗改字号充当标题，否则飞书导入后大纲为空、Word 导航窗格失效。
4. **飞书兼容配色 + 文字兜底**：飞书导入会丢弃单元格底纹（`w:shd`）和部分深蓝色值；颜色只作辅助增强，所有状态/重点必须同时有明确文字（如「现有 / 新增 / 改造 / 待定」），保证黑白打印同样可读。
5. **表格列宽与结构规范**：固定布局，表宽合计贴合页面可用宽度（A4 纵向默认 `17.0 cm`，误差 `≤ 0.2 cm`）；首行设重复表头，行内防跨页断行。

## 参考文档

- Word 版式、色值映射与表格细则：[references/docx.md](references/docx.md)
- PPT 版式规范（待补素材）：[references/pptx.md](references/pptx.md)
- 常见格式坑与处理：[references/pitfalls.md](references/pitfalls.md)

## 交付前格式自检

生成 `.docx` 后、导入飞书或对外发送前，运行 `scripts/audit_docx.py`：

```bash
# 对内文档（检查表宽、空单元格、编号连续性、标题样式、配色与 zip 完整性）
python3 skills/doc-format/scripts/audit_docx.py "output/<文档名>.docx"

# 对外文档（启用默认对外禁用词表，显式放行封面/摘要窄表与签字留白列）
python3 skills/doc-format/scripts/audit_docx.py "output/<文档名>.docx" \
  --preset external \
  --allow-narrow-table 1,2 \
  --allow-empty-col 确认意见 \
  --allow-empty-col 确认结果 \
  --require "<项目全称>" \
  --require "<合同编号>"
```

常用附加参数：
- `--banned <词>` / `--banned-file <文件>`：追加项目专属禁用词（旧系统名、内部主体名等）。
- `--strict-colors`：把标题里的深蓝（`1F4E79`/`1F3864`）也提升为错误（默认在正文/表格中报错、标题中告警）。
- `--global-unique-ids`：把跨不同表头系列的编号复用也判为错误（默认跨系列告警、同系列报错）。
- `--json` / `--strict`：输出结构化 JSON，或将告警也视为失败。

## 持续改进

使用中发现新的格式问题、飞书导入样式兼容问题或用户明确纠正排版偏好时：
1. 先将具体踩坑记入记忆系统（已去除 `agentmemory` 选项：除 Claude 外的宿主统一使用 `EP` 进行记忆与召回；Claude 只做记忆，不做召回）。
2. 将可复用的规范变更（限 `SKILL.md` 与 `references/*.md`）用 `scripts/skill_evolution.py stage` 暂存为候选，并在 `aitodo` 的 `hao-skills` 项目记一条 `needs_me`。
3. 经用户明确批准后运行 `publish --approval` 立即生效到安装包（保留回滚快照），再用 `backport` 开分支回写 PR 到 `hao-skills`，合并后以 `check-sync` 核对一致（`scripts/` 变更仍走正常开发 PR 流程）。
