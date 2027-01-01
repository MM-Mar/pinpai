# 笔试提交仓库：品牌达人合作平台 Agent Bridge

面向评阅人：本仓库为技术实习生（AI Agent 研发工具方向）笔试提交物，仓库 Public，无需登录即可查看与运行。

## 一、3 分钟复现（评阅人视角）

环境：Python 3.10+（本机 3.12.7），零第三方依赖，无需联网、无需任何密钥。

```bash
git clone https://github.com/MM-Mar/pinpai.git && cd pinpai

# 1) 跑单测：11 个用例
python -m unittest discover -s agent_bridge -p "test_*.py" -v

# 2) 生成报告与错误日志（同时写 agent_bridge/ 与仓库根目录）
python agent_bridge/agent_bridge.py \
  --fixtures agent_bridge/fixtures/fixtures.json \
  --output-dir agent_bridge --root-dir .

# 3) 核对确定性：再跑一次，两次 sha256 必须一致，且 git status 应为空
sha256sum agent_bridge/report.md report.md agent_bridge/errors.log errors.log
python agent_bridge/agent_bridge.py --fixtures agent_bridge/fixtures/fixtures.json --output-dir agent_bridge --root-dir .
sha256sum agent_bridge/report.md report.md agent_bridge/errors.log errors.log
git status --short
```

预期：`Ran 11 tests` / `OK`；`wrote report.md (4978 chars) and errors.log (5 entries)`；两次哈希相同（`report.md` `6965aafb…68a2e`，`errors.log` `69588202…1ba0a6`）；`git status --short` 无输出。

## 二、目录与提交物对照

| 路径 | 内容 | 对应题目 |
| --- | --- | --- |
| `answer.md` | 第 1、2、4 题正文 + 加分题（顶部有评分点对照表） | 1 / 2 / 4 / 加分 |
| `agent_bridge/agent_bridge.py` | `filter_creators`、`plan_invite_batch`、`check_negotiation_items`、`MockBackend`/`HttpToolBackend`、报告生成与 CLI | 3 |
| `agent_bridge/fixtures/fixtures.json` | 达人/项目/报价线程/逐行结果/坏 JSON/429·401·403 样本 | 3 |
| `agent_bridge/test_agent_bridge.py` | 11 个单测 | 3 |
| `agent_bridge/README.md` | 运行命令、依赖、实测输出、已核对结论 | 3 |
| `agent_bridge/report.md` | 按 `category` 五组输出 | 3 |
| `agent_bridge/errors.log` | 四类异常隔离日志（5 条 JSON） | 3 |
| `report.md` / `errors.log` | 与 `agent_bridge/` 下同名文件逐字节一致的副本 | 3 |
| `docs/development-plan.md` | 开发计划书（分支/合并/测试/自查） | 过程文档 |
| `CLAUDE.md`、`docs/agents/*` | mattpocock-skills 仓库配置 | 过程配置 |
| `.gitattributes` / `.gitignore` | 固定 LF 行尾、排除 `__pycache__` 与 `.env` | 工程约束 |

## 三、怎么读结果

- `report.md` 按五个 `category` 分组：可推进 / 需补信息 / 需人确认 / 越权拒绝 / 成本受限，每行是「对象标识 / 分类 / 证据 / 建议下一步」。
- 关键语义：`queued` = 已入队不等于已送达；`skipped`/`duplicate` 均未发送；`failed/drain_budget_exceeded` 归入「成本受限」并标「需重试」，绝不标 sent。
- `errors.log` 每行一条 JSON，四类异常（缺字段、坏 JSON、429、401/403）分别隔离，不含上游错误正文。

## 四、边界与未做

- 默认 `mock` 后端只读本地 fixtures，不发任何网络请求，不执行发送/提交/改数据。
- `--backend https` 只是替换位：未连真实服务端，单测只覆盖「未配置 base URL」「未设置 `PINPAI_AGENT_TOKEN`」两条分支；Token 只从环境变量读取，仓库无任何密钥。
- 分支历史：每个阶段一个短分支，`--no-ff` 合并回 `main`，见 `git log --graph --oneline`。
