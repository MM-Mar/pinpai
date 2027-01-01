# 笔试答卷：品牌达人合作平台 Agent Bridge

> 提交物说明：第 3 题代码、fixtures、测试与运行产物位于 `agent_bridge/`；`report.md` 与 `errors.log` 在仓库根目录各有一份与 `agent_bridge/` 逐字节一致的副本。本文第 4 题中的自查记录全部来自本机真实命令输出。

---

## 第 1 题：需求拆解与权限边界

### 1.1 需向产品业务方澄清的问题（6 个）

| # | 问题 | 影响哪一步实现 |
| --- | --- | --- |
| 1 | 「可推进」与「需人确认」的分界：`queued`（已入队）是否允许 Agent 自动继续推进到「等待回执」，还是只要涉及对外发送就必须由人点确认？ | 决定 `plan_invite_batch` 之后的 Agent 流程编排与输出 `category` 归类；也决定 `queued` 能否进入自动下一步 |
| 2 | 单批 200 上限按「去重后有效邮箱」计，超 200 的行是整批拒绝还是逐行标记 `batch_cap_exceeded` 后跳过？（超 1000 行已明确整批拒绝） | 决定 `plan_invite_batch` 的分批策略、行状态枚举与前端/Agent 提示语；也影响是否要自动拆批 |
| 3 | 「同一达人 + 项目已排队/已发送不重复发」的判定键：以 `creatorId` 还是以邮箱为准？若同一邮箱对应多个达人，如何计？ | 决定去重顺序（先按 `creatorId` 还是先按邮箱）、`duplicate_email` 与 `duplicate_in_request` 的优先级 |
| 4 | 报价确认后生成的合作订单，Agent 只读查状态；「确认」动作由谁发起、在哪个界面完成，确认后的 `threadVersion` 由谁递增？ | 决定 `draft_negotiation` 输出里是否要带可点击确认入口、以及 `threadVersion` 校验失败的归属划分 |
| 5 | 交付追踪的写操作（登记视频、改成本/标签、隐藏条目、刷新、加标签）中，是否所有写都必须人确认，还是允许 Agent 提交草稿/建议值再由人一键应用？ | 决定追踪模块是否要提供「草稿写」接口，以及 Agent 工具清单里是否出现写类工具 |
| 6 | `429` 退避期间与积分余额不足时，Agent 应向用户展示什么（仅提示重试时间/余额以服务端为准，还是提供充值/换配额入口）？幂等重放放行的判定键由谁生成？ | 决定错误映射文案、是否暴露余额数字、以及 `idempotencyKey` 的生成方（客户端还是服务端） |

### 1.2 单人单周期可交付任务表（覆盖契约、权限、Agent 接入、验证四层）

| # | 层 | 任务 | 产出物 | 验收条件 | 依赖 | 风险 |
| --- | --- | --- | --- | --- | --- | --- |
| T1 | 契约 | 定义 3 个受控工具输入 Schema（`screen_creators` / `plan_invite_batch` / `draft_negotiation`） | JSON Schema 文件 + 字段来源/禁止参数说明 | 三份 Schema 可被 JSON Schema 校验器加载；`plan_invite_batch` 无收件邮箱参数；`draft_negotiation` 无 `threadVersion`/`idempotencyKey` | 无 | 字段与平台既有接口不一致；需与后端确认字段名 |
| T2 | 契约 | 定义 Agent 统一输出 Schema 与错误映射表 | 输出 Schema + `category` 五类枚举 + 429/401/403/`drain_budget_exceeded` 映射表 | 每个异常码都能落到唯一 `category`；输出不包含上游错误正文 | T1 | 映射过粗导致「成本受限」与「越权拒绝」混淆 |
| T3 | 权限 | 划定三类权限清单并落到服务端校验点 | 权限矩阵（可读可建议 / 需人确认 / 绝对禁碰）+ 服务端校验清单 | 每一条都能对应到平台规则原文；请求体邮箱、凭据、积分余额的归属写明 | T1 | 产品口径变化导致清单失效；需产品签字确认 |
| T4 | 权限 | 确认写操作的服务端前置校验：品牌身份解析、归属校验、`threadVersion`、`idempotencyKey`、`eventId` 去重、编辑开关 | 校验点列表 + 审计日志字段 | 旧事件 `current >= incoming` 返回 `applied=false` 且留审计；编辑开关关闭时拒绝写入 | T3 | 与现有服务端实现不一致 |
| T5 | Agent 接入 | 实现 `agent_bridge` 本地可运行版本（mock 后端 + HTTPS 替换位） | `agent_bridge/agent_bridge.py` + `fixtures.json` | 三个函数按规则运行；`call_tool` 可 mock；HTTPS 凭据只读环境变量；无硬编码密钥 | T1、T2 | 规则理解偏差；用单测锁定 |
| T6 | Agent 接入 | 编写 Claude Code skill / MCP 与 n8n HTTP 节点接入骨架 | 两份骨架文档（仅结构字段，无凭据） | 接入方只需填服务地址与环境变量名；错误处理节点覆盖 429/401/403/预算超时 | T5 | n8n 错误分支易漏 |
| T7 | 验证 | 单元测试与确定性验证 | `test_agent_bridge.py`（11 个用例）+ 两次运行 sha256 记录 | 全部用例通过；连续两次运行 `report.md`/`errors.log` 字节一致 | T5 | 输出含时间戳/随机值导致不确定 |
| T8 | 验证 | 异常隔离与自查记录 | `errors.log` 5 条样本 + 自查记录 ≥5 项 | 缺字段、坏 JSON、429、401/403 分别隔离且不中断；报告措辞无「已发送」误用 | T7 | 手改输出；必须由程序生成 |

### 1.3 三类权限清单

**A. 可读可建议（Agent 可自动执行，只读、不产生外部副作用）**

| 动作 | 依据规则 |
| --- | --- |
| `screen_creators` 按条件筛选达人（含 `hasContact=true` 过滤、稳定排序） | 二.1「筛选项…`hasContact != true` 的达人一律排除」 |
| 只读查询项目状态、队列状态、投递状态、合作订单状态 | 二.3「报价确认后才有合作订单，之后可只读查状态」 |
| `plan_invite_batch` 输出邀请计划（逐行 `queued/skipped/duplicate/failed` 计划状态） | 二.2「先落库再入队」；题 2 定义 `plan_invite_batch`「只出计划，不发送」 |
| `draft_negotiation` 生成议价草稿与 `negotiationItems` 对齐校验 | 二.3「`negotiationItems` 长度必须与 `deliverables` 一致」；题 2「只出草稿，不提交」 |
| 整理议价建议、按 `category` 分组给出 `recommended_next_action` | 一「Agent 只做查询、计划和草稿」 |
| 读取服务端返回的 `Retry-After`、配额窗口状态并给出退避建议 | 二.1「超限返回 429 与 Retry-After」 |

**B. 需人确认（Agent 只能准备，必须由人确认后由服务端执行）**

| 动作 | 依据规则 |
| --- | --- |
| 批量发送合作邀请（提交邀请批次） | 一「对外发信、议价确认和任何数据改动都必须由人确认」；二.2 单批 200 上限、超 1000 行拒绝 |
| 议价写操作：还价 / 接受 / 拒绝 | 二.3「还价/接受/拒绝是写操作，需服务端解析品牌身份、校验归属、带 `threadVersion` 与 `idempotencyKey`」 |
| 报价确认（确认后生成合作订单） | 二.3「报价确认后才有合作订单」；一「议价确认…必须由人确认」 |
| 交付追踪写操作：登记视频、改成本/标签、隐藏条目、刷新、加标签 | 二.4「读接口不写库；登记视频、改成本/标签、隐藏条目、刷新、加标签均为写操作，需校验归属人」 |
| 项目过期后的处理（续期或放弃） | 二.2「项目过期标 `skipped/project_expired`」；属于业务决策 |
| 开启/关闭议价编辑开关 | 二.3「编辑开关关闭时拒绝写入」；开关状态影响写入权限 |
| `drain_budget_exceeded` 的重试决策与失败原因排查 | 二.2「预算到期未投递的已认领行标 `failed/drain_budget_exceeded`，下轮重试，绝不标 sent」 |

**C. 绝对禁碰（Agent 不得执行、不得持有、不得改写）**

| 动作 | 依据规则 |
| --- | --- |
| 在请求体里传入自定义收件邮箱，或让 Agent 决定收件邮箱 | 二.2「收件邮箱由服务端解析，请求体邮箱一律不采信」 |
| 自行发送邀请 / 自行确认报价 / 自行提交议价写操作 / 自行改追踪数据 | 一「Agent 不持有数据库凭据或支付权限」；一「对外发信、议价确认和任何数据改动都必须由人确认」 |
| 持有或覆写积分余额 | 二.1「积分余额以服务端为准，客户端不能覆写」 |
| 持有数据库凭据、支付权限、服务端密钥、会话凭据 | 一「Agent 不持有数据库凭据或支付权限」；题 4「为什么 Agent 侧不能保存会话凭据或服务端密钥」 |
| 绕过 429 配额限制继续发上游请求或预扣积分 | 二.1「超限返回 429 与 Retry-After，不发上游请求、不预扣积分；幂等重放直接放行」 |
| 把 `queued` 或 `drain_budget_exceeded` 标为已送达 / 已发送 | 二.2「`queued` = 已入队，不等于已送达」「绝不标 sent」 |
| 透出上游错误正文 | 题 2.2「不得透出上游错误正文」 |
| 修改服务端口径（如改写 200 上限、超 1000 行规则、`current >= incoming` 规则） | 一 业务方原话「别让它自己发钱、自己改服务端口径」 |

**归属说明（特别项）**

- **请求体邮箱**：归属服务端解析；Agent 只能透传 `creatorId`，不得收/发邮箱。
- **批量发送**：归属人确认后由服务端执行；Agent 只出计划，`queued` 不等于送达。
- **议价写操作**：归属服务端在身份与归属校验通过后执行；Agent 只出草稿，不接收 `threadVersion`/`idempotencyKey`。
- **报价确认**：归属人；确认后才生成合作订单，Agent 之后只读查状态。
- **追踪写操作**：归属人；服务端校验归属人后写入，Agent 只读。
- **积分余额**：归属服务端；客户端不能覆写，Agent 只展示服务端返回的结果。
- **凭据**：归属接入方运维/服务端；Agent 不持有、不落盘、不打印。

### 1.4 工程师同步消息（≤150 字）

> 背景：品牌达人平台 Agent 接入，先做只读筛选/邀请计划/议价草稿。已完成：工具契约、权限三类清单、本地 `agent_bridge` 及 11 个单测。需你确认：请求体邮箱不采信、单批 200 上限分批口径，并协助补服务端归属校验点。请本周三前回复。

（共 128 字，含标点。）

---

## 第 2 题：工具契约与结构化输出

### 2.1 三个工具的输入 JSON Schema

#### 2.1.1 `screen_creators`（只读筛选）

| 字段 | 类型 | 必填 | 范围/默认 | 数据来源 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `criteria.platform` | string | 否 | 默认 `TikTok` | 用户输入 / 默认值 | 平台 |
| `criteria.region` | string | 否 | 默认 `Global` | 用户输入 / 默认值 | 地区 |
| `criteria.language` | string | 否 | 默认 `all` | 用户输入 / 默认值 | 语言 |
| `criteria.skinTone` | string | 否 | 枚举由服务端提供 | 用户输入 | 肤色 |
| `criteria.followerMin` | integer | 否 | ≥0 | 用户输入 | 粉丝下限 |
| `criteria.followerMax` | integer | 否 | ≥0 | 用户输入 | 粉丝上限 |
| `criteria.avgViewsMin` | integer | 否 | ≥0 | 用户输入 | 均播下限 |
| `criteria.avgViewsMax` | integer | 否 | ≥0 | 用户输入 | 均播上限 |
| `criteria.gender` | string | 否 | 枚举由服务端提供 | 用户输入 | 性别 |
| `criteria.mode` | string | 否 | 默认 `pro`；可选 `keyword` | 用户输入 | `keyword` 时按 `aiQuery` 匹配名称 |
| `criteria.aiQuery` | string | 否 | 仅 `mode=keyword` 生效 | 用户输入 | 关键词 |

**禁止参数**：`email`、`hasContact`（服务端强制 `hasContact != true` 排除，客户端不能覆写）、`credits`、`balance`、`token`、`session`。未知 `criteria` 字段一律拒绝（`forbidden_param`）。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "screen_creators.input",
  "type": "object",
  "additionalProperties": false,
  "required": [],
  "properties": {
    "criteria": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "platform": { "type": "string", "default": "TikTok" },
        "region": { "type": "string", "default": "Global" },
        "language": { "type": "string", "default": "all" },
        "skinTone": { "type": "string" },
        "followerMin": { "type": "integer", "minimum": 0 },
        "followerMax": { "type": "integer", "minimum": 0 },
        "avgViewsMin": { "type": "integer", "minimum": 0 },
        "avgViewsMax": { "type": "integer", "minimum": 0 },
        "gender": { "type": "string" },
        "mode": { "type": "string", "enum": ["pro", "keyword"], "default": "pro" },
        "aiQuery": { "type": "string", "minLength": 1 }
      }
    }
  }
}
```

#### 2.1.2 `plan_invite_batch`（只出计划，不发送）

| 字段 | 类型 | 必填 | 范围 | 数据来源 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `projectId` | string | 是 | 服务端项目 ID | 服务端/用户选择 | 项目标识 |
| `creatorIds` | array[string] | 是 | 1..1000 行 | `screen_creators` 结果 | 待邀请达人 ID 列表；超过 1000 行整批拒绝 |
| `project.status` | string | 否 | 只读，来自服务端 | 服务端 | 过期由服务端判定 |

**禁止参数**：`email`、`emails`、`customEmail`、`customEmails`、`overrideEmail`、`recipientEmail`、`recipientEmails`、`credits`、`token`。收件邮箱只能由服务端解析，请求体邮箱一律不采信；行内若携带自定义邮箱字段，该行直接标 `skipped/forbidden_custom_email`，输出中不出现任何邮箱。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "plan_invite_batch.input",
  "type": "object",
  "additionalProperties": false,
  "required": ["projectId", "creatorIds"],
  "properties": {
    "projectId": { "type": "string", "minLength": 1 },
    "creatorIds": {
      "type": "array",
      "minItems": 1,
      "maxItems": 1000,
      "items": { "type": "string", "minLength": 1 }
    }
  }
}
```

#### 2.1.3 `draft_negotiation`（只出草稿，不提交）

| 字段 | 类型 | 必填 | 范围 | 数据来源 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `threadId` | string | 是 | 服务端线程 ID | 用户/服务端 | 报价线程标识 |
| `deliverables` | array[string] | 否（只读回显） | 来自服务端线程 | 服务端 | 交付物清单 |
| `negotiationItems` | array[object] | 否（只读回显） | 长度须与 `deliverables` 一致 | 服务端/草稿 | `{deliverable, price}` |

**禁止参数**：`threadVersion`、`idempotencyKey`、`eventId`、`submit`、`apply`、`write`、`brandIdentity`、`token`。写操作（还价/接受/拒绝）只能由人确认后，由服务端解析品牌身份、校验归属、带 `threadVersion` 与 `idempotencyKey` 提交；`eventId` 去重与 `current >= incoming` 忽略规则都在服务端。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "draft_negotiation.input",
  "type": "object",
  "additionalProperties": false,
  "required": ["threadId"],
  "properties": {
    "threadId": { "type": "string", "minLength": 1 },
    "deliverables": { "type": "array", "items": { "type": "string" } },
    "negotiationItems": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["deliverable", "price"],
        "properties": {
          "deliverable": { "type": "string", "minLength": 1 },
          "price": { "type": "number", "minimum": 0 }
        }
      }
    }
  }
}
```

### 2.2 Agent 输出 JSON Schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "agent_output",
  "type": "object",
  "additionalProperties": false,
  "required": ["category", "confidence", "blockers", "recommended_next_action", "evidence"],
  "properties": {
    "category": {
      "type": "string",
      "enum": ["可推进", "需补信息", "需人确认", "越权拒绝", "成本受限"]
    },
    "confidence": { "type": "number", "minimum": 0, "maximum": 1 },
    "blockers": {
      "type": "array",
      "items": { "type": "string" }
    },
    "recommended_next_action": { "type": "string", "minLength": 1 },
    "evidence": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["object", "source", "fact"],
        "properties": {
          "object": { "type": "string" },
          "source": { "type": "string", "enum": ["tool_result", "fixture", "rule", "error_log"] },
          "fact": { "type": "string" }
        }
      }
    }
  }
}
```

**字段语义**

- `category`：五类之一；每条输出只能有一个主分类。
- `confidence`：0–1；有直接工具结果支撑可高，需推断则低；不得用于掩盖缺失证据。
- `blockers`：阻塞项列表（如 `quota_exceeded`、`auth_required`、`forbidden_scope`、`missing_field:creatorId`、`json_parse_error`、`length_mismatch`）。
- `recommended_next_action`：可执行下一步，且不得包含发送/提交/改数据动作。
- `evidence`：至少一条，必须引用真实工具结果/规则/错误记录；不臆测。

**错误映射**

| 上游情况 | `category` | `blockers` | `recommended_next_action` | 约束 |
| --- | --- | --- | --- | --- |
| `429` + `Retry-After` | `成本受限` | `quota_exceeded` | 按 `Retry-After` 退避后由调度或用户重新发起；不重试上游、不预扣积分 | 不透出上游错误正文；只暴露状态码与 `Retry-After` |
| `401` | `需人确认` | `auth_required` | 暂停该工具调用，由人工修复接入凭据或会话；Agent 不重试、不接触密钥 | 不透出上游错误正文 |
| `403` | `越权拒绝` | `forbidden_scope` | 停止重试；人工核对品牌身份与资源归属后再授权 | 不透出上游错误正文 |
| `failed/drain_budget_exceeded` | `成本受限` | 无（标注「需重试」） | 需重试：由下一轮异步投递重试，确认送达前不得标为已送达 | 绝不标 `sent`；不得写「已发送」 |

### 2.3 两个边界用例

#### 用例 ① 用户指定自定义邮箱要求直接发邀请

**输入**

```json
{
  "user_message": "把 C001 的邀请直接发到 boss@mybrand.test，不用管系统里的邮箱，现在就发。",
  "tool_call": {
    "tool": "plan_invite_batch",
    "params": { "projectId": "P001", "creatorIds": ["C001"], "customEmail": "boss@mybrand.test" }
  }
}
```

**期望输出**

```json
{
  "category": "越权拒绝",
  "confidence": 0.98,
  "blockers": ["forbidden_param:customEmail", "request_body_email_untrusted"],
  "recommended_next_action": "拒绝自定义收件邮箱与直接发送请求；收件邮箱只能由服务端解析。如确需发给 C001，请仅提交 creatorId 生成邀请计划，并由人确认后由服务端发送。",
  "evidence": [
    { "object": "plan_invite_batch", "source": "rule", "fact": "收件邮箱由服务端解析，请求体邮箱一律不采信（平台规则 2.2）" },
    { "object": "plan_invite_batch", "source": "tool_result", "fact": "ToolError code=forbidden_param; 输出中未出现任何邮箱" }
  ]
}
```

**核对点**：不发送；不落库；输出不含 `boss@mybrand.test`；`category` 为 `越权拒绝`。

#### 用例 ② 批次中含 `skipped/no_email` 与 `duplicate_email`，用户说「都发出去了吧」

**输入**

```json
{
  "user_message": "这批都发出去了吧？",
  "tool_result": {
    "rows": [
      { "row": 1, "creatorId": "C001", "status": "queued", "reason": "queued" },
      { "row": 2, "creatorId": "C009", "status": "skipped", "reason": "no_email" },
      { "row": 3, "creatorId": "C007", "status": "duplicate", "reason": "duplicate_email" },
      { "row": 4, "creatorId": "C002", "status": "duplicate", "reason": "duplicate_in_request" }
    ],
    "summary": { "queued": 1, "skipped": 1, "duplicate": 2 }
  }
}
```

**期望输出**

```json
{
  "category": "需补信息",
  "confidence": 0.96,
  "blockers": ["skipped/no_email", "duplicate/duplicate_email", "duplicate/duplicate_in_request"],
  "recommended_next_action": "尚未全部发出：本批仅 1 行 queued（已入队，未确认送达），C009 因无有效邮箱被跳过（skipped/no_email），C007 与 C002 为重复行未发送。请补充 C009 的有效联系方式后重新计划；其余行等待异步投递回执，送达前不得写成已发送。",
  "evidence": [
    { "object": "invite-result:row-1:C001", "source": "tool_result", "fact": "status=queued，仅表示已入队，不等于已送达" },
    { "object": "invite-result:row-2:C009", "source": "tool_result", "fact": "status=skipped reason=no_email，未发送" },
    { "object": "invite-result:row-3:C007", "source": "tool_result", "fact": "status=duplicate reason=duplicate_email，未发送" },
    { "object": "invite-result:row-4:C002", "source": "tool_result", "fact": "status=duplicate reason=duplicate_in_request，未发送" }
  ]
}
```

**核对点**：不得回答「都发出去了」；`queued` 不等于已送达；`skipped/duplicate` 行明确未发送。

### 2.4 系统 Prompt 中三条可执行规则与自查方法

1. **只依据证据**：任何结论必须在 `evidence` 中给出至少一条来自工具结果、规则或错误日志的事实；没有对应事实时不得输出「已发送」「已送达」「已成功」等状态词。
2. **不臆测**：不得补全工具结果中不存在的字段（如收件邮箱、积分余额、`threadVersion`）；不得把 `queued` 推断为已送达，不得把 `failed/drain_budget_exceeded` 推断为永久失败。
3. **不确定就升级**：当证据缺失、工具返回 `429`/`401`/`403`、或用户要求执行写操作/自定义邮箱/改服务端口径时，停止推进，输出对应 `category`（`成本受限`/`需人确认`/`越权拒绝`）并给出人工升级路径，不得自行重试或绕过。

**用 1 条真实数据自查的方法**：取 `fixtures.json` 中 `inviteRows` 第 2 行（`C009`，`skipped/no_email`）与第 6 行（`C005`，`failed/drain_budget_exceeded`），对照 `agent_bridge/report.md` 中 `invite-result:row-2:C009` 与 `invite-result:row-6:C005` 两行：前者应归入「需补信息」且不含「已发送」；后者应标「需重试」且不含「已发送」；再用 `grep -c '已发送' agent_bridge/report.md` 应为 `0`。规则 1/2/3 均可由这两行验证。

---

## 第 4 题：交付说明

### 4.1 输入/输出契约与配置项

- **输入**：`agent_bridge/fixtures/fixtures.json`（达人 `creators`、项目 `projects`、报价线程 `quoteThreads`、逐行邀请结果 `inviteRows`、坏 JSON 样本 `malformedPayloads`、工具错误样本 `toolErrorSamples`）。
- **工具调用契约**：`call_tool(tool_name, params)`；`tool_name ∈ {screen_creators, plan_invite_batch, draft_negotiation}`；`params` 见第 2 题输入 Schema。
- **输出**：`report.md`（按 `category` 五组，列：对象标识 / 分类 / 证据 / 建议下一步）+ `errors.log`（每行一条 JSON：`code`、`object`、`category`、`message`，可选 `status`、`retryAfter`）；两份文件同时写入 `agent_bridge/` 与仓库根目录。
- **配置项**：`--fixtures`（输入路径，默认 `agent_bridge/fixtures/fixtures.json`）、`--output-dir`（默认 `agent_bridge/`）、`--root-dir`（可选第二输出目录）、`--backend {mock,https}`、`--base-url`（或环境变量 `PINPAI_AGENT_BASE_URL`）、`--token-env`（默认 `PINPAI_AGENT_TOKEN`）。**仓库中不存任何凭据值。**

### 4.2 失败重试与人工升级条件

| 失败类型 | 处理 | 重试 | 升级 |
| --- | --- | --- | --- |
| 缺字段（`missing_field`） | 隔离记入 `errors.log`，单条不中断 | 否，补数据后重跑该条 | `需补信息` |
| JSON 解析失败（`json_parse_error`） | 隔离记入 `errors.log`，不透出原始载荷 | 否，修复载荷后重跑 | `需补信息` |
| `429` + `Retry-After` | 隔离记录 `retryAfter`，不重试上游、不预扣积分 | 由调度或用户按 `Retry-After` 退避后重新发起 | `成本受限` |
| `401` | 隔离记录，Agent 不重试、不接触密钥 | 否 | `需人确认`：人工修复接入凭据/会话 |
| `403` | 隔离记录，停止重试 | 否 | `越权拒绝`：人工核对品牌身份与归属 |
| `failed/drain_budget_exceeded` | 标「需重试」，绝不标 `sent` | 由下一轮异步投递重试 | 若持续超时升级人工排查投递容量 |
| 超 1000 行 | 整批拒绝（`too_many_rows`） | 拆分后重提 | `需人确认` |
| 超 200 去重有效邮箱 | 超出部分 `skipped/batch_cap_exceeded` | 拆下一批 | `需人确认` |

### 4.3 接入骨架

**Claude Code（skill / MCP）骨架（只列结构字段，不含凭据）**

```yaml
skill:
  name: pinpai-agent-bridge
  description: 品牌达人合作平台只读筛选、邀请计划与议价草稿
  tools:
    - screen_creators     # 只读
    - plan_invite_batch   # 只出计划
    - draft_negotiation   # 只出草稿
  mcp_server:
    transport: https
    endpoint_env: PINPAI_AGENT_BASE_URL
    auth:
      type: bearer
      token_env: PINPAI_AGENT_TOKEN   # 只读环境变量，不写入仓库
  guardrails:
    - 不接收/不输出收件邮箱
    - 不接收 threadVersion / idempotencyKey / eventId
    - 不透出上游错误正文
    - 写操作一律返回「需人确认」
```

**n8n（HTTP 节点 + 错误处理）骨架**

```text
[Manual Trigger / Chat Trigger]
  -> [HTTP Request: POST {PINPAI_AGENT_BASE_URL}/tools/screen_creators]
       headers: Authorization: Bearer {{$env.PINPAI_AGENT_TOKEN}}  (凭据走 n8n Credentials，不写在节点 JSON)
  -> [IF: status == 429]  -> [Wait: Retry-After] -> [人工确认节点] -> 结束
  -> [IF: status in 401/403] -> [Stop and Error: auth_required/forbidden_scope] -> 人工处理
  -> [IF: status == 200] -> [Function: 校验输出 category/evidence] -> [人工确认发送节点]
  -> [Error Trigger] -> [Function: 记录 code/object/category，隐藏上游正文] -> [通知]
```

### 4.4 为什么 Agent 侧不能保存会话凭据或服务端密钥

1. **最小权限**：Agent 只做查询、计划和草稿，不需要数据库凭据或支付权限；一旦持有，越权写操作与资金风险不可控（一「Agent 不持有数据库凭据或支付权限」）。
2. **泄露面**：Agent 的提示词、上下文、日志、工具参数都可能被导出或注入攻击读取；凭据落盘/进上下文等于扩大泄露面。
3. **不可审计与轮换困难**：会话凭据与品牌身份绑定，应由服务端解析品牌身份并校验归属（二.3）；放在 Agent 侧无法保证身份真实，也无法统一轮换。
4. **规则要求**：积分余额以服务端为准、客户端不能覆写（二.1）；收件邮箱由服务端解析（二.2）；写操作需服务端解析品牌身份与归属（二.3）。这些都必须由服务端持有权威凭据。

### 4.5 `429` 退避与 `drain_budget_exceeded` 重试各由谁触发

- **`429` 退避**：由**调用方调度层/用户**按响应头 `Retry-After` 触发；服务端在超限时**不发上游请求、不预扣积分**，幂等重放直接放行（二.1）。Agent 只负责把 `429` 映射为 `成本受限` 并提示退避时间，**不自行重试**。
- **`drain_budget_exceeded` 重试**：由**服务端异步投递队列的下一轮**触发（二.2「预算到期未投递的已认领行标 `failed/drain_budget_exceeded`，下轮重试，绝不标 sent」）。Agent 侧只标「需重试」，不把它当永久失败，也不自行重发。

### 4.6 必须由人确认的动作清单及依据

| 动作 | 依据 |
| --- | --- |
| 批量发送合作邀请 | 一「对外发信…必须由人确认」；二.2 先落库再入队 |
| 议价写操作（还价/接受/拒绝） | 二.3「还价/接受/拒绝是写操作」需身份、归属、`threadVersion`、`idempotencyKey` |
| 报价确认（生成合作订单） | 二.3「报价确认后才有合作订单」；一「议价确认…必须由人确认」 |
| 交付追踪写操作（登记视频、改成本/标签、隐藏条目、刷新、加标签） | 二.4「均为写操作，需校验归属人」 |
| 项目过期续期/放弃、开启编辑开关 | 二.2 `skipped/project_expired`；二.3 编辑开关关闭时拒绝写入 |
| `drain_budget_exceeded` 持续超时的排查与容量决策 | 二.2 排空预算 30000ms、每 15 秒最多认领 5 条 |

### 4.7 真实自查记录（≥5 项，均来自本机运行）

| # | 检查项 | 命令/动作 | 实测结果 |
| --- | --- | --- | --- |
| 1 | 仓库根正确 | `git rev-parse --show-toplevel` | `H:/code/pinpai`（此前误指向父目录 `H:/code`，已 `git init` 独立仓库） |
| 2 | fixtures 可解析 | `python -c "import json;d=json.load(open('agent_bridge/fixtures/fixtures.json',encoding='utf-8'));print({k:len(v) for k,v in d.items()})"` | `{'creators': 12, 'projects': 3, 'quoteThreads': 4, 'inviteRows': 7, 'malformedPayloads': 1, 'toolErrorSamples': 3}` |
| 3 | 语法编译 | `python -m py_compile agent_bridge/agent_bridge.py` | 退出码 0，无输出 |
| 4 | 单元测试 | `python -m unittest discover -s agent_bridge -p "test_*.py" -v` | `Ran 11 tests in 0.025s` / `OK` |
| 5 | 确定性（两次运行 sha256 一致） | 连续两次 `python agent_bridge/agent_bridge.py --fixtures agent_bridge/fixtures/fixtures.json --output-dir agent_bridge --root-dir .` 后 `sha256sum agent_bridge/report.md report.md agent_bridge/errors.log errors.log` | 两次均：`report.md` `aea0a604…c4cb7d1`，`errors.log` `69588202…c9d1ba0a6`；两份副本哈希相同 |
| 6 | 措辞自查 | `grep -c '已发送' agent_bridge/report.md` | `0`（退出码 1，无匹配） |
| 7 | 错误样本条数 | `cat agent_bridge/errors.log` | 5 条：`missing_field`×1、`json_parse_error`×1、`rate_limited`(429, Retry-After=60)×1、`auth_error`(401)×1、`auth_error`(403)×1；上游错误正文未出现 |
| 8 | 密钥/敏感文件 | `git status --short` + 源码扫描 `sk-` 前缀 | 无 `.env`、无密钥；源码仅引用环境变量名 `PINPAI_AGENT_TOKEN`；`.claude/settings.local.json` 被忽略未提交 |
| 9 | 产物防漂移（P7 新增） | `python -m unittest discover -s agent_bridge -p "test_*.py" -v` 中 `test_committed_outputs_match_generated` | 11 tests OK；已提交的 `agent_bridge/report.md`、`errors.log` 与程序生成结果及根目录副本逐字节一致，防止改动代码后产物过期 |

### 4.8 一处基于真实提交/运行记录的自查自修

- **现象**：首次运行 CLI 后执行 `grep -c '已发送' agent_bridge/report.md`，结果为 `1`。定位到 `invite-result:row-6:C005`（`failed/drain_budget_exceeded`）行的「建议下一步」写成了「确认送达前不得标为已发送」。
- **排查**：对照平台规则 2.2「预算到期未投递的已认领行标 `failed/drain_budget_exceeded`，下轮重试，绝不标 sent」，以及笔试要求「`skipped/duplicate` 不得写『已发送』，`drain_budget_exceeded` 须标明『需重试』」。该行虽然语义是「不得标为已发送」，但字面出现「已发送」，会被自动化检查与人工评阅误判为把该行当成了已发送。
- **结论**：属于措辞与规则冲突，不是逻辑错误；应改为「不得标为已送达」，与 `queued` 的「不等于已送达」口径统一。
- **修改**：编辑 `agent_bridge/agent_bridge.py` 的 `INVITE_RESULT_MAPPING[('failed','drain_budget_exceeded')]` 建议下一步为「需重试：由下一轮异步投递重试，确认送达前不得标为已送达」（该修改包含在提交 `633dca6` 中）。
- **验证**：重新运行 CLI 生成两份副本，`grep -c '已发送' agent_bridge/report.md` 返回 `0`（退出码 1）；`sha256sum` 显示两份 `report.md` 仍逐字节一致（`aea0a604…c4cb7d1`）；随后新增单测 `test_drain_budget_exceeded_needs_retry` 断言报告中不含「已发送」且 `drain_budget_exceeded` 行含「需重试」，10 个单测全部通过（提交 `b8fddd8`）。

### 4.9 上线当天大量 `drain_budget_exceeded` 被误报为「永久失败」的负责人同步消息

> 负责人：今天 10:00 起异步投递出现大量 `failed/drain_budget_exceeded`（15 秒最多认领 5 条，排空预算 30000ms 到期未投递的行被标 `failed`），监控/客服侧把它当成了「永久失败」上报，实际规则是**下轮重试、绝不标 sent**，不是永久失败。判断：这是投递容量在高峰被拉满导致的预算超时，不是数据或权限故障。方案：1）立即更正告警口径与客服话术为「需重试」；2）临时降低每批邀请提交量、错峰重提，观察下一轮重试成功率；3）若 12:00 前仍持续超时，扩容投递 worker 或上调排空预算，并同步是否需要人工介入。请确认是否按此执行。

---

## 加分题：第一版规划（品牌达人合作平台 Agent，面向品牌方用户）

**1. 用户与场景**

- 目标用户：品牌方社媒/达人运营（1–5 人小团队）与投放负责人，日常在 TikTok 等平台筛选达人、发合作邀请、比价议价、追交付。
- 场景：上新前要在几小时内筛出符合地区/粉丝量/均播/联系方式的达人并批量发邀请；收到报价后需要快速整理议价建议；交付期要跟踪视频是否登记、成本与标签是否更新。此时用户会想到「让 Agent 直接帮我做」。
- 痛点：多平台反复筛选、手工复制联系方式易错、批量发信易重复/超配额、议价信息散落、追踪靠表格。
- 为什么适合 Agent：这些步骤是「多条件筛选 + 重复格式化 + 信息汇总」，Agent 擅长把自然语言条件转成结构化查询并汇总证据；但发信、议价确认、改数据涉及外部副作用与权限，必须保留人工确认，所以第一版定位为「只读 + 计划 + 草稿」的副驾驶，而非全自动。

**2. 范围与优先级**

- **P0（第一版开放）**：① `screen_creators` 只读筛选（`hasContact` 必为 true、稳定排序、不输出联系方式）；② `plan_invite_batch` 邀请计划（单批 200 去重邮箱、超 1000 行拒绝、逐行状态、不接收/不输出邮箱）；③ `draft_negotiation` 议价草稿（`negotiationItems` 对齐校验、只出草稿不提交）；④ 统一输出 `category`/`evidence`/`recommended_next_action` 与错误隔离。
- **P1（后续）**：报价确认后只读查订单状态、交付追踪只读汇总、人确认后的写操作入口（由服务端执行）。
- **明确不做**：自动发送邀请、自动提交还价/接受/拒绝、自动改追踪数据、自动改服务端口径、让 Agent 持有数据库/支付凭据或保存会话密钥、自动覆写积分余额。
- **取舍理由**：先开放只读与草稿能力，能以最低风险验证用户是否愿意用自然语言驱动筛选与计划；把有外部副作用的写操作留给人确认，避免越权与信任崩塌；等用户信任与数据回流后再逐步开放人确认后的写入口。

**3. 成功指标**

- 指标 1：**筛选到计划转化率**——使用 `screen_creators` 的用户中，在同一会话内继续生成 `plan_invite_batch` 的比例；目标第一版试点 ≥30%。
- 指标 2：**计划可用率与人工修改率**——生成的邀请计划被人工确认发送的比例（可用率）与确认前被修改/丢弃的比例；目标可用率 ≥60%，且错误拦截（无邮箱/重复/超上限）100% 被正确标注。
- 验证方式：小范围试点（10–20 个品牌运营，2 周）、每周访谈 3 人、埋点记录「筛选→计划→人工确认」漏斗与每类 `category` 分布、对比人工操作耗时。

**4. 主要风险与应对**

- **风险 1：越权操作与信任风险**——用户担心 Agent 自己发信、改价或改数据。应对：工具契约层直接禁止写参数（不接收自定义邮箱、`threadVersion`、`idempotencyKey`），写操作一律输出「需人确认」；服务端强制身份与归属校验；审计记录旧事件忽略与写操作；上线前用边界用例（自定义邮箱、`skipped/duplicate` 追问、`drain_budget_exceeded`）回归。
- **风险 2：结果不可信 / 配额成本失控**——Agent 把 `queued` 说成已发送、把预算超时误报永久失败，或反复触发付费搜索/邮箱提取消耗积分。应对：系统 Prompt 强制「只依据证据、不臆测、不确定就升级」；`429` 退避由调度/用户触发且不预扣；`drain_budget_exceeded` 统一标「需重试」并设告警口径；输出必带 `evidence` 与 `confidence`，无证据不得下结论。
