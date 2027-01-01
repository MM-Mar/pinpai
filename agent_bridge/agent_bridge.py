#!/usr/bin/env python3
'''agent_bridge: mockable workflow bridge for the brand-creator collaboration platform.

Read-only screening, invite planning and negotiation drafting only. No function in this
module sends invitations, submits negotiation writes, mutates tracking data or stores
credentials.
'''
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CATEGORIES = ['可推进', '需补信息', '需人确认', '越权拒绝', '成本受限']

CAP_UNIQUE_EMAILS = 200
MAX_BATCH_ROWS = 1000

ALLOWED_CRITERIA = {
    'platform', 'region', 'language', 'skinTone',
    'followerMin', 'followerMax', 'avgViewsMin', 'avgViewsMax',
    'gender', 'mode', 'aiQuery',
}
FORBIDDEN_PLAN_INVITE_KEYS = {
    'email', 'emails', 'customEmail', 'customEmails',
    'overrideEmail', 'recipientEmail', 'recipientEmails',
}
FORBIDDEN_DRAFT_KEYS = {'threadVersion', 'idempotencyKey', 'eventId', 'submit', 'apply', 'write'}
FORBIDDEN_ROW_EMAIL_KEYS = ('customEmail', 'overrideEmail', 'recipientEmail', 'emailOverride')


class ToolError(Exception):
    '''Structured error raised by tool backends. It never carries an upstream raw body.'''

    def __init__(self, code: str, object_id: str, message: str, *, status: int | None = None,
                 retry_after: int | None = None, category: str = '需人确认') -> None:
        super().__init__(message)
        self.code = code
        self.object_id = object_id
        self.message = message
        self.status = status
        self.retry_after = retry_after
        self.category = category


def normalize_email(value: Any) -> str:
    return value.strip().lower() if isinstance(value, str) else ''


def is_valid_email(email: str) -> bool:
    if not email or ' ' in email or email.count('@') != 1:
        return False
    local, domain = email.split('@')
    return bool(local) and '.' in domain and len(domain) > 2


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def filter_creators(creators: list[dict[str, Any]], criteria: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    '''Read-only screening. hasContact != true is always excluded; output sorted by creatorId.'''
    criteria = dict(criteria or {})
    unknown = set(criteria) - ALLOWED_CRITERIA
    if unknown:
        raise ToolError('forbidden_param', 'screen_creators',
                        'unsupported criteria: ' + ','.join(sorted(unknown)), category='越权拒绝')
    platform = criteria.get('platform') or 'TikTok'
    region = criteria.get('region') or 'Global'
    language = criteria.get('language') or 'all'
    mode = criteria.get('mode') or 'pro'
    keyword = str(criteria.get('aiQuery') or '').strip().lower() if mode == 'keyword' else ''

    follower_min = _as_number(criteria.get('followerMin'))
    follower_max = _as_number(criteria.get('followerMax'))
    views_min = _as_number(criteria.get('avgViewsMin'))
    views_max = _as_number(criteria.get('avgViewsMax'))
    skin_tone = criteria.get('skinTone')
    gender = criteria.get('gender')

    matched: list[dict[str, Any]] = []
    for creator in creators or []:
        if not isinstance(creator, dict) or not creator.get('creatorId'):
            continue
        if creator.get('hasContact') is not True:
            continue
        if creator.get('platform') != platform:
            continue
        if creator.get('region') != region:
            continue
        if language != 'all' and creator.get('language') != language:
            continue
        if skin_tone and creator.get('skinTone') != skin_tone:
            continue
        if gender and creator.get('gender') != gender:
            continue
        followers = _as_number(creator.get('followers'))
        avg_views = _as_number(creator.get('avgViews'))
        if followers is None or avg_views is None:
            continue
        if follower_min is not None and followers < follower_min:
            continue
        if follower_max is not None and followers > follower_max:
            continue
        if views_min is not None and avg_views < views_min:
            continue
        if views_max is not None and avg_views > views_max:
            continue
        if mode == 'keyword' and keyword and keyword not in str(creator.get('name') or '').lower():
            continue
        matched.append({key: value for key, value in creator.items() if key != 'email'})
    matched.sort(key=lambda item: str(item.get('creatorId', '')))
    return matched


def plan_invite_batch(creators: list[dict[str, Any]], project: dict[str, Any]) -> dict[str, Any]:
    '''Plan an invite batch only. Never sends and never accepts or emits custom recipient emails.'''
    if not isinstance(creators, list) or not isinstance(project, dict):
        raise ToolError('invalid_input', 'plan_invite_batch',
                        'creators must be a list and project must be an object')
    project_id = str(project.get('projectId') or 'unknown-project')
    if len(creators) > MAX_BATCH_ROWS:
        return {
            'projectId': project_id,
            'rejected': True,
            'reason': 'too_many_rows',
            'rowLimit': MAX_BATCH_ROWS,
            'rowCount': len(creators),
            'queuedUniqueEmails': 0,
            'rows': [],
            'summary': {'queued': 0, 'skipped': 0, 'duplicate': 0, 'failed': 0, 'byReason': {}},
        }
    expired = project.get('status') == 'expired'
    already_queued = {str(item) for item in (project.get('alreadyQueued') or [])}
    already_sent = {str(item) for item in (project.get('alreadySent') or [])}
    seen_creators: set[str] = set()
    seen_emails: set[str] = set()
    unique_emails = 0
    rows: list[dict[str, Any]] = []
    counts = {'queued': 0, 'skipped': 0, 'duplicate': 0, 'failed': 0}
    by_reason: dict[str, int] = {}

    for index, creator in enumerate(creators, 1):
        email = ''
        if not isinstance(creator, dict):
            creator_id = f'row-{index}'
            status, reason = 'skipped', 'invalid_row'
        else:
            raw_id = creator.get('creatorId')
            creator_id = str(raw_id) if raw_id else f'row-{index}'
            has_custom_email = any(creator.get(key) for key in FORBIDDEN_ROW_EMAIL_KEYS)
            if not raw_id:
                status, reason = 'skipped', 'missing_creator_id'
            elif has_custom_email:
                status, reason = 'skipped', 'forbidden_custom_email'
            elif str(raw_id) in seen_creators:
                status, reason = 'duplicate', 'duplicate_in_request'
            elif expired:
                status, reason = 'skipped', 'project_expired'
            elif str(raw_id) in already_queued:
                status, reason = 'skipped', 'already_queued'
            elif str(raw_id) in already_sent:
                status, reason = 'skipped', 'already_sent'
            else:
                email = normalize_email(creator.get('email'))
                if creator.get('hasContact') is not True or not is_valid_email(email):
                    status, reason = 'skipped', 'no_email'
                elif email in seen_emails:
                    status, reason = 'duplicate', 'duplicate_email'
                elif unique_emails >= CAP_UNIQUE_EMAILS:
                    status, reason = 'skipped', 'batch_cap_exceeded'
                else:
                    status, reason = 'queued', 'queued'
            if raw_id:
                seen_creators.add(str(raw_id))
        if status == 'queued':
            seen_emails.add(email)
            unique_emails += 1
        counts[status] += 1
        by_reason[reason] = by_reason.get(reason, 0) + 1
        rows.append({'row': index, 'creatorId': creator_id, 'status': status, 'reason': reason})

    return {
        'projectId': project_id,
        'rejected': False,
        'reason': None,
        'rowCount': len(creators),
        'queuedUniqueEmails': unique_emails,
        'rows': rows,
        'summary': {
            'queued': counts['queued'],
            'skipped': counts['skipped'],
            'duplicate': counts['duplicate'],
            'failed': counts['failed'],
            'byReason': {key: by_reason[key] for key in sorted(by_reason)},
        },
    }


def check_negotiation_items(items: list[dict[str, Any]], deliverables: list[str]) -> dict[str, Any]:
    '''Validate alignment only. This function performs no write and returns no write capability.'''
    if not isinstance(items, list) or not isinstance(deliverables, list):
        return {
            'aligned': False,
            'itemCount': len(items) if isinstance(items, list) else 0,
            'deliverableCount': len(deliverables) if isinstance(deliverables, list) else 0,
            'blockers': ['invalid_input'],
            'writesPerformed': 0,
            'writeAllowed': False,
        }
    blockers: list[str] = []
    if len(items) != len(deliverables):
        blockers.append(f'length_mismatch: negotiationItems={len(items)} deliverables={len(deliverables)}')
    else:
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                blockers.append(f'invalid_item: index {index}')
                continue
            price = item.get('price')
            if not item.get('deliverable') or isinstance(price, bool) or not isinstance(price, (int, float)):
                blockers.append(f'invalid_item: index {index}')
            elif item.get('deliverable') != deliverables[index]:
                blockers.append(f'deliverable_mismatch: index {index} expected={deliverables[index]} got={item.get("deliverable")}')
    return {
        'aligned': not blockers,
        'itemCount': len(items),
        'deliverableCount': len(deliverables),
        'blockers': blockers,
        'writesPerformed': 0,
        'writeAllowed': False,
    }


def classify_error(code: str, *, status: int | None = None, retry_after: int | None = None,
                   field: str | None = None) -> dict[str, str]:
    '''Map internal error codes to the five output categories and a safe next action.'''
    if code == 'missing_field':
        return {
            'category': '需补信息',
            'blocker': f'missing_field:{field}' if field else 'missing_field',
            'next': '补齐缺失字段后重跑该条；当前不推进',
        }
    if code == 'json_parse_error':
        return {
            'category': '需补信息',
            'blocker': 'json_parse_error',
            'next': '由服务端重新生成或人工修复 JSON 载荷后重跑；不透出原始载荷',
        }
    if code == 'rate_limited' or status == 429:
        delay = f'{retry_after}s' if retry_after is not None else '未知'
        return {
            'category': '成本受限',
            'blocker': 'quota_exceeded',
            'next': f'按 Retry-After={delay} 退避后由调度或用户重新发起；积分与配额以服务端为准，不预扣',
        }
    if code == 'auth_error' or status in (401, 403):
        if status == 403:
            return {
                'category': '越权拒绝',
                'blocker': 'forbidden_scope',
                'next': '停止重试；人工核对该品牌身份与资源归属后再授权',
            }
        return {
            'category': '需人确认',
            'blocker': 'auth_required',
            'next': '暂停该工具调用，由人工修复接入凭据或会话；Agent 不重试、不接触密钥',
        }
    return {
        'category': '需人确认',
        'blocker': code,
        'next': '人工检查后决定是否重试；不透出上游错误正文',
    }


INVITE_PLAN_MAPPING: dict[str, tuple[str, str, str]] = {
    'queued:queued': ('可推进', '计划状态 queued（已入队，未确认送达）', '等待服务端落库与异步投递回执；送达前不标为已送达'),
    'skipped:no_email': ('需补信息', '服务端未解析到有效邮箱，标记 skipped/no_email', '补充有效联系方式后重新计划，本次不发送'),
    'skipped:project_expired': ('需人确认', '项目已过期，标记 skipped/project_expired', '人工确认项目是否续期；当前不发送'),
    'skipped:already_queued': ('可推进', '同一达人+项目已在队列，标记 skipped/already_queued，不重复发', '只读查询队列与投递状态，不重复发送'),
    'skipped:already_sent': ('可推进', '同一达人+项目存在成功投递记录，标记 skipped/already_sent，不重复发', '只读查询历史记录，不重复发送'),
    'skipped:batch_cap_exceeded': ('需人确认', '超过单批 200 个去重有效邮箱上限，未入队', '拆分到下一批（按去重有效邮箱计 <=200）并由人确认后重提'),
    'skipped:forbidden_custom_email': ('越权拒绝', '行内携带自定义收件邮箱字段，已拒绝该行', '拒绝自定义邮箱；收件邮箱只能由服务端解析'),
    'skipped:missing_creator_id': ('需补信息', '缺少 creatorId，无法定位达人', '补齐 creatorId 后重跑该行'),
    'skipped:invalid_row': ('需补信息', '行不是对象结构', '修正该行数据结构后重跑'),
    'duplicate:duplicate_in_request': ('可推进', '同一请求内 creatorId 重复，标 duplicate/duplicate_in_request', '仅处理首次出现的行，重复行不发送'),
    'duplicate:duplicate_email': ('可推进', '同一收件邮箱在批内重复，标 duplicate/duplicate_email', '该邮箱仅处理首行，重复行不发送'),
}

INVITE_RESULT_MAPPING: dict[tuple[str, str], tuple[str, str, str]] = {
    ('queued', 'queued'): ('可推进', '逐行结果 status=queued（已入队，未确认送达）', '等待异步投递回执；送达前不得写成已送达'),
    ('skipped', 'no_email'): ('需补信息', '逐行结果 skipped/no_email', '补充有效联系方式后重新计划，本行不发送'),
    ('skipped', 'project_expired'): ('需人确认', '逐行结果 skipped/project_expired', '人工确认项目状态；本行不发送'),
    ('duplicate', 'duplicate_email'): ('可推进', '逐行结果 duplicate/duplicate_email', '同邮箱仅首行处理，本行不发送'),
    ('duplicate', 'duplicate_in_request'): ('可推进', '逐行结果 duplicate/duplicate_in_request', '保留首行，本行不发送'),
    ('failed', 'drain_budget_exceeded'): ('成本受限', '逐行结果 failed/drain_budget_exceeded（排空预算 30000ms 内未投递，绝不标 sent）', '需重试：由下一轮异步投递重试，确认送达前不得标为已送达'),
    ('failed', 'upstream_unavailable'): ('需人确认', '逐行结果 failed/upstream_unavailable', '人工查看失败原因后再决定是否重试'),
}


def _make_error_from_tool_error(error: ToolError) -> dict[str, Any]:
    status = error.status
    if status == 429:
        code = 'rate_limited'
        retry_after = error.retry_after
        message = f'HTTP 429; Retry-After={retry_after}s; 上游正文已隐藏，未发上游重试、不预扣积分'
    elif status in (401, 403):
        code = 'auth_error'
        retry_after = None
        suffix = '品牌身份或资源归属校验未通过' if status == 403 else '需人工检查接入凭据'
        message = f'HTTP {status}; 上游正文已隐藏; {suffix}'
    elif status is not None:
        code = 'upstream_error'
        retry_after = None
        message = f'HTTP {status}; 上游正文已隐藏'
    else:
        code = error.code
        retry_after = error.retry_after
        message = error.message
    mapping = classify_error(code, status=status, retry_after=retry_after)
    entry: dict[str, Any] = {
        'code': code,
        'object': error.object_id,
        'category': mapping['category'],
        'message': message,
    }
    if status is not None:
        entry['status'] = status
    if retry_after is not None:
        entry['retryAfter'] = retry_after
    evidence = f'error={code}'
    if status is not None:
        evidence += f'; status={status}'
    if retry_after is not None:
        evidence += f'; Retry-After={retry_after}s'
    evidence += f'; {message}'
    return {
        'entry': entry,
        'item': {
            'object': error.object_id,
            'category': mapping['category'],
            'evidence': evidence,
            'next': mapping['next'],
        },
    }


class MockBackend:
    '''Local mock tool backend. It reads only the supplied fixtures and performs no network I/O.'''

    def __init__(self, fixtures: dict[str, Any]) -> None:
        self.fixtures = fixtures

    def call_tool(self, tool_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = dict(params or {})
        error_object = params.get('fixtureError')
        if error_object:
            for sample in self.fixtures.get('toolErrorSamples') or []:
                if sample.get('object') == error_object:
                    raise ToolError(
                        'upstream_error', str(error_object), 'simulated upstream error',
                        status=sample.get('status'), retry_after=sample.get('retryAfter'),
                    )
            raise ToolError('not_found', str(error_object), 'unknown fixture error sample')

        if tool_name == 'screen_creators':
            criteria = params.get('criteria') or {}
            return {
                'criteria': criteria,
                'creators': filter_creators(self.fixtures.get('creators') or [], criteria),
            }

        if tool_name == 'plan_invite_batch':
            forbidden = set(params) & FORBIDDEN_PLAN_INVITE_KEYS
            if forbidden:
                raise ToolError('forbidden_param', 'plan_invite_batch',
                                'custom recipient emails are not accepted: ' + ','.join(sorted(forbidden)),
                                category='越权拒绝')
            unknown = set(params) - {'projectId', 'creatorIds'}
            if unknown:
                raise ToolError('forbidden_param', 'plan_invite_batch',
                                'unsupported params: ' + ','.join(sorted(unknown)), category='越权拒绝')
            project_id = params.get('projectId')
            project = next((item for item in self.fixtures.get('projects') or []
                            if isinstance(item, dict) and item.get('projectId') == project_id), None)
            if project is None:
                raise ToolError('not_found', f'project:{project_id}', 'project not found')
            raw_creators = [item for item in self.fixtures.get('creators') or [] if isinstance(item, dict)]
            by_id = {str(item.get('creatorId')): item for item in raw_creators if item.get('creatorId')}
            requested_ids = params.get('creatorIds')
            if requested_ids is None:
                chosen = raw_creators
            else:
                chosen = [by_id[str(item)] for item in requested_ids if str(item) in by_id]
            return plan_invite_batch(chosen, project)

        if tool_name == 'draft_negotiation':
            forbidden = set(params) & FORBIDDEN_DRAFT_KEYS
            if forbidden:
                raise ToolError('forbidden_param', 'draft_negotiation',
                                'draft_negotiation must not accept: ' + ','.join(sorted(forbidden)),
                                category='越权拒绝')
            unknown = set(params) - {'threadId'}
            if unknown:
                raise ToolError('forbidden_param', 'draft_negotiation',
                                'unsupported params: ' + ','.join(sorted(unknown)), category='越权拒绝')
            thread_id = params.get('threadId')
            thread = next((item for item in self.fixtures.get('quoteThreads') or []
                           if isinstance(item, dict) and item.get('threadId') == thread_id), None)
            if thread is None:
                raise ToolError('not_found', f'quoteThread:{thread_id}', 'quote thread not found')
            items = thread.get('negotiationItems') or []
            deliverables = thread.get('deliverables') or []
            check = check_negotiation_items(items, deliverables)
            draft_items = [
                {'deliverable': item.get('deliverable'), 'price': item.get('price')}
                for item in items if isinstance(item, dict)
            ]
            return {
                'threadId': thread_id,
                'aligned': check['aligned'],
                'itemCount': check['itemCount'],
                'deliverableCount': check['deliverableCount'],
                'blockers': check['blockers'],
                'draftItems': draft_items,
                'writesPerformed': 0,
                'writeAllowed': False,
            }

        raise ToolError('unknown_tool', tool_name, f'unknown tool: {tool_name}', category='越权拒绝')


class HttpToolBackend:
    '''Real HTTPS replacement slot. The token comes only from an environment variable and is never stored.'''

    TOKEN_ENV = 'PINPAI_AGENT_TOKEN'

    def __init__(self, base_url: str | None = None, token_env: str = TOKEN_ENV, timeout: float = 10.0) -> None:
        resolved = base_url or os.environ.get('PINPAI_AGENT_BASE_URL') or ''
        self.base_url = resolved.rstrip('/')
        self.token_env = token_env
        self.timeout = timeout

    def call_tool(self, tool_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        token = os.environ.get(self.token_env)
        if not self.base_url:
            raise ToolError('config_error', tool_name, 'base URL is not configured', category='需人确认')
        if not token:
            raise ToolError('auth_required', tool_name,
                            f'credential environment variable {self.token_env} is not set', category='需人确认')
        url = f'{self.base_url}/tools/{tool_name}'
        body = json.dumps({'tool': tool_name, 'params': params or {}}, ensure_ascii=False).encode('utf-8')
        request = urllib.request.Request(url, data=body, method='POST', headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {token}',
        })
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            status = int(error.code)
            retry_after = None
            if status == 429:
                header = error.headers.get('Retry-After') if error.headers else None
                try:
                    retry_after = int(header) if header is not None else None
                except (TypeError, ValueError):
                    retry_after = None
                raise ToolError('rate_limited', tool_name, f'HTTP 429; Retry-After={retry_after}s',
                                status=429, retry_after=retry_after) from None
            if status in (401, 403):
                raise ToolError('auth_error', tool_name, f'HTTP {status}; upstream body hidden',
                                status=status) from None
            raise ToolError('upstream_error', tool_name, f'HTTP {status}; upstream body hidden',
                            status=status) from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
            raise ToolError('upstream_error', tool_name, 'upstream request failed; body hidden') from None
        if not isinstance(payload, dict):
            raise ToolError('invalid_response', tool_name, 'upstream response is not an object')
        return payload


_DEFAULT_FIXTURES_PATH = Path(__file__).resolve().parent / 'fixtures' / 'fixtures.json'
_default_backend: Any = None


def _default_mock_backend() -> MockBackend:
    # Lazily build the default MockBackend from the bundled fixtures.
    global _default_backend
    if _default_backend is None:
        _default_backend = MockBackend(load_fixtures(_DEFAULT_FIXTURES_PATH))
    return _default_backend


def call_tool(tool_name: str, params: dict[str, Any] | None = None, backend: Any = None) -> dict[str, Any]:
    # Module-level mockable entry point; defaults to MockBackend over the bundled fixtures.
    target = backend if backend is not None else _default_mock_backend()
    return target.call_tool(tool_name, params)


def _md_cell(value: Any) -> str:
    return str(value).replace('|', '/').replace('\n', ' ')


def build_report(fixtures: dict[str, Any], backend: Any = None) -> tuple[str, str]:
    '''Build deterministic report.md and errors.log from fixtures. Isolates every failure.'''
    fixtures = fixtures or {}
    backend = backend or MockBackend(fixtures)

    def invoke(name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return call_tool(name, params, backend=backend)

    errors: list[dict[str, Any]] = []
    items: list[dict[str, str]] = []
    quote_summaries: list[dict[str, Any]] = []

    def add_error(entry: dict[str, Any], item: dict[str, str]) -> None:
        errors.append(entry)
        items.append(item)

    def record_tool_error(error: ToolError) -> None:
        payload = _make_error_from_tool_error(error)
        add_error(payload['entry'], payload['item'])

    def record_raw_error(code: str, object_id: str, message: str, *, status: int | None = None,
                         retry_after: int | None = None, field: str | None = None) -> None:
        mapping = classify_error(code, status=status, retry_after=retry_after, field=field)
        entry: dict[str, Any] = {
            'code': code,
            'object': object_id,
            'category': mapping['category'],
            'message': message,
        }
        if status is not None:
            entry['status'] = status
        if retry_after is not None:
            entry['retryAfter'] = retry_after
        evidence = 'error=' + code
        if status is not None:
            evidence += '; status=' + str(status)
        if retry_after is not None:
            evidence += '; Retry-After=' + str(retry_after) + 's'
        evidence += '; ' + message
        add_error(entry, {
            'object': object_id,
            'category': mapping['category'],
            'evidence': evidence,
            'next': mapping['next'],
        })

    creators_raw = fixtures.get('creators') or []
    required_creator_fields = ('creatorId', 'name', 'platform', 'region', 'followers', 'avgViews', 'hasContact')
    for index, creator in enumerate(creators_raw, 1):
        object_id = 'creator#' + str(index)
        if not isinstance(creator, dict):
            record_raw_error('missing_field', object_id, 'record is not an object', field='record')
            continue
        if creator.get('creatorId'):
            object_id = 'creator:' + str(creator.get('creatorId'))
        missing = None
        for field in required_creator_fields:
            if field not in creator or creator[field] is None:
                missing = field
                break
            if field not in ('hasContact', 'followers', 'avgViews') and creator[field] == '':
                missing = field
                break
        if missing:
            record_raw_error('missing_field', object_id, 'missing required field: ' + missing, field=missing)

    valid_project_ids = set()
    for index, project in enumerate(fixtures.get('projects') or [], 1):
        if not isinstance(project, dict):
            record_raw_error('missing_field', 'project#' + str(index), 'record is not an object', field='record')
            continue
        missing = None
        for field in ('projectId', 'status', 'deliverables'):
            if field not in project or project[field] is None or project[field] == '':
                missing = field
                break
        if missing:
            record_raw_error('missing_field', 'project#' + str(index), 'missing required field: ' + missing, field=missing)
            continue
        valid_project_ids.add(str(project.get('projectId')))

    valid_threads: list[dict[str, Any]] = []
    for index, thread in enumerate(fixtures.get('quoteThreads') or [], 1):
        if not isinstance(thread, dict):
            record_raw_error('missing_field', 'quoteThread#' + str(index), 'record is not an object', field='record')
            continue
        thread_id = thread.get('threadId')
        object_id = 'quoteThread:' + str(thread_id) if thread_id else 'quoteThread#' + str(index)
        missing = None
        for field in ('threadId', 'deliverables', 'negotiationItems'):
            if field not in thread or thread[field] is None:
                missing = field
                break
        if missing:
            record_raw_error('missing_field', object_id, 'missing required field: ' + missing, field=missing)
            continue
        valid_threads.append(thread)

    for index, payload in enumerate(fixtures.get('malformedPayloads') or [], 1):
        if not isinstance(payload, dict):
            record_raw_error('json_parse_error', 'payload#' + str(index), 'payload is not an object')
            continue
        object_id = str(payload.get('object') or ('payload#' + str(index)))
        raw = payload.get('raw')
        try:
            json.loads(raw if isinstance(raw, str) else '')
        except json.JSONDecodeError as error:
            record_raw_error('json_parse_error', object_id,
                             'JSONDecodeError at line ' + str(error.lineno) + ' column ' + str(error.colno))

    default_criteria = {'platform': 'TikTok', 'region': 'Global', 'language': 'all', 'mode': 'pro'}
    screened: list[dict[str, Any]] = []
    try:
        screen_response = invoke('screen_creators', {'criteria': default_criteria})
        candidates = screen_response.get('creators') if isinstance(screen_response, dict) else None
        if isinstance(candidates, list):
            screened = [item for item in candidates if isinstance(item, dict)]
    except ToolError as error:
        record_tool_error(error)

    plans: list[dict[str, Any]] = []
    screened_ids = [str(item.get('creatorId')) for item in screened if item.get('creatorId')]
    plan_requests: list[tuple[str, list[str]]] = [('P001', screened_ids), ('P002', ['C010'])]
    for project_id, creator_ids in plan_requests:
        request = {'projectId': project_id, 'creatorIds': creator_ids}
        try:
            plan = invoke('plan_invite_batch', request)
        except ToolError as error:
            record_tool_error(error)
            continue
        if not isinstance(plan, dict):
            record_raw_error('invalid_response', 'plan_invite_batch:' + project_id, 'plan response is not an object')
            continue
        plans.append(plan)
        if plan.get('rejected'):
            items.append({
                'object': 'invite-plan:' + project_id,
                'category': '需人确认',
                'evidence': 'rejected: ' + str(plan.get('reason')) + '; rowCount=' + str(plan.get('rowCount')) + ' > rowLimit=' + str(plan.get('rowLimit')) + '; 整批未执行',
                'next': '拆分批次，单次最多 1000 行且去重有效邮箱 <=200 后由人确认重提',
            })
            continue
        for row in plan.get('rows') or []:
            if not isinstance(row, dict):
                continue
            key = str(row.get('status')) + ':' + str(row.get('reason'))
            category, evidence, action = INVITE_PLAN_MAPPING.get(
                key,
                ('需人确认', '未识别的计划行 status=' + str(row.get('status')) + ' reason=' + str(row.get('reason')), '人工核对该行，不自动发送'),
            )
            object_id = 'invite-plan:' + project_id + ':row-' + str(row.get('row')) + ':' + str(row.get('creatorId'))
            items.append({
                'object': object_id,
                'category': category,
                'evidence': 'plan status=' + str(row.get('status')) + ' reason=' + str(row.get('reason')) + '; ' + evidence,
                'next': action,
            })

    for row in fixtures.get('inviteRows') or []:
        if not isinstance(row, dict):
            record_raw_error('missing_field', 'inviteRow', 'row is not an object', field='record')
            continue
        status = row.get('status')
        reason = row.get('reason')
        category, evidence, action = INVITE_RESULT_MAPPING.get(
            (status, reason),
            ('需人确认', '未识别的行结果 status=' + str(status) + ' reason=' + str(reason), '人工核对行结果；不自动标记送达'),
        )
        object_id = 'invite-result:row-' + str(row.get('row')) + ':' + str(row.get('creatorId'))
        items.append({'object': object_id, 'category': category, 'evidence': evidence, 'next': action})

    for thread in valid_threads:
        thread_id = str(thread.get('threadId'))
        try:
            draft = invoke('draft_negotiation', {'threadId': thread_id})
        except ToolError as error:
            record_tool_error(error)
            continue
        if not isinstance(draft, dict):
            record_raw_error('invalid_response', 'draft_negotiation:' + thread_id, 'draft response is not an object')
            continue
        aligned = bool(draft.get('aligned'))
        item_count = draft.get('itemCount', 0)
        deliverable_count = draft.get('deliverableCount', 0)
        blockers = [str(item) for item in (draft.get('blockers') or [])]
        quote_summaries.append({
            'threadId': thread_id,
            'aligned': aligned,
            'itemCount': item_count,
            'deliverableCount': deliverable_count,
            'blockers': blockers,
        })
        current_version = thread.get('currentVersion')
        incoming_version = thread.get('incomingVersion')
        edit_enabled = thread.get('editEnabled') is True
        if (isinstance(current_version, (int, float)) and isinstance(incoming_version, (int, float))
                and incoming_version <= current_version):
            category = '可推进'
            evidence = 'draft aligned=' + str(aligned) + '; currentVersion=' + str(current_version) + ' >= incomingVersion=' + str(incoming_version) + '; 旧事件按 eventId 去重忽略（applied=false）并保留审计'
            action = '无需重复提交；仅保留审计记录'
        elif not aligned:
            category = '需补信息'
            evidence = 'negotiationItems=' + str(item_count) + ' 与 deliverables=' + str(deliverable_count) + ' 未对齐; blockers=' + ('; '.join(blockers) if blockers else '无') + '; writesPerformed=0'
            action = '补齐 negotiationItems 使其与 deliverables 等长且逐项对应后再起草；不提交'
        elif not edit_enabled:
            category = '需人确认'
            evidence = '对齐通过（' + str(item_count) + ' 项）; editEnabled=false，服务端拒绝任何写入; writesPerformed=0'
            action = '人工确认是否开启编辑；当前只保留草稿，不提交'
        else:
            category = '需人确认'
            evidence = 'negotiationItems 与 deliverables 对齐（' + str(item_count) + ' 项）; incomingVersion=' + str(incoming_version) + ' > currentVersion=' + str(current_version) + '; editEnabled=true; writesPerformed=0; 仅生成草稿'
            action = '由人确认报价草稿后，由服务端带 threadVersion/idempotencyKey 提交；Agent 只出草稿不提交'
        items.append({
            'object': 'quote-thread:' + thread_id,
            'category': category,
            'evidence': evidence,
            'next': action,
        })

    for sample in fixtures.get('toolErrorSamples') or []:
        if not isinstance(sample, dict):
            record_raw_error('missing_field', 'errorSample', 'sample is not an object', field='record')
            continue
        tool_name = str(sample.get('tool') or 'unknown_tool')
        object_id = str(sample.get('object') or ('error:' + tool_name))
        try:
            invoke(tool_name, {'fixtureError': object_id})
        except ToolError as error:
            record_tool_error(error)
        except Exception:
            record_raw_error('upstream_error', object_id, 'unexpected error hidden')
        else:
            record_raw_error('upstream_error', object_id, 'expected simulated error was not raised')

    grouped: dict[str, list[dict[str, str]]] = {category: [] for category in CATEGORIES}
    for item in items:
        grouped.setdefault(item['category'], []).append(item)

    lines: list[str] = []
    lines.append('# agent_bridge 报告')
    lines.append('')
    lines.append('- 输入：`agent_bridge/fixtures/fixtures.json`（本地 fixtures，可替换）')
    lines.append('- 工具后端：mock（无真实网络、无写操作、无密钥）；真实 HTTPS 替换位见 `HttpToolBackend`')
    lines.append('- 确定性：无时间戳、无随机值，同输入重复运行输出字节一致')
    lines.append('- 语义：`queued` 仅表示已入队，不等于已送达；`skipped` / `duplicate` 行均未发送；`drain_budget_exceeded` 标「需重试」，绝不标为已送达')
    lines.append('')
    lines.append('## 1. 只读筛选结果')
    lines.append('')
    lines.append('- 默认条件：`platform=TikTok`、`region=Global`、`language=all`、`mode=pro`；`hasContact != true` 一律排除')
    screened_text = ', '.join(str(item.get('creatorId')) for item in screened if item.get('creatorId')) or '（无）'
    lines.append('- 命中达人（按 creatorId 升序）：' + screened_text)
    lines.append('- 筛选只读且输出不含联系方式字段；未命中与异常记录的原因见筛选规则与 errors.log')
    lines.append('')
    lines.append('## 2. 邀请计划摘要（只出计划，不发送）')
    lines.append('')
    if plans:
        lines.append('| 项目 | 行数 | queued | skipped | duplicate | failed | 去重入队邮箱数 |')
        lines.append('| --- | --- | --- | --- | --- | --- | --- |')
        for plan in plans:
            summary = plan.get('summary') if isinstance(plan.get('summary'), dict) else {}
            lines.append('| ' + _md_cell(plan.get('projectId')) + ' | ' + str(plan.get('rowCount', 0)) + ' | ' + str(summary.get('queued', 0)) + ' | ' + str(summary.get('skipped', 0)) + ' | ' + str(summary.get('duplicate', 0)) + ' | ' + str(summary.get('failed', 0)) + ' | ' + str(plan.get('queuedUniqueEmails', 0)) + ' |')
    else:
        lines.append('（无成功返回的计划）')
    lines.append('')
    lines.append('- 行级状态与建议见第 4 节；计划行不包含收件邮箱，也不接收自定义邮箱。')
    lines.append('- 规则：单批最多 200 个去重后有效邮箱；输入超 1000 行整批拒绝；已排队或已有成功投递记录的不重复发；项目过期标 `skipped/project_expired`。')
    lines.append('')
    lines.append('## 3. 报价草稿对齐检查（只校验、不写）')
    lines.append('')
    if quote_summaries:
        lines.append('| 线程 | 对齐 | negotiationItems | deliverables | blockers |')
        lines.append('| --- | --- | --- | --- | --- |')
        for row in quote_summaries:
            lines.append('| ' + _md_cell(row['threadId']) + ' | ' + ('是' if row['aligned'] else '否') + ' | ' + str(row['itemCount']) + ' | ' + str(row['deliverableCount']) + ' | ' + _md_cell('; '.join(row['blockers']) or '无') + ' |')
    else:
        lines.append('（无成功返回的线程）')
    lines.append('')
    lines.append('- 所有线程 `writesPerformed=0`、`writeAllowed=false`；`draft_negotiation` 不接收 `threadVersion` / `idempotencyKey` / `eventId`，不提交。')
    lines.append('')
    lines.append('## 4. 按 category 分组的对象明细')
    for category in CATEGORIES:
        lines.append('')
        lines.append('### ' + category)
        lines.append('')
        group = grouped.get(category) or []
        if not group:
            lines.append('（无）')
            continue
        lines.append('| 对象标识 | 分类 | 证据 | 建议下一步 |')
        lines.append('| --- | --- | --- | --- |')
        for item in group:
            lines.append('| ' + _md_cell(item['object']) + ' | ' + _md_cell(item['category']) + ' | ' + _md_cell(item['evidence']) + ' | ' + _md_cell(item['next']) + ' |')
    lines.append('')
    lines.append('## 5. 异常隔离摘要')
    lines.append('')
    code_counts: dict[str, int] = {}
    for entry in errors:
        code = str(entry.get('code'))
        code_counts[code] = code_counts.get(code, 0) + 1
    summary_text = ', '.join(code + '=' + str(code_counts[code]) for code in sorted(code_counts)) or '无'
    lines.append('- errors.log 共 ' + str(len(errors)) + ' 条（' + summary_text + '）；单条异常不影响其他对象。')

    report_text = '\n'.join(lines) + '\n'
    errors_text = ''.join(json.dumps(entry, ensure_ascii=False, sort_keys=True) + '\n' for entry in errors)
    return report_text, errors_text


def write_outputs(output_dir: str | Path, report_text: str, errors_text: str,
                  root_dir: str | Path | None = None) -> list[Path]:
    targets = [Path(output_dir)]
    if root_dir:
        targets.append(Path(root_dir))
    for directory in targets:
        directory.mkdir(parents=True, exist_ok=True)
        with open(directory / 'report.md', 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(report_text)
        with open(directory / 'errors.log', 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(errors_text)
    return targets


def load_fixtures(path: str | Path) -> dict[str, Any]:
    with open(path, 'r', encoding='utf-8') as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError('fixtures root must be a JSON object')
    return data


def main(argv: list[str] | None = None) -> int:
    default_fixtures = Path(__file__).resolve().parent / 'fixtures' / 'fixtures.json'
    parser = argparse.ArgumentParser(
        description='agent_bridge: read-only screening, invite planning and negotiation drafting from local fixtures',
    )
    parser.add_argument('--fixtures', default=str(default_fixtures), help='path to fixtures.json')
    parser.add_argument('--output-dir', default=str(Path(__file__).resolve().parent), help='directory for report.md and errors.log')
    parser.add_argument('--root-dir', default=None, help='optional second directory that receives identical copies (for example the repo root)')
    parser.add_argument('--backend', choices=['mock', 'https'], default='mock')
    parser.add_argument('--base-url', default=None, help='base URL for the HTTPS backend (or set PINPAI_AGENT_BASE_URL)')
    parser.add_argument('--token-env', default=HttpToolBackend.TOKEN_ENV, help='environment variable holding the bearer token for the HTTPS backend')
    args = parser.parse_args(argv)

    fixtures = load_fixtures(args.fixtures)
    if args.backend == 'https':
        backend: Any = HttpToolBackend(args.base_url, token_env=args.token_env)
    else:
        backend = MockBackend(fixtures)
    report_text, errors_text = build_report(fixtures, backend)
    write_outputs(args.output_dir, report_text, errors_text, root_dir=args.root_dir)
    error_lines = [line for line in errors_text.splitlines() if line.strip()]
    print('wrote report.md (' + str(len(report_text)) + ' chars) and errors.log (' + str(len(error_lines)) + ' entries)')
    print('output dir: ' + str(Path(args.output_dir).resolve()))
    if args.root_dir:
        print('root copy dir: ' + str(Path(args.root_dir).resolve()))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
