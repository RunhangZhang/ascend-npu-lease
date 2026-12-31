"""Exercise the v2 client and launcher in memory. No key generation or network access."""
from contextlib import redirect_stderr, redirect_stdout
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import launch_ssh
import lease

SITE = dict(cluster='00000000-0000-4000-8000-000000000001',
            hosts=['192.0.2.11', '192.0.2.12'], enroll_path='/opt/example/enroll.py')
TASKS = {'train-32p': (16, 16), 'train-16p': (16, 0),
         'infer-8p': (8, 0), 'infer-16p': (8, 8)}


class DynamicTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'queue.json'
        lease.save_config(lease.site_path(self.path), SITE)
        self.agent = 'demo-infer_5'
        self.task = 'infer-8p'
        self.calls = []
        self.tamper = lambda op, reply: None
        transport = patch.object(lease.subprocess, 'run', side_effect=self.reply)
        process = patch.object(lease.subprocess, 'Popen')
        transport.start()
        self.launch = process.start()
        self.launch.return_value.wait.return_value = 0
        self.addCleanup(transport.stop)
        self.addCleanup(process.stop)

    def reply(self, cmd, **kwargs):
        request = json.loads(kwargs['input'])
        op = request.get('op', 'enroll')
        self.calls.append(op)
        self.assertEqual(request['cluster'], SITE['cluster'])
        if op == 'enroll':
            self.assertEqual(request, dict(v=1, cluster=SITE['cluster'], role=self.agent, key=self.pub))
            reply = dict(v=1, role=self.agent, cluster=SITE['cluster'], id='0123456789abcdef',
                         state='approved', fingerprint=self.fp)
        else:
            self.assertEqual(request['expect_role'], self.agent)
            # Existing identities configuring against a v1 server have no task yet.
            v = 1 if self.agent in lease.LEGACY and op=='status' else 2
            self.assertEqual(request['v'], v)
            self.assertEqual(cmd[-1], 'npu-lease-v%d' % v)
            reply = dict(v=v, cluster=SITE['cluster'], role=self.agent)
            if v == 2:
                reply['allowed_tasks'] = list(TASKS)
            if op in ('plan', 'poll'):
                self.assertEqual(request['task'], self.task)
            else:
                self.assertNotIn('task', request)
            grant = {h:list(range(n)) for h,n in zip(SITE['hosts'], TASKS[self.task]) if n}
            if op == 'plan':
                reply.update(candidates=[grant], task=self.task, active=[])
            elif op == 'status':
                reply.update(active=[], recent=[])
            else:
                state = {'poll':'reserved', 'begin':'running', 'renew':'running', 'finish':'done',
                         'uncertain':'quarantine', 'get':'queued', 'cancel':'cancelled'}[op]
                reply['ticket'] = dict(role=self.agent, task=self.task, seq=1, job=request['job'],
                                       state=state, allocation=grant, exclusive=False, host='auto',
                                       half='auto', detail='', held={} if state=='done' else grant)
        self.tamper(op, reply)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(reply).encode())

    def cli(self, *args):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['lease.py', '--config', str(self.path), *args]), \
                redirect_stdout(output), redirect_stderr(io.StringIO()):
            self.assertEqual(lease.main(), 0)
        return [json.loads(line) for line in output.getvalue().splitlines()] if args[0]=='onboard' \
            else json.loads(output.getvalue() or 'null')

    def connect(self):
        self.assertEqual(self.cli('configure', '--agent', self.agent, '--alias', 'demo')['state'], 'connected')

    def test_onboard_dynamic_and_reuse_existing_profile(self):
        blob = b'\0\0\0\x0bssh-ed25519\0\0\0\x20' + bytes(range(32))
        self.pub = 'ssh-ed25519 '+base64.b64encode(blob).decode()
        self.fp = 'SHA256:'+base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip('=')
        pub = self.path.with_suffix('.pub')
        pub.write_text(self.pub+' example\n')
        pub.with_suffix('').touch()
        args = ['onboard','--agent',self.agent,'--via','work-os1','--queue-user','queuebot','--pubkey',str(pub)]
        receipt, connected = self.cli(*args)
        self.assertEqual(receipt['role'], self.agent)
        self.assertEqual(connected['allowed_tasks'], list(TASKS))
        self.assertEqual(self.cli(*args), [connected])
        self.assertEqual(self.calls, ['enroll','status','status'])

    def test_agent_and_task_validation_before_transport(self):
        self.assertEqual(lease.agent_name('a'*32), 'a'*32)
        for name in ('../x','Alice','-bad','agent.7','1','a'*33, 'name with spaces', *lease.RESERVED):
            with self.subTest(name=name), self.assertRaises(SystemExit):
                self.cli('configure','--agent',name,'--alias','demo')
        self.assertFalse(self.calls)
        self.connect()
        for args in [('plan',), ('run','job','--','demo'), ('plan','--task','train-32p','--os','os2'),
                     ('plan','--task','train-16p','--half','low')]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.cli(*args)
        self.assertEqual(self.calls, ['status'])
        self.launch.assert_not_called()

    def test_different_agents_use_independent_profiles(self):
        first, original = self.agent, self.path
        self.connect()
        self.agent = 'another-lab'
        with self.assertRaises(ValueError):
            self.connect()
        self.assertEqual(self.calls, ['status'])
        self.path = original.with_name('lab.json')
        lease.save_config(lease.site_path(self.path), SITE)
        self.connect()
        self.assertEqual(self.cli('status')['role'], self.agent)
        self.agent, self.path = first, original
        self.assertEqual(self.cli('status')['role'], first)
        self.launch.assert_not_called()

    def test_bad_status_grants_fail_before_saving(self):
        for grants in (None, [], ['infer-8p', 'infer-8p'], ['other-task']):
            with self.subTest(grants=grants), self.assertRaises(ValueError):
                self.tamper = lambda op, reply: reply.update(allowed_tasks=grants)
                self.connect()
            self.assertFalse(self.path.exists())

    def test_same_identity_runs_all_shapes_and_renews(self):
        self.connect()
        for task in TASKS:
            self.task = task
            with self.subTest(task=task):
                self.assertEqual(self.cli('plan','--task',task)['task'], task)
                self.launch.return_value.wait.side_effect = [subprocess.TimeoutExpired('demo',1), 0]
                self.cli('run','job-'+task,'--task',task,'--','demo')
                self.assertEqual(self.calls[-4:], ['poll','begin','renew','finish'])
                env = self.launch.call_args.kwargs['env']
                self.assertEqual(env['LEASE_AGENT'], self.agent)
                self.assertEqual(env['LEASE_ROLE'], self.agent)
                self.assertEqual(env['LEASE_TASK'], task)
                args = argparse.Namespace(program='/bin/demo', args=[], os1='first', os2='second')
                wire = shlex.split(launch_ssh.build(env, args)[-1].split('; exec ', 1)[1])
                self.assertIn('LEASE_AGENT='+self.agent, wire)
                self.assertIn('LEASE_TASK='+task, wire)
                with self.assertRaises(ValueError):
                    launch_ssh.build(dict(env, LEASE_AGENT='someone'), args)
        self.assertEqual(self.cli('get','same-id')['ticket']['state'], 'queued')
        self.assertEqual(self.cli('cancel','same-id')['ticket']['state'], 'cancelled')

    def test_legacy_identity_explicit_task_requires_v2(self):
        self.agent = 'agent3'
        self.task = 'train-16p'
        self.connect()
        self.cli('run','train','--task',self.task,'--','demo')
        self.assertEqual(self.calls, ['status','poll','begin','finish'])
        self.assertEqual(self.launch.call_args.kwargs['env']['LEASE_OS1_DEVICES'], launch_ssh.ALL)

    def test_unauthorized_or_changed_plan_is_rejected(self):
        self.connect()
        for override in (dict(allowed_tasks=[]), dict(allowed_tasks=['train-16p']),
                         dict(task='infer-16p'), dict(role='another'), dict(v=1)):
            self.tamper = lambda op, reply: reply.update(override)
            with self.subTest(override=override), self.assertRaises(ValueError):
                self.cli('plan','--task',self.task)
        self.assertEqual(self.calls.count('plan'), 5)
        self.launch.assert_not_called()

    def test_changed_task_cannot_launch(self):
        self.connect()
        for phase in ('poll','begin'):
            self.tamper = lambda op, reply: reply['ticket'].update(task='train-16p') if op==phase else None
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                self.cli('run','job-'+phase,'--task',self.task,'--','demo')
            self.assertEqual(self.calls[-1], 'poll' if phase=='poll' else 'uncertain')
        self.launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
