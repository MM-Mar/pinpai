# 开发计划书：品牌达人合作平台 Agent Bridge 笔试交付

## 0. 交付目标与固定目录

按笔试要求，仓库最终结构固定如下（`answer.md` 放第 1、2、4 题与加分题；第 3 题全部产物放 `agent_bridge/`，根目录保留 `report.md`、`errors.log` 副本）：

```text
├── answer.md
├── agent_bridge/
│   ├── agent_bridge.py
│   ├── fixtures/fixtures.json
│   ├── test_agent_bridge.py
│   ├── README.md
│   ├── report.md
│   └── errors.log
├── report.md
├── errors.log
├── CLAUDE.md
├── docs/
│   ├── agents/*.md
│   └── development-plan.md   # 本计划书（过程文档）
└── .gitignore
```

约束：公开仓库 `MM-Mar/pinpai`；不提交密钥、Token、`.env`、会话凭据；所有命令与输出须为本机真实运行结果。

## 1. 分支与合并策略

- `main` 始终处于可交付状态，已配置 `origin/main` 跟踪。
- 每个任务从 `main` 切出 `feat/*` 或 `fix/*` 分支，完成后用 `git merge --no-ff` 合并回 `main`，保留合并记录，再 `git push origin main`。
- 合并前门禁（每题必过）：
  1. `python -m unittest discover -s agent_bridge -p "test_*.py" -v` 全绿；
  2. 连续两次运行 CLI 后 `report.md` 字节级一致；
  3. `git status` 确认无敏感文件、无临时文件；
  4. 文档中引用的命令与输出来自真实运行记录。

| 阶段 | 分支（从 → 到） | 内容 | 合并方式 |
| --- | --- | --- | --- |
| P0 初始化 | 直接 `main` | `git init`、GitHub 建仓、mattpocock-skills setup（已完成） | 已推送 `3f8ffcc` |
| P1 计划书 | `docs/development-plan` → `main` | 本文件 | `--no-ff` 合并 |
| P2 题 3 合约与 fixtures | `feat/bridge-contracts` → `main` | fixtures 数据结构、`call_tool` 可 mock 契约、HTTPS 替换位、规则规格 | `--no-ff` 合并 |
| P3 题 3 核心实现 | `feat/bridge-core` → `main` | `agent_bridge.py`：`filter_creators`、`plan_invite_batch`、`check_negotiation_items`、异常隔离、报告生成 | `--no-ff` 合并 |
| P4 题 3 测试 | `test/bridge-unit` → `main` | ≥6 个单测 + 确定性测试 + 异常分类测试 | `--no-ff` 合并 |
| P5 题 3 产物与文档 | `feat/bridge-report` → `main` | 真实运行生成 `agent_bridge/report.md`、`errors.log`，根目录副本，`agent_bridge/README.md` | `--no-ff` 合并 |
| P6 题 1、2、4 文档 | `docs/answer-draft` → `main` | `answer.md` 全题正文 + 加分题 | `--no-ff` 合并 |
| P7 自查自修 | `fix/self-review` → `main` | 基于真实运行记录的自查自修（现象→排查→结论→修改→验证），回填 `answer.md` | `--no-ff` 合并 |
| P8 最终校验 | 直接 `main`（必要时 `fix/final-check`） | 目录结构核对、敏感信息扫描、`git status`、推送 | 推送 `origin/main` |

说明：P2–P5 严格串行（后一步依赖前一步产物），因此不并行；分支保持单任务、短生命周期，降低合并冲突。

## 2. 分阶段任务表

| 阶段 | 任务 | 产出物 | 验收条件 | 依赖 | 风险 |
| --- | --- | --- | --- | --- | --- |
| P0 | 仓库与技能配置 | 公开仓库、`CLAUDE.md`、`docs/agents/*.md`、5 个 triage 标签 | `git rev-parse --show-toplevel` 为仓库根；`origin` 指向 GitHub | 无 | 已排除 `.claude/settings.local.json` |
| P1 | 开发计划书 | `docs/development-plan.md` | 分支、合并、开发、测试、自查全覆盖 | P0 | 无 |
| P2 | 契约与 fixtures | `agent_bridge/fixtures/fixtures.json`、规则说明 | fixtures 覆盖达人、项目、报价线程、逐行邀请结果、异常样本 | P1 | 字段缺失会阻塞核心实现 |
| P3 | 核心实现 | `agent_bridge/agent_bridge.py` | 三个纯函数 + `call_tool` mock/HTTPS 位 + CLI + 异常隔离 + 确定性报告 | P2 | 规则细节理解偏差；用测试锁定 |
| P4 | 单元测试 | `agent_bridge/test_agent_bridge.py` | ≥6 个单测全绿；含 200 上限、空邮箱、重复、协商对齐、异常、确定性 | P3 | 测试依赖时序/随机导致不确定；固定数据与排序 |
| P5 | 产物与 README | `report.md`、`errors.log` 及根副本、`agent_bridge/README.md` | 两次运行一致；`skipped/duplicate` 不写「已发送」；`drain_budget_exceeded` 标「需重试」 | P4 | 手改输出；只由程序生成 |
| P6 | 文档作答 | `answer.md` | 6 个澄清问题、任务表、三类清单、≤150 字同步消息；3 个输入 Schema + 输出 Schema + 2 边界用例 + 3 条 Prompt 规则；交付说明与接入骨架、≥5 项自查记录、负责人同步消息、加分题 ≤1 页 | P1 | 篇幅与字段遗漏；按题号逐项核对 |
| P7 | 自查自修 | `answer.md` 自查记录 + 修复提交 | 至少一处基于真实提交/运行记录的「现象→排查→结论→修改→验证」 | P5、P6 | 虚构记录；全部引用真实命令输出 |
| P8 | 最终校验 | 推送后的 `main` | 固定目录齐全；无密钥；根副本与子目录一致 | P7 | 漏提交副本；`diff` 校验 |

## 3. 题 3 实现规格（依据平台规则）

### 3.1 规则要点

- 筛选：`platform` 默认 TikTok、`region` 默认 Global、`language` 默认 all、`skinTone`、`followerMin/Max`、`avgViewsMin/Max`、`gender`、`mode` 默认 pro（`keyword` 时按 `aiQuery` 匹配名称）；`hasContact != true` 一律排除；稳定排序。
- 邀请计划：单批最多 200 个不同有效邮箱（按去重后计）；输入超 1000 行直接拒绝；无有效邮箱 `skipped/no_email`；项目过期 `skipped/project_expired`；请求内重复 `creatorId` 标 `duplicate_in_request`；同邮箱重复标 `duplicate_email`；已排队/已发送不重复发；不接受/输出自定义邮箱；`queued` 不等于已送达。
- 异步投递：每 15 秒最多 5 条，排空预算 30000ms；超时标 `failed/drain_budget_exceeded`，需重试，绝不标 `sent`；无内容不发空邮件。
- 协商：`negotiationItems` 长度必须与 `deliverables` 一致，只校验对齐，不写操作；写操作需服务端身份、归属、`threadVersion`、`idempotencyKey`，事件按 `eventId` 去重，`current >= incoming` 忽略并审计，编辑开关关闭时拒绝。
- 配额：未完成上限 3、窗口 30 次/60 秒；超限 `429 + Retry-After`，不发上游、不预扣；幂等重放放行；积分余额以服务端为准。

### 3.2 `agent_bridge` 模块结构

- `call_tool(tool_name, params)`：默认 mock 后端（读取本地 fixtures 响应）；预留 `HttpToolBackend`（真实 HTTPS 替换位，凭据只从环境变量读取且不落盘，缺失时明确报 `auth_required` 类错误）；不硬编码密钥。
- `filter_creators(creators, criteria) -> list`：按规则过滤并保持稳定排序。
- `plan_invite_batch(creators, project) -> dict`：输出每行计划状态与统计，不接收自定义邮箱字段。
- `check_negotiation_items(items, deliverables) -> dict`：只校验长度对齐与条目完整性。
- 输出分类 `category`：`可推进 / 需补信息 / 需人确认 / 越权拒绝 / 成本受限`，每条含对象标识、证据、建议下一步。
- 异常隔离：缺字段（`missing_field`）、JSON 解析失败（`json_parse_error`）、`429`（`rate_limited`，含 `Retry-After`）、`401/403`（`auth_error`）分别记入 `errors.log`，不中断其他条目；不透出上游错误正文。
- 确定性：输入顺序固定、排序稳定、不输出时间戳/随机值，同输入两次运行结果字节一致。

### 3.3 fixtures 覆盖

- 达人：含 `hasContact=false`、缺联系方式、粉丝/均播阈值边界、多平台/地区/性别、keyword 匹配样本。
- 项目：正常、已过期（`project_expired`）、`deliverables` 列表。
- 邀请结果：`queued`、`skipped/no_email`、`skipped/project_expired`、`duplicate_in_request`、`duplicate_email`、`failed/drain_budget_exceeded`、`failed` 样本，以及超 200 去重邮箱的批次、超 1000 行的批次。
- 报价线程：对齐与不对齐样本、事件重放（`current >= incoming`）样本。
- 异常：缺字段、坏 JSON、429、401/403 各至少 1 例。

## 4. 测试计划

使用标准库 `unittest`（零第三方依赖），`python -m unittest discover -s agent_bridge -p "test_*.py" -v`。计划单测：

1. `test_filter_excludes_no_contact`：`hasContact != true` 一律排除。
2. `test_filter_criteria_and_defaults`：平台/地区/粉丝/均播/性别/关键词匹配及默认值；稳定排序。
3. `test_plan_invite_200_unique_email_cap`：按去重后有效邮箱计 200 上限，超出部分不入队。
4. `test_plan_invite_row_statuses`：`duplicate_in_request`、`duplicate_email`、`skipped/no_email`、`skipped/project_expired`、已排队不重发；不输出自定义邮箱。
5. `test_plan_invite_rejects_over_1000_rows`：超 1000 行直接拒绝（唯一允许整批拒绝的场景）。
6. `test_drain_budget_exceeded_needs_retry`：`drain_budget_exceeded` 不标 `sent`，报告标「需重试」。
7. `test_check_negotiation_items_alignment`：长度一致通过、不一致失败，且不产生任何写操作。
8. `test_error_isolation_and_categories`：缺字段、坏 JSON、429、401/403 分别入 `errors.log`，不中断；输出不透出上游错误正文。
9. `test_report_deterministic`：连续两次运行 `report.md` 字节一致。
10. `test_call_tool_mock_and_https_seam`：mock 后端可替换；HTTPS 后端无环境变量凭据时报错且不硬编码密钥。

人工验收：`diff agent_bridge/report.md report.md`、`diff agent_bridge/errors.log errors.log`、`git status`、密钥扫描（`grep -rniE "token|secret|password|api[_-]?key|\.env" --include="*.py" --include="*.json" --include="*.md"` 人工确认无真实值）。

## 5. 文档计划（P6）

- 第 1 题：≤6 个澄清问题（各附影响步骤）；任务表覆盖契约/权限/Agent 接入/验证四层；三类清单逐条引规则，明确请求体邮箱、批量发送、议价写操作、报价确认、追踪写操作、积分余额、凭据归属；≤150 字工程师同步消息（背景/已完成/需对方做什么/何时回复）。
- 第 2 题：`screen_creators`、`plan_invite_batch`、`draft_negotiation` 输入 JSON Schema（必填、类型、范围、来源、禁止参数）；Agent 输出 JSON Schema（`category` 五类、`confidence`、`blockers`、`recommended_next_action`、`evidence`）及 `429`、`401/403`、`drain_budget_exceeded` 映射；2 个边界用例输入与期望输出；3 条可执行系统 Prompt 规则 + 1 条真实数据自查方法。
- 第 4 题：一页纸交付说明（输入/输出契约与配置项、失败重试与人工升级条件、Claude Code skill/MCP 与 n8n HTTP 节点+错误处理接入骨架不含凭据、凭据不能放 Agent 侧的原因、`429` 退避与 `drain_budget_exceeded` 重试的触发方、人确认动作清单及依据、≥5 项真实自查记录、一处自查自修、上线当天误报「永久失败」的负责人同步消息含时间点/判断/方案）。
- 加分题：≤一页，用户与场景、范围与优先级、成功指标、主要风险。

## 6. P7 自查自修计划

在 P5、P6 完成后，基于真实提交/运行记录挑选至少一处问题（例如首次运行发现某类异常未隔离、报告措辞把 `queued` 写成已发送、或根副本与子目录不一致），按「现象→排查→结论→修改→验证」记录到 `answer.md` 第 4 题，并在 `fix/self-review` 分支修复、测试、合并。

## 7. 最终检查清单（P8）

- [ ] 固定目录结构齐全（含根目录副本且内容一致）
- [ ] 单测全绿且数量 ≥6
- [ ] 两次运行报告字节一致
- [ ] `answer.md` 覆盖第 1、2、4 题与加分题全部小问
- [ ] 无密钥/Token/`.env`/会话凭据
- [ ] `git status` 干净，`main` 已推送至 `origin/main`
