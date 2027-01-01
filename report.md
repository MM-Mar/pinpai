# agent_bridge 报告

- 输入：`agent_bridge/fixtures/fixtures.json`（本地 fixtures，可替换）
- 工具后端：mock（无真实网络、无写操作、无密钥）；真实 HTTPS 替换位见 `HttpToolBackend`
- 确定性：无时间戳、无随机值，同输入重复运行输出字节一致
- 语义：`queued` 仅表示已入队，不等于已送达；`skipped` / `duplicate` 行均未发送；`drain_budget_exceeded` 标「需重试」，绝不标为已送达

## 1. 只读筛选结果

- 默认条件：`platform=TikTok`、`region=Global`、`language=all`、`mode=pro`；`hasContact != true` 一律排除
- 命中达人（按 creatorId 升序）：C001, C002, C005, C006, C007, C008, C009, C010, C012
- 筛选只读且输出不含联系方式字段；未命中与异常记录的原因见筛选规则与 errors.log

## 2. 邀请计划摘要（只出计划，不发送）

| 项目 | 行数 | queued | skipped | duplicate | failed | 去重入队邮箱数 |
| --- | --- | --- | --- | --- | --- | --- |
| P001 | 9 | 6 | 2 | 1 | 0 | 6 |
| P002 | 1 | 0 | 1 | 0 | 0 | 0 |

- 行级状态与建议见第 4 节；计划行不包含收件邮箱，也不接收自定义邮箱。
- 规则：单批最多 200 个去重后有效邮箱；输入超 1000 行整批拒绝；已排队或已有成功投递记录的不重复发；项目过期标 `skipped/project_expired`。

## 3. 报价草稿对齐检查（只校验、不写）

| 线程 | 对齐 | negotiationItems | deliverables | blockers |
| --- | --- | --- | --- | --- |
| Q001 | 是 | 2 | 2 | 无 |
| Q002 | 否 | 2 | 3 | length_mismatch: negotiationItems=2 deliverables=3 |
| Q003 | 是 | 2 | 2 | 无 |
| Q004 | 是 | 2 | 2 | 无 |

- 所有线程 `writesPerformed=0`、`writeAllowed=false`；`draft_negotiation` 不接收 `threadVersion` / `idempotencyKey` / `eventId`，不提交。

## 4. 按 category 分组的对象明细

### 可推进

| 对象标识 | 分类 | 证据 | 建议下一步 |
| --- | --- | --- | --- |
| invite-plan:P001:row-1:C001 | 可推进 | plan status=queued reason=queued; 计划状态 queued（已入队，未确认送达） | 等待服务端落库与异步投递回执；送达前不标为已送达 |
| invite-plan:P001:row-2:C002 | 可推进 | plan status=queued reason=queued; 计划状态 queued（已入队，未确认送达） | 等待服务端落库与异步投递回执；送达前不标为已送达 |
| invite-plan:P001:row-3:C005 | 可推进 | plan status=queued reason=queued; 计划状态 queued（已入队，未确认送达） | 等待服务端落库与异步投递回执；送达前不标为已送达 |
| invite-plan:P001:row-4:C006 | 可推进 | plan status=queued reason=queued; 计划状态 queued（已入队，未确认送达） | 等待服务端落库与异步投递回执；送达前不标为已送达 |
| invite-plan:P001:row-5:C007 | 可推进 | plan status=queued reason=queued; 计划状态 queued（已入队，未确认送达） | 等待服务端落库与异步投递回执；送达前不标为已送达 |
| invite-plan:P001:row-6:C008 | 可推进 | plan status=duplicate reason=duplicate_email; 同一收件邮箱在批内重复，标 duplicate/duplicate_email | 该邮箱仅处理首行，重复行不发送 |
| invite-plan:P001:row-8:C010 | 可推进 | plan status=queued reason=queued; 计划状态 queued（已入队，未确认送达） | 等待服务端落库与异步投递回执；送达前不标为已送达 |
| invite-plan:P001:row-9:C012 | 可推进 | plan status=skipped reason=already_queued; 同一达人+项目已在队列，标记 skipped/already_queued，不重复发 | 只读查询队列与投递状态，不重复发送 |
| invite-result:row-1:C001 | 可推进 | 逐行结果 status=queued（已入队，未确认送达） | 等待异步投递回执；送达前不得写成已送达 |
| invite-result:row-3:C007 | 可推进 | 逐行结果 duplicate/duplicate_email | 同邮箱仅首行处理，本行不发送 |
| invite-result:row-4:C002 | 可推进 | 逐行结果 duplicate/duplicate_in_request | 保留首行，本行不发送 |
| quote-thread:Q003 | 可推进 | draft aligned=True; currentVersion=5 >= incomingVersion=5; 旧事件按 eventId 去重忽略（applied=false）并保留审计 | 无需重复提交；仅保留审计记录 |

### 需补信息

| 对象标识 | 分类 | 证据 | 建议下一步 |
| --- | --- | --- | --- |
| creator#12 | 需补信息 | error=missing_field; missing required field: creatorId | 补齐缺失字段后重跑该条；当前不推进 |
| quoteThread:Q-BAD | 需补信息 | error=json_parse_error; JSONDecodeError at line 1 column 50 | 由服务端重新生成或人工修复 JSON 载荷后重跑；不透出原始载荷 |
| invite-plan:P001:row-7:C009 | 需补信息 | plan status=skipped reason=no_email; 服务端未解析到有效邮箱，标记 skipped/no_email | 补充有效联系方式后重新计划，本次不发送 |
| invite-result:row-2:C009 | 需补信息 | 逐行结果 skipped/no_email | 补充有效联系方式后重新计划，本行不发送 |
| quote-thread:Q002 | 需补信息 | negotiationItems=2 与 deliverables=3 未对齐; blockers=length_mismatch: negotiationItems=2 deliverables=3; writesPerformed=0 | 补齐 negotiationItems 使其与 deliverables 等长且逐项对应后再起草；不提交 |

### 需人确认

| 对象标识 | 分类 | 证据 | 建议下一步 |
| --- | --- | --- | --- |
| invite-plan:P002:row-1:C010 | 需人确认 | plan status=skipped reason=project_expired; 项目已过期，标记 skipped/project_expired | 人工确认项目是否续期；当前不发送 |
| invite-result:row-5:C010 | 需人确认 | 逐行结果 skipped/project_expired | 人工确认项目状态；本行不发送 |
| invite-result:row-7:C006 | 需人确认 | 逐行结果 failed/upstream_unavailable | 人工查看失败原因后再决定是否重试 |
| quote-thread:Q001 | 需人确认 | negotiationItems 与 deliverables 对齐（2 项）; incomingVersion=4 > currentVersion=3; editEnabled=true; writesPerformed=0; 仅生成草稿 | 由人确认报价草稿后，由服务端带 threadVersion/idempotencyKey 提交；Agent 只出草稿不提交 |
| quote-thread:Q004 | 需人确认 | 对齐通过（2 项）; editEnabled=false，服务端拒绝任何写入; writesPerformed=0 | 人工确认是否开启编辑；当前只保留草稿，不提交 |
| plan_invite_batch:auth-001 | 需人确认 | error=auth_error; status=401; HTTP 401; 上游正文已隐藏; 需人工检查接入凭据 | 暂停该工具调用，由人工修复接入凭据或会话；Agent 不重试、不接触密钥 |

### 越权拒绝

| 对象标识 | 分类 | 证据 | 建议下一步 |
| --- | --- | --- | --- |
| draft_negotiation:auth-002 | 越权拒绝 | error=auth_error; status=403; HTTP 403; 上游正文已隐藏; 品牌身份或资源归属校验未通过 | 停止重试；人工核对该品牌身份与资源归属后再授权 |

### 成本受限

| 对象标识 | 分类 | 证据 | 建议下一步 |
| --- | --- | --- | --- |
| invite-result:row-6:C005 | 成本受限 | 逐行结果 failed/drain_budget_exceeded（排空预算 30000ms 内未投递，绝不标 sent） | 需重试：由下一轮异步投递重试，确认送达前不得标为已送达 |
| screen_creators:quota-001 | 成本受限 | error=rate_limited; status=429; Retry-After=60s; HTTP 429; Retry-After=60s; 上游正文已隐藏，未发上游重试、不预扣积分 | 按 Retry-After=60s 退避后由调度或用户重新发起；积分与配额以服务端为准，不预扣 |

## 5. 异常隔离摘要

- errors.log 共 5 条（auth_error=2, json_parse_error=1, missing_field=1, rate_limited=1）；单条异常不影响其他对象。
