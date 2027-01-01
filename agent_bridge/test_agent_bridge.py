import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import agent_bridge as ab

FIXTURES_PATH = HERE / 'fixtures' / 'fixtures.json'


def load_fixtures():
    with open(FIXTURES_PATH, 'r', encoding='utf-8') as handle:
        return json.load(handle)


def build_creators(count, start=1):
    rows = []
    for number in range(start, start + count):
        rows.append({
            'creatorId': 'X%04d' % number,
            'name': 'Creator %d' % number,
            'platform': 'TikTok',
            'region': 'Global',
            'language': 'en-US',
            'skinTone': 'light',
            'followers': 100000,
            'avgViews': 10000,
            'gender': 'female',
            'hasContact': True,
            'email': 'x%04d@example.test' % number,
        })
    return rows


class FilterAndPlanTests(unittest.TestCase):
    def setUp(self):
        self.fixtures = load_fixtures()
        self.creators = self.fixtures['creators']

    def test_filter_excludes_no_contact(self):
        matched = ab.filter_creators(self.creators)
        ids = [item['creatorId'] for item in matched]
        self.assertNotIn('C004', ids)
        self.assertNotIn('C003', ids)
        self.assertTrue(all(item['hasContact'] is True for item in matched))
        self.assertTrue(all('email' not in item for item in matched))
        self.assertEqual(ids, sorted(ids))

    def test_filter_criteria_keyword_and_defaults(self):
        matched = ab.filter_creators(self.creators)
        self.assertEqual(
            [item['creatorId'] for item in matched],
            ['C001', 'C002', 'C005', 'C006', 'C007', 'C008', 'C009', 'C010', 'C012'],
        )
        keyword = ab.filter_creators(self.creators, {'mode': 'keyword', 'aiQuery': 'skincare'})
        self.assertEqual([item['creatorId'] for item in keyword], ['C006'])
        pro_ignores_query = ab.filter_creators(self.creators, {'mode': 'pro', 'aiQuery': 'skincare'})
        self.assertEqual(len(pro_ignores_query), len(matched))
        ranged = ab.filter_creators(self.creators, {
            'followerMin': 10000, 'followerMax': 80000,
            'avgViewsMin': 5000, 'avgViewsMax': 30000,
            'gender': 'male', 'skinTone': 'dark',
        })
        self.assertEqual([item['creatorId'] for item in ranged], ['C005'])
        with self.assertRaises(ab.ToolError) as ctx:
            ab.filter_creators(self.creators, {'unknownField': 1})
        self.assertEqual(ctx.exception.code, 'forbidden_param')

    def test_plan_invite_200_unique_email_cap(self):
        creators = build_creators(205)
        duplicate = dict(creators[0])
        duplicate['creatorId'] = 'X-DUP'
        creators.insert(200, duplicate)
        project = {'projectId': 'P-CAP', 'status': 'active', 'deliverables': ['Video'],
                   'alreadyQueued': [], 'alreadySent': []}
        plan = ab.plan_invite_batch(creators, project)
        self.assertFalse(plan['rejected'])
        self.assertEqual(plan['rowCount'], 206)
        self.assertEqual(plan['queuedUniqueEmails'], 200)
        self.assertEqual(plan['summary']['queued'], 200)
        self.assertEqual(plan['rows'][199]['status'], 'queued')
        self.assertEqual(plan['rows'][200]['status'], 'duplicate')
        self.assertEqual(plan['rows'][200]['reason'], 'duplicate_email')
        tail = plan['rows'][201:]
        self.assertEqual(len(tail), 5)
        self.assertTrue(all(row['status'] == 'skipped' and row['reason'] == 'batch_cap_exceeded' for row in tail))
        self.assertNotIn('@example.test', json.dumps(plan, ensure_ascii=False))

    def test_plan_invite_row_statuses_and_no_custom_email(self):
        backend = ab.MockBackend(self.fixtures)
        ids = ['C001', 'C007', 'C008', 'C009', 'C012', 'C001']
        plan = backend.call_tool('plan_invite_batch', {'projectId': 'P001', 'creatorIds': ids})
        rows = plan['rows']
        self.assertEqual(
            [(row['creatorId'], row['status'], row['reason']) for row in rows],
            [
                ('C001', 'queued', 'queued'),
                ('C007', 'queued', 'queued'),
                ('C008', 'duplicate', 'duplicate_email'),
                ('C009', 'skipped', 'no_email'),
                ('C012', 'skipped', 'already_queued'),
                ('C001', 'duplicate', 'duplicate_in_request'),
            ],
        )
        expired = backend.call_tool('plan_invite_batch', {'projectId': 'P002', 'creatorIds': ['C010']})
        self.assertEqual(expired['rows'][0]['reason'], 'project_expired')
        injected = [{'creatorId': 'C001', 'hasContact': True,
                     'email': 'server@example.test', 'customEmail': 'hacker@evil.test'}]
        injected_plan = ab.plan_invite_batch(injected, self.fixtures['projects'][0])
        self.assertEqual(injected_plan['rows'][0]['reason'], 'forbidden_custom_email')
        self.assertEqual(injected_plan['queuedUniqueEmails'], 0)
        self.assertNotIn('hacker@evil.test', json.dumps(injected_plan))

    def test_plan_invite_rejects_over_1000_rows(self):
        creators = build_creators(1001)
        project = {'projectId': 'P-BIG', 'status': 'active', 'deliverables': ['Video']}
        plan = ab.plan_invite_batch(creators, project)
        self.assertTrue(plan['rejected'])
        self.assertEqual(plan['reason'], 'too_many_rows')
        self.assertEqual(plan['rows'], [])
        self.assertEqual(plan['rowLimit'], 1000)

    def test_check_negotiation_items_alignment(self):
        items = [{'deliverable': '60s Video', 'price': 500}, {'deliverable': 'Story Post', 'price': 200}]
        ok = ab.check_negotiation_items(items, ['60s Video', 'Story Post'])
        self.assertTrue(ok['aligned'])
        self.assertEqual(ok['blockers'], [])
        self.assertEqual(ok['writesPerformed'], 0)
        self.assertFalse(ok['writeAllowed'])
        short = ab.check_negotiation_items(items[:1], ['60s Video', 'Story Post'])
        self.assertFalse(short['aligned'])
        self.assertTrue(any('length_mismatch' in item for item in short['blockers']))
        renamed = ab.check_negotiation_items(
            [{'deliverable': 'Reel', 'price': 1}, {'deliverable': 'Story Post', 'price': 2}],
            ['60s Video', 'Story Post'])
        self.assertFalse(renamed['aligned'])
        self.assertTrue(any('deliverable_mismatch' in item for item in renamed['blockers']))
        bad_price = ab.check_negotiation_items(
            [{'deliverable': '60s Video', 'price': True}], ['60s Video'])
        self.assertFalse(bad_price['aligned'])


class ReportAndBackendTests(unittest.TestCase):
    def setUp(self):
        self.fixtures = load_fixtures()

    def test_drain_budget_exceeded_needs_retry(self):
        report, errors_text = ab.build_report(self.fixtures, ab.MockBackend(self.fixtures))
        drain_lines = [line for line in report.splitlines()
                       if 'drain_budget_exceeded' in line and 'invite-result' in line]
        self.assertEqual(len(drain_lines), 1)
        self.assertIn('需重试', drain_lines[0])
        self.assertIn('成本受限', drain_lines[0])
        self.assertNotIn('已发送', report)
        for line in report.splitlines():
            if 'invite-result' in line and ('skipped' in line or 'duplicate' in line):
                self.assertNotIn('已发送', line)
        self.assertEqual(errors_text.count('drain_budget_exceeded'), 0)

    def test_error_isolation_and_categories(self):
        report, errors_text = ab.build_report(self.fixtures, ab.MockBackend(self.fixtures))
        entries = [json.loads(line) for line in errors_text.splitlines() if line.strip()]
        self.assertEqual(len(entries), 5)
        self.assertEqual(
            sorted(entry['code'] for entry in entries),
            ['auth_error', 'auth_error', 'json_parse_error', 'missing_field', 'rate_limited'],
        )
        by_object = {entry['object']: entry for entry in entries}
        self.assertEqual(by_object['creator#12']['code'], 'missing_field')
        self.assertEqual(by_object['creator#12']['category'], '需补信息')
        self.assertEqual(by_object['quoteThread:Q-BAD']['code'], 'json_parse_error')
        self.assertEqual(by_object['screen_creators:quota-001']['code'], 'rate_limited')
        self.assertEqual(by_object['screen_creators:quota-001']['retryAfter'], 60)
        self.assertEqual(by_object['screen_creators:quota-001']['category'], '成本受限')
        self.assertEqual(by_object['plan_invite_batch:auth-001']['category'], '需人确认')
        self.assertEqual(by_object['draft_negotiation:auth-002']['category'], '越权拒绝')
        for raw in ['quota exceeded for this account', 'invalid session credential',
                    'brand identity does not own thread', 'upstream detail']:
            self.assertNotIn(raw, report)
            self.assertNotIn(raw, errors_text)
        self.assertIn('quote-thread:Q001', report)
        self.assertIn('invite-result:row-1:C001', report)

    def test_module_level_call_tool_default_and_mockable(self):
        screen = ab.call_tool('screen_creators', {'criteria': {}})
        ids = [item['creatorId'] for item in screen['creators']]
        self.assertIn('C001', ids)
        self.assertNotIn('C004', ids)
        plan = ab.call_tool('plan_invite_batch', {'projectId': 'P001', 'creatorIds': ['C001']})
        self.assertEqual(plan['rows'][0]['status'], 'queued')
        custom = mock.Mock()
        custom.call_tool.return_value = {'ok': True}
        self.assertEqual(ab.call_tool('any_tool', {'a': 1}, backend=custom), {'ok': True})
        custom.call_tool.assert_called_once_with('any_tool', {'a': 1})
        with mock.patch.object(ab, 'call_tool', wraps=ab.call_tool) as spy:
            ab.build_report(self.fixtures, ab.MockBackend(self.fixtures))
        called_tools = [call.args[0] for call in spy.call_args_list]
        for expected in ('screen_creators', 'plan_invite_batch', 'draft_negotiation'):
            self.assertIn(expected, called_tools)

    def test_report_deterministic_and_copies_identical(self):
        first = ab.build_report(self.fixtures, ab.MockBackend(self.fixtures))
        second = ab.build_report(self.fixtures, ab.MockBackend(self.fixtures))
        self.assertEqual(first, second)
        with tempfile.TemporaryDirectory() as tmp:
            bridge_dir = Path(tmp) / 'bridge'
            repo_dir = Path(tmp) / 'repo'
            ab.write_outputs(bridge_dir, first[0], first[1], root_dir=repo_dir)
            self.assertEqual((bridge_dir / 'report.md').read_bytes(), (repo_dir / 'report.md').read_bytes())
            self.assertEqual((bridge_dir / 'errors.log').read_bytes(), (repo_dir / 'errors.log').read_bytes())
            with contextlib.redirect_stdout(io.StringIO()):
                code = ab.main(['--fixtures', str(FIXTURES_PATH), '--output-dir', str(bridge_dir),
                                '--root-dir', str(repo_dir)])
            self.assertEqual(code, 0)
            self.assertEqual((bridge_dir / 'report.md').read_text(encoding='utf-8'), first[0])
            self.assertEqual((repo_dir / 'errors.log').read_text(encoding='utf-8'), first[1])

    def test_committed_outputs_match_generated(self):
        report, errors_text = ab.build_report(self.fixtures, ab.MockBackend(self.fixtures))
        repo_root = HERE.parent
        self.assertEqual((HERE / 'report.md').read_text(encoding='utf-8'), report)
        self.assertEqual((HERE / 'errors.log').read_text(encoding='utf-8'), errors_text)
        self.assertEqual((repo_root / 'report.md').read_text(encoding='utf-8'), report)
        self.assertEqual((repo_root / 'errors.log').read_text(encoding='utf-8'), errors_text)
        self.assertEqual((HERE / 'report.md').read_bytes(), (repo_root / 'report.md').read_bytes())
        self.assertEqual((HERE / 'errors.log').read_bytes(), (repo_root / 'errors.log').read_bytes())

    def test_call_tool_mock_guards_and_https_seam(self):
        backend = ab.MockBackend(self.fixtures)
        with self.assertRaises(ab.ToolError) as ctx:
            backend.call_tool('plan_invite_batch', {'projectId': 'P001', 'email': 'custom@evil.test'})
        self.assertEqual(ctx.exception.code, 'forbidden_param')
        self.assertEqual(ctx.exception.category, '越权拒绝')
        with self.assertRaises(ab.ToolError) as ctx2:
            backend.call_tool('draft_negotiation',
                              {'threadId': 'Q001', 'threadVersion': 3, 'idempotencyKey': 'k-1'})
        self.assertEqual(ctx2.exception.code, 'forbidden_param')
        with self.assertRaises(ab.ToolError) as ctx3:
            backend.call_tool('screen_creators', {'fixtureError': 'screen_creators:quota-001'})
        self.assertEqual(ctx3.exception.status, 429)
        self.assertEqual(ctx3.exception.retry_after, 60)
        with mock.patch.dict(os.environ, {}, clear=True):
            https_backend = ab.HttpToolBackend(base_url='https://api.example.test')
            with self.assertRaises(ab.ToolError) as ctx4:
                https_backend.call_tool('screen_creators', {'criteria': {}})
        self.assertEqual(ctx4.exception.code, 'auth_required')
        with mock.patch.dict(os.environ, {}, clear=True):
            unconfigured = ab.HttpToolBackend()
            with self.assertRaises(ab.ToolError) as ctx5:
                unconfigured.call_tool('screen_creators', {})
        self.assertEqual(ctx5.exception.code, 'config_error')
        source = (HERE / 'agent_bridge.py').read_text(encoding='utf-8')
        self.assertNotIn('sk-', source)
        self.assertIn('PINPAI_AGENT_TOKEN', source)


if __name__ == '__main__':
    unittest.main()
