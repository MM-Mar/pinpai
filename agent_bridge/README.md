# agent_bridge

第 3 题在本地 fixtures 上运行的命令行工具：读取 `fixtures/fixtures.json`，通过可 mock 的 `call_tool(tool_name, params)` 执行**只读筛选、邀请批次计划、报价草稿对齐检查**，按第 2 题约定的 `category` 分组输出 `report.md`，并把四类异常隔离写入 `errors.log`。

本工具不发送任何邀请、不提交任何议价写操作、不修改交付追踪数据、不持有数据库凭据或支付权限。`queued` 仅表示已入队，不等于已送达；`skipped/duplicate` 行均未发送；`failed/drain_budget_exceeded` 归入「成本受限」并统一标注「需重试」。

## 目录

```text
agent_bridge/
├── agent_bridge.py           # 实现：filter_creators / plan_invite_batch / check_negotiation_items + CLI
├── fixtures/fixtures.json    # 达人、项目、报价线程、逐行邀请结果、坏 JSON 与 429/401/403 样本
├── test_agent_bridge.py      # 12 个 unittest 用例（含模块级 call_tool、已提交产物与生成结果一致性校验）
├── README.md                 # 本文件
├── report.md                 # 程序生成的报告（与仓库根目录 report.md 内容一致）
└── errors.log                # 程序生成的异常隔离日志（与仓库根目录 errors.log 内容一致）
```

## 依赖与运行环境

- Python 3.10+（本机实测 Python 3.12.7）
- 仅使用标准库（`argparse`、`json`、`os`、`urllib.request`、`urllib.error`、`pathlib`、`unittest` 等），**无第三方依赖**
- 默认 `mock` 后端不发任何网络请求；`--backend https` 为真实 HTTPS 替换位，Token 只从环境变量 `PINPAI_AGENT_TOKEN` 读取，不写入仓库、不在代码中硬编码

## 命令

```bash
# 1) 生成报告与异常日志（同时写入 agent_bridge/ 和仓库根目录，保证两份副本一致）
python agent_bridge/agent_bridge.py \
  --fixtures agent_bridge/fixtures/fixtures.json \
  --output-dir agent_bridge \
  --root-dir .

# 2) 运行单元测试
python -m unittest discover -s agent_bridge -p "test_*.py" -v

# 3) 验证确定性（连续两次运行，sha256 必须一致）
sha256sum agent_bridge/report.md report.md agent_bridge/errors.log errors.log
python agent_bridge/agent_bridge.py --fixtures agent_bridge/fixtures/fixtures.json --output-dir agent_bridge --root-dir .
sha256sum agent_bridge/report.md report.md agent_bridge/errors.log errors.log

# 4) 真实 HTTPS 替换位（示意，不提交任何 Token）
export PINPAI_AGENT_BASE_URL="https://<host>"
export PINPAI_AGENT_TOKEN="<server-side-issued-token>"
python agent_bridge/agent_bridge.py --backend https --base-url "$PINPAI_AGENT_BASE_URL" --token-env PINPAI_AGENT_TOKEN
```

## 源码结构

- `filter_creators(creators, criteria) -> list`
  - 默认 `platform=TikTok`、`region=Global`、`language=all`、`mode=pro`；`mode=keyword` 时按 `aiQuery` 匹配 `name`
  - `hasContact != true` 一律排除；输出剔除 `email` 字段；按 `creatorId` 升序稳定排序
  - 未知筛选参数抛 `ToolError('forbidden_param')`
- `plan_invite_batch(creators, project) -> dict`
  - 输入超过 1000 行整批拒绝（`rejected=true`, `reason=too_many_rows`）
  - 按去重后的有效邮箱计单批 200 上限，超出部分 `skipped/batch_cap_exceeded`
  - 行级状态：`queued`、`skipped/no_email`、`skipped/project_expired`、`skipped/already_queued`、`skipped/already_sent`、`duplicate/duplicate_in_request`、`duplicate/duplicate_email`；行内携带自定义邮箱字段（`customEmail` 等）标 `skipped/forbidden_custom_email`
  - 输出不包含任何收件邮箱
- `check_negotiation_items(items, deliverables) -> dict`
  - 只校验长度与逐项对应（`deliverable` 与 `price`），返回 `aligned`、`blockers`、`writesPerformed=0`、`writeAllowed=false`
- `MockBackend.call_tool(tool_name, params)`：只读 fixtures，不联网；对 `plan_invite_batch` 拒绝 `email/emails/customEmail/...`，对 `draft_negotiation` 拒绝 `threadVersion/idempotencyKey/eventId/submit/apply/write`
- `HttpToolBackend.call_tool(...)`：真实 HTTPS 替换位，`429` 读取 `Retry-After` 并映射为 `rate_limited`；`401/403` 映射为 `auth_error`；所有错误**不透出上游错误正文**
- `call_tool(tool_name, params)`：模块级可 mock 入口，默认使用基于打包 fixtures 的 `MockBackend`；可传入 `backend` 替换为 `HttpToolBackend` 或其他后端；`build_report` 内部也通过它调用工具
- `build_report(fixtures, backend)`：确定性生成 `report.md` 与 `errors.log`；缺字段、坏 JSON、`429`、`401/403` 四类异常分别隔离记录，单条失败不中断其他对象

## 实测结果（本机真实运行）

### 单元测试

命令：`python -m unittest discover -s agent_bridge -p "test_*.py" -v`

```text
test_check_negotiation_items_alignment (test_agent_bridge.FilterAndPlanTests.test_check_negotiation_items_alignment) ... ok
test_filter_criteria_keyword_and_defaults (test_agent_bridge.FilterAndPlanTests.test_filter_criteria_keyword_and_defaults) ... ok
test_filter_excludes_no_contact (test_agent_bridge.FilterAndPlanTests.test_filter_excludes_no_contact) ... ok
test_plan_invite_200_unique_email_cap (test_agent_bridge.FilterAndPlanTests.test_plan_invite_200_unique_email_cap) ... ok
test_plan_invite_rejects_over_1000_rows (test_agent_bridge.FilterAndPlanTests.test_plan_invite_rejects_over_1000_rows) ... ok
test_plan_invite_row_statuses_and_no_custom_email (test_agent_bridge.FilterAndPlanTests.test_plan_invite_row_statuses_and_no_custom_email) ... ok
test_call_tool_mock_guards_and_https_seam (test_agent_bridge.ReportAndBackendTests.test_call_tool_mock_guards_and_https_seam) ... ok
test_drain_budget_exceeded_needs_retry (test_agent_bridge.ReportAndBackendTests.test_drain_budget_exceeded_needs_retry) ... ok
test_error_isolation_and_categories (test_agent_bridge.ReportAndBackendTests.test_error_isolation_and_categories) ... ok
test_module_level_call_tool_default_and_mockable (test_agent_bridge.ReportAndBackendTests.test_module_level_call_tool_default_and_mockable) ... ok
test_report_deterministic_and_copies_identical (test_agent_bridge.ReportAndBackendTests.test_report_deterministic_and_copies_identical) ... ok

----------------------------------------------------------------------
Ran 12 tests

OK
```

### CLI 运行输出

```text
wrote report.md (4978 chars) and errors.log (5 entries)
output dir: H:\code\pinpai\agent_bridge
root copy dir: H:\code\pinpai
```

### 确定性验证（连续两次运行 sha256 一致）

```text
6965aafbc885c6dddc23674a1f66e16f9a5fd057f20a083d9a44662f2f968a2e *agent_bridge/report.md
6965aafbc885c6dddc23674a1f66e16f9a5fd057f20a083d9a44662f2f968a2e *report.md
6958820289a308ac4f74b59b6c1a9e9050e79801671791af2ab2280c9d1ba0a6 *agent_bridge/errors.log
6958820289a308ac4f74b59b6c1a9e9050e79801671791af2ab2280c9d1ba0a6 *errors.log
```

第二次运行后 sha256 不变；`agent_bridge/` 与根目录两份副本逐字节一致。

### 输出示例（`errors.log` 全文，5 条）

```json
{"category": "需补信息", "code": "missing_field", "message": "missing required field: creatorId", "object": "creator#12"}
{"category": "需补信息", "code": "json_parse_error", "message": "JSONDecodeError at line 1 column 50", "object": "quoteThread:Q-BAD"}
{"category": "成本受限", "code": "rate_limited", "message": "HTTP 429; Retry-After=60s; 上游正文已隐藏，未发上游重试、不预扣积分", "object": "screen_creators:quota-001", "retryAfter": 60, "status": 429}
{"category": "需人确认", "code": "auth_error", "message": "HTTP 401; 上游正文已隐藏; 需人工检查接入凭据", "object": "plan_invite_batch:auth-001", "status": 401}
{"category": "越权拒绝", "code": "auth_error", "message": "HTTP 403; 上游正文已隐藏; 品牌身份或资源归属校验未通过", "object": "draft_negotiation:auth-002", "status": 403}
```

`report.md` 按第 2 题 `category` 分为五组（可推进 / 需补信息 / 需人确认 / 越权拒绝 / 成本受限），每组表格列为：对象标识 / 分类 / 证据 / 建议下一步。

### 关键词自查

- `grep -c '已发送' agent_bridge/report.md` → `0`（报告中不出现「已发送」，`drain_budget_exceeded` 行写「需重试」）
- 源码中无 `sk-` 前缀密钥；仅通过环境变量名 `PINPAI_AGENT_TOKEN` 引用凭据

## 已核对结论（本人实际跑出或核对过）

| 结论 | 依据 |
| --- | --- |
| 12 个单测全绿 | `python -m unittest discover -s agent_bridge -p "test_*.py" -v` 输出 `Ran 12 tests` / `OK` |
| 报告确定、两份副本一致 | 连跑两次后 `sha256sum`：两份 `report.md` 同为 `6965aafb…`，两份 `errors.log` 同为 `69588202…` |
| `skipped`/`duplicate` 不写「已发送」 | `grep -c '已发送' agent_bridge/report.md` 返回 `0` |
| `drain_budget_exceeded` 归入「成本受限」且标「需重试」 | `report.md` 中 `invite-result:row-6:C005` 行；单测 `test_drain_budget_exceeded_needs_retry` |
| 四类异常隔离且不透出上游正文 | `errors.log` 5 条（`missing_field`/`json_parse_error`/`rate_limited`/`auth_error` 401 与 403）；断言不含上游正文 |
| 无硬编码密钥 | 源码扫描无 `sk-`；HTTPS 后端仅读环境变量 `PINPAI_AGENT_TOKEN` |
| 重跑后工作区干净 | 运行 CLI 后 `git status --short` 为空（`.gitattributes` 固定 LF） |
| 未验证 | `--backend https` 未连真实服务端，仅覆盖「未配置 base URL」「无 token」两条分支 |

## 密钥与敏感文件自查

- 仓库不含密钥、Token、会话凭据或 `.env`：`git ls-files` 无 `.env`/`secret`/`token`/`credential` 命名文件；`.gitignore` 排除 `.env`、`.env.*`。
- 源码只引用环境变量名 `PINPAI_AGENT_TOKEN` / `PINPAI_AGENT_BASE_URL`，无任何真实值；`sk-` 扫描无匹配。
- 提交前执行 `git status --short` 确认无敏感或临时文件；运行 CLI 重生成产物后工作区仍为空。

## 已知边界

- `plan_invite_batch` 只出计划，不调用发送、不落库；异步投递的排空预算由服务端负责，逐行结果样本来自 `fixtures.inviteRows`
- `filter_creators` 在 `mode=keyword` 且 `aiQuery` 为空时不做名称过滤
- 所有输出均为 UTF-8、LF、无时间戳与随机值
