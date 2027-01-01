# 笔试提交仓库：品牌达人合作平台 Agent Bridge

面向评阅人：本仓库为技术实习生（AI Agent 研发工具方向）笔试提交物，仓库 Public，无需登录即可查看与运行。

## 一、运行命令（3 分钟复现）

环境与依赖：Python 3.10+（本机实测 Python 3.12.7）；仅使用标准库，**零第三方依赖**；不联网、不需要任何密钥。

```bash
git clone https://github.com/MM-Mar/pinpai.git && cd pinpai

# 1) 单测：12 个用例
python -m unittest discover -s agent_bridge -p "test_*.py" -v

# 2) 生成 report.md 与 errors.log（同时写 agent_bridge/ 与仓库根目录）
python agent_bridge/agent_bridge.py \
  --fixtures agent_bridge/fixtures/fixtures.json \
  --output-dir agent_bridge --root-dir .

# 3) 确定性核对：再跑一次，两次 sha256 必须一致，且 git status 应为空
sha256sum agent_bridge/report.md report.md agent_bridge/errors.log errors.log
python agent_bridge/agent_bridge.py --fixtures agent_bridge/fixtures/fixtures.json --output-dir agent_bridge --root-dir .
sha256sum agent_bridge/report.md report.md agent_bridge/errors.log errors.log
git status --short
```

## 二、实测输出（本机真实运行，未改写）

### 1) 单元测试

```text
Ran 12 tests in 0.030s

OK
```

12 个用例：`test_filter_excludes_no_contact`、`test_filter_criteria_keyword_and_defaults`、`test_plan_invite_200_unique_email_cap`、`test_plan_invite_row_statuses_and_no_custom_email`、`test_plan_invite_rejects_over_1000_rows`、`test_check_negotiation_items_alignment`、`test_drain_budget_exceeded_needs_retry`、`test_error_isolation_and_categories`、`test_report_deterministic_and_copies_identical`、`test_committed_outputs_match_generated`、`test_call_tool_mock_guards_and_https_seam`、`test_module_level_call_tool_default_and_mockable`。

### 2) CLI 输出

```text
wrote report.md (4978 chars) and errors.log (5 entries)
output dir: H:\code\pinpai\agent_bridge
root copy dir: H:\code\pinpai
```

### 3) 连续两次运行的 sha256（一致，且两份副本逐字节相同）

```text
6965aafbc885c6dddc23674a1f66e16f9a5fd057f20a083d9a44662f2f968a2e *agent_bridge/report.md
6965aafbc885c6dddc23674a1f66e16f9a5fd057f20a083d9a44662f2f968a2e *report.md
6958820289a308ac4f74b59b6c1a9e9050e79801671791af2ab2280c9d1ba0a6 *agent_bridge/errors.log
6958820289a308ac4f74b59b6c1a9e9050e79801671791af2ab2280c9d1ba0a6 *errors.log
```

### 4) `errors.log` 全文（5 条，四类异常隔离，不含上游错误正文）

```json
{"category": "需补信息", "code": "missing_field", "message": "missing required field: creatorId", "object": "creator#12"}
{"category": "需补信息", "code": "json_parse_error", "message": "JSONDecodeError at line 1 column 50", "object": "quoteThread:Q-BAD"}
{"category": "成本受限", "code": "rate_limited", "message": "HTTP 429; Retry-After=60s; 上游正文已隐藏，未发上游重试、不预扣积分", "object": "screen_creators:quota-001", "retryAfter": 60, "status": 429}
{"category": "需人确认", "code": "auth_error", "message": "HTTP 401; 上游正文已隐藏; 需人工检查接入凭据", "object": "plan_invite_batch:auth-001", "status": 401}
{"category": "越权拒绝", "code": "auth_error", "message": "HTTP 403; 上游正文已隐藏; 品牌身份或资源归属校验未通过", "object": "draft_negotiation:auth-002", "status": 403}
```

### 5) 措辞与工作区状态

```text
grep -c '已发送' agent_bridge/report.md   →  0（退出码 1，无匹配）
git status --short                       →  无输出（工作区干净）
```

## 三、哪些结论是自己跑出来或核对过的

| 结论 | 核对方式 | 状态 |
| --- | --- | --- |
| 12 个单测全绿 | `python -m unittest discover -s agent_bridge -p "test_*.py" -v` → `Ran 12 tests` / `OK` | 本人跑出 |
| 报告确定、两份副本一致 | 连跑两次后 `sha256sum`：两份 `report.md` 同为 `6965aafb…`，两份 `errors.log` 同为 `69588202…` | 本人跑出 |
| `skipped`/`duplicate` 不写「已发送」 | `grep -c '已发送' agent_bridge/report.md` → `0` | 本人跑出 |
| `drain_budget_exceeded` 归「成本受限」且标「需重试」 | `report.md` 第 85 行 `invite-result:row-6:C005`；单测 `test_drain_budget_exceeded_needs_retry` | 本人跑出 |
| 四类异常隔离且不透出上游正文 | `errors.log` 5 条；单测断言不含 `upstream detail` 等正文 | 本人跑出 |
| 模块级 `call_tool` 默认 mock 且可替换 | 单测 `test_module_level_call_tool_default_and_mockable` | 本人跑出 |
| 无硬编码密钥 | 源码 `sk-` 扫描无匹配；HTTPS 后端仅读环境变量 `PINPAI_AGENT_TOKEN` | 本人核对 |
| 重跑后工作区干净 | 运行 CLI 后 `git status --short` 为空（`.gitattributes` 固定 LF） | 本人核对 |
| `--backend https` 真实服务端调用 | 未连真实服务端，仅覆盖「未配置 base URL」「未设 `PINPAI_AGENT_TOKEN`」两条分支 | **未验证** |

## 四、密钥与敏感文件自查

- 仓库不含任何密钥、Token、会话凭据或 `.env` 文件：`git ls-files` 中无 `.env`、`secret`、`token`、`credential` 命名的文件。
- 源码只引用环境变量名 `PINPAI_AGENT_TOKEN` / `PINPAI_AGENT_BASE_URL`，不含任何真实值；`.gitignore` 已排除 `.env`、`.env.*` 与 `.claude/settings.local.json`。
- 每次提交前均执行 `git status --short` 确认没有待提交的敏感文件或临时文件；运行 CLI 重新生成产物后工作区仍为空。
- 提交历史中的提交消息均为中文，分支与合并记录保留（见 `git log --graph --oneline`）。

## 五、目录与提交物对照

| 路径 | 内容 | 对应题目 |
| --- | --- | --- |
| `answer.md` | 第 1、2、4 题正文 + 加分题（顶部有评分点对照表） | 1 / 2 / 4 / 加分 |
| `agent_bridge/agent_bridge.py` | `filter_creators`、`plan_invite_batch`、`check_negotiation_items`、模块级 `call_tool`、`MockBackend`/`HttpToolBackend`、报告生成与 CLI | 3 |
| `agent_bridge/fixtures/fixtures.json` | 达人/项目/报价线程/逐行结果/坏 JSON/429·401·403 样本 | 3 |
| `agent_bridge/test_agent_bridge.py` | 12 个单测 | 3 |
| `agent_bridge/README.md` | 运行命令、依赖、实测输出、已核对结论、敏感文件自查 | 3 |
| `agent_bridge/report.md` | 按 `category` 五组输出 | 3 |
| `agent_bridge/errors.log` | 四类异常隔离日志（5 条 JSON） | 3 |
| `report.md` / `errors.log` | 与 `agent_bridge/` 下同名文件逐字节一致的副本 | 3 |
| `docs/development-plan.md` | 开发计划书（分支/合并/测试/自查） | 过程文档 |
| `CLAUDE.md`、`docs/agents/*` | mattpocock-skills 仓库配置 | 过程配置 |
| `.gitattributes` / `.gitignore` | 固定 LF 行尾、排除 `__pycache__` 与 `.env` | 工程约束 |

## 六、怎么读结果

- `report.md` 按五个 `category` 分组：可推进 / 需补信息 / 需人确认 / 越权拒绝 / 成本受限，每行是「对象标识 / 分类 / 证据 / 建议下一步」。
- 关键语义：`queued` = 已入队不等于已送达；`skipped`/`duplicate` 均未发送；`failed/drain_budget_exceeded` 归入「成本受限」并标「需重试」，绝不标 sent。
- `errors.log` 每行一条 JSON，四类异常（缺字段、坏 JSON、429、401/403）分别隔离，不含上游错误正文。

## 七、边界与未做

- 默认 `mock` 后端只读本地 fixtures，不发任何网络请求，不执行发送/提交/改数据。
- `--backend https` 只是替换位：未连真实服务端，单测只覆盖「未配置 base URL」「未设置 `PINPAI_AGENT_TOKEN`」两条分支；Token 只从环境变量读取，仓库无任何密钥。
- 异步投递的「每 15 秒最多 5 条、排空预算 30000ms」以 fixtures 逐行结果体现，不在本工具内模拟调度。
