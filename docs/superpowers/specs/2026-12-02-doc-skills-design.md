# 文档类 skill 设计：格式、归档与交付流程

状态：已确认设计，分两个 PR 落地（PR 1 为三个文档 skill 与路由更新；PR 2 为用户批准制自动迭代）。

## 1. 背景与来源

- 素材来源：少年宫招生平台项目《交付流程SOP.md》（2026-12-01 口径）。
- 套件约束：[个人 skill 套件设计](2026-11-10-personal-skill-suite-design.md)：
  - 采用「一个索引 skill（`hao`）+ 若干平级领域 skill（`skills/<名字>/SKILL.md`）」。
  - `SKILL.md` 单文件控制篇幅（≤ 500 行），`description` ≤ 1536 字符，细节放 `references/` 与 `scripts/`。
  - 安装器自动为每个 `skills/<名字>/` 建立到 `~/.claude/skills/` 与 `~/.codex/skills/` 的软链接。

## 2. 拆分为三个平级 skill

根据「文档格式」「整体交付偏好」「飞书归档要求」三类不同触发场景，在 `skills/` 下新增三个平级 skill，并更新 `skills/hao/SKILL.md` 路由表；不改第三方 skill（`aitodo`、`lark-*`、`ppt-master` 等）。

| skill | 职责 | 不负责 |
|---|---|---|
| `doc-format` | 正式文档（Word，后续补 PPT）版式规范、脚本生成约定、格式自检脚本 `audit_docx.py` | 写什么内容、发给谁、放哪里归档 |
| `doc-archive` | 飞书知识库组织（一项目一库、两索引）、导入与原版附件上传/回验、回索引登记、链接稳定优先原地改 | `lark-cli` 通用用法与鉴权（交给 `lark-wiki`/`lark-drive`/`lark-doc`/`lark-shared`） |
| `doc-delivery` | 正式文档从口径来源 → 生成 → 自检 → 命名/版本 → 飞书归档 → `aitodo` 90% 交接 → 留痕的总流水线 | 具体版式细则（交 `doc-format`）、飞书命令（交 `doc-archive`）、待办建项工具细则（交 `aitodo`） |

拆分理由：只做排版/自检时不加载飞书归档与待办交接；只做飞书归档时不触发来源核对与 90% 交接；仅完整交付正式文档时由 `doc-delivery` 串联三者与 `aitodo`。

## 3. SOP 章节去向对照

| SOP 章节 | 去向 | 处理方式 |
|---|---|---|
| §0 一页流程、四个不可省判据 | `doc-delivery/SKILL.md` | 保留为流程总览 |
| §1 来源优先级、五类占位规则、内/对外出口判断 | `doc-delivery/SKILL.md` + `references/outlet.md` | 保留优先级与占位；对外改写与禁用词放 `outlet.md` |
| §2.1 脚本生成不手改、§2.2 常量集中 | `doc-format/SKILL.md` + `references/docx.md` | 保留并限定适用于正式文档 |
| §2.3 内置 Heading、§2.4 飞书兼容色值与文字兜底 | `doc-format/references/docx.md` | 保留 |
| §3 发前自检 8 项 | `doc-format/scripts/audit_docx.py` | 统一由 `audit_docx.py` 实现，出口禁用词/必含称谓通过参数传入 |
| §4 命名四处一致、版本号口径 | `doc-delivery/SKILL.md` | 保留 |
| §5 飞书知识库同步、命令序列、链接稳定、静态快照 | `doc-archive/SKILL.md` + `references/commands.md` + `scripts/publish_lark.sh` | 保留规则，核实修正 CLI（如 `drive files patch` 替代不存在的 `+update-title`），补充 `.pptx`/其他文件归档 |
| §6 AI To Do 90% 交接（§6.1–§6.2） | `doc-delivery/references/todo-handoff.md` | 保留「90% + 交付说明 + 飞书链接 + 审查人」四项硬要求 |
| §6.3 字段映射、§6.4 旧版 MCP 降级 | **删除** | 统一按 `aitodo` skill 标准建项与更新，不在文档 skill 内写字段映射 |
| §7 留痕 | `doc-delivery/SKILL.md` | 按已确认方案改造为宿主记忆 + 项目 `说明文档.md` + `output/` |
| 附录 A 发前检查清单 | `doc-delivery/SKILL.md` | 保留并同步 `aitodo` 与宿主记忆表述 |
| 附录 B 常见坑 | 拆入 `doc-format/references/pitfalls.md` 与 `doc-archive/references/pitfalls.md` | 保留 |
| 附录 C 本项目实例参数 | **不进 skill** | 留在具体项目仓库文档或项目记忆，skill 只说明从项目处读取 |
| 附录 D Skill 化对照 | 作废 | 由本设计文档替代 |

## 4. 已确认的关键决策

1. **留痕**：
   - 口径变更、踩坑与工具限制写入宿主记忆（Claude 使用 `agentmemory`，Codex 使用 `EP`），不另建 `.workbuddy/memory/` 等第二套本地文件记忆。
   - 变更影响面（牵动哪些条目与原因）写入当前项目的 `说明文档.md`。
   - 微信/邮件等外部来件先归档进项目 `output/` 目录，不引用临时路径。
   - 可跨项目复用的新规范或坑点，不滞留在临时记忆里，按「持续改进」流程提议升级进对应 skill。
2. **待办（`aitodo`）**：
   - `doc-delivery` 只约定交付完成并核验飞书后，在 `aitodo` 更新「进度 90%、交付说明、飞书知识库 wiki 链接、通知审查人」。
   - 具体创建、认领、更新、评论与 `@` 审查人的工具选型和字段写法一律遵循 `aitodo` skill 标准，不在文档 skill 内重复或覆盖。
3. **PPT 归档策略**：
   - 原则：「飞书格式与原格式无损互通则不单独挂原件；存在有损转换或格式不互通则必须单独挂」。
   - 现状核实：`lark-cli drive +import --type slides` 支持 `.pptx` 导入飞书幻灯片，`drive +export --file-extension pptx` 支持导出，但字体、动画、SmartArt 等存在转换损耗且飞书幻灯片内无法像 docx 那样嵌入文件卡片。
   - 规则：默认导入为飞书幻灯片，并在同一索引节点下通过 `lark-cli drive +upload --wiki-token` 上传原 `.pptx` 附件；待后续经真实 PPT「导入 → 导出 → 逐页比对」确认无损后，再放宽为仅导入不单挂。
4. **自动迭代（PR 2 规划）**：
   - 现有 `scripts/skill_evolution.py` 为开发 skill 设计的固定自动化验收策略（`policy_configured: false`），不适用于主观质量更依赖人工审阅的文档规范，且当前白名单仅允许 `SKILL.md` 与 `references/development-spec.md`。
   - 为让三个文档 skill 能安全自动迭代，采用**用户批准制**（在 PR 2 实现，已取得用户方向授权）：
     - 工作中产生的新规范或纠偏形成候选（存 `.evolution/candidates/`），并在 `aitodo` 的 `hao-skills` 项目记一条 `needs_me`。
     - 仅允许修改 `skills/doc-*/SKILL.md` 与 `skills/doc-*/references/*.md`（脚本变更仍走正常开发流程）。
     - 用户的明确批准作为发布凭证（绑定 base/candidate 摘要与消息定位，修改候选需重新批准）。
     - 批准后先原子发布到本机安装包（保留快照可回滚）使其立即生效，再通过 `backport` 命令将改动回写到 `hao-skills` 新分支并开 PR 合并，保持仓库与安装包同源。

## 5. 分步交付与验收

- **PR 1（本分支 `feat/doc-skills-format-delivery-archive`，目标分支 `release/0.1.0`）**：
  - 产出：本设计文档、`skills/doc-format/`、`skills/doc-archive/`、`skills/doc-delivery/`、更新 `skills/hao/SKILL.md`、`README.md`、`说明文档.md`、适配及新增单元测试（`tests/test_install_dev_spec_bootstrap.py`、`tests/test_doc_skills.py`）。
  - 验收：全量单元测试通过；用少年宫项目真实 `.docx`（对外版确认书 + 内部版功能清单）只读回放 `audit_docx.py`；用少年宫参数运行 `publish_lark.sh --dry-run` 核对命令与真实 `lark-cli` 1.0.68 匹配；`git_policy.py` 与 `git diff --check` 通过。
  - PR 1 合并后再同步本机安装包（`~/.local/share/personal-dev-skill/skill`）并跑 `verify_dev_spec_bootstrap.py`。
- **PR 2（后续分支 `feat/evolution-user-approval-doc-skills`）**：
  - 扩展 `scripts/skill_evolution.py` 支持文档 skill 路径的用户批准发布与 `backport` 回写，更新 `references/evolution.md` 与文档 skill 改进流程，补全测试并端到端演练一次真实规范升级。
