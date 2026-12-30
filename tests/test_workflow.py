"""Offline CLI integration tests with a local replacement for the ssh executable."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

CLIENT = Path(__file__).resolve().parents[1] / 'scripts' / 'lease.py'
CLUSTER = str(uuid.UUID(int=1, version=4))
OS1, OS2 = '192.0.2.11', '192.0.2.12'
ROLE = 'agent3'
ENROLL = '/opt/queue/enroll.py'
# Synthetic public-key wire data. No system keys or SSH configuration are needed.
BLOB = b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20' + bytes(range(32))
PUBLIC = 'ssh-ed25519 ' + base64.b64encode(BLOB).decode()
FINGERPRINT = 'SHA256:' + base64.b64encode(hashlib.sha256(BLOB).digest()).decode().rstrip('=')


def ssh_reply(args):
    """Answer only the specific client messages used by the tests."""
    req = json.load(sys.stdin)
    op = req.get('op', 'enroll')
    with Path('calls').open('a', encoding='ascii') as log:
        print(op, file=log)
    mode = os.environ['REPLY_MODE']
    reply = dict(v=1, cluster=CLUSTER, role=ROLE)
    if '-oStrictHostKeyChecking=yes' not in args or '-oHostName=' + OS1 not in args:
        raise ValueError('Expected a verified connection to OS1')
    if op == 'enroll':
        if args[-2] != 'work-os1' or ENROLL not in args[-1].split():
            raise ValueError('Unexpected enrollment endpoint')
        if req != dict(v=1, cluster=CLUSTER, role=ROLE, key=PUBLIC):
            raise ValueError('Expected a public key without a comment')
        fp = FINGERPRINT if mode != 'bad-receipt' else 'SHA256:invalid'
        return dict(reply, id='aabbccddeeff1234', fingerprint=fp,
                    state='approved' if mode == 'approved' else 'pending')

    if args[-2] == 'work-os1':
        if (args[args.index('-l') + 1] != 'queuebot' or '-oIdentitiesOnly=yes' not in args
                or args[args.index('-i') + 1] != str(Path.cwd() / 'test')):
            raise ValueError('Onboarding should select the dedicated queue identity')
    elif args[-2] != 'queue-a3':
        raise ValueError('Unknown queue alias')
    if args[-1] != 'npu-lease-v1' or mode == 'pending':
        raise ValueError('Unexpected queue access')
    if req['cluster'] != CLUSTER or req['expect_role'] != ROLE or req['v'] != 1:
        raise ValueError('Unexpected queue identity')
    high = {OS2: list(range(8, 16))}
    if op == 'status':
        return dict(reply, active=[], recent=[])
    if op == 'plan':
        return dict(reply, active=[], candidates=[high], exclusive=False)

    state = {'poll': 'reserved', 'begin': 'running', 'finish': 'done',
             'uncertain': 'quarantine'}[op]
    wrong = (mode == 'bad-reservation' and op == 'poll') or (mode == 'bad-start' and op == 'begin')
    cards = {OS2: list(range(8))} if wrong else high
    return dict(reply, ticket=dict(seq=7, role=ROLE, job=req['job'], host='os2', half='high',
                                   exclusive=False, detail='', state=state, allocation=cards,
                                   held={} if op == 'finish' else cards))


@unittest.skipUnless(os.name == 'posix', 'The temporary SSH shim needs a POSIX shell')
class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.config = self.home / 'user' / 'config.json'
        self.output = self.home / 'launched.json'
        self.mode = 'pending'
        ssh = self.home / 'ssh'
        ssh.write_text('#!/bin/sh\nexec "$TEST_PYTHON" -I -B "$TEST_FILE" --fake-ssh "$@"\n')
        ssh.chmod(0o700)
        (self.home / 'test.pub').write_text(PUBLIC + ' omit-this-comment\n')
        self.cli('setup', '--os1', OS1, '--os2', OS2, '--cluster', CLUSTER,
                 '--enroll-path', ENROLL)

    def cli(self, *args, success=True):
        # Only our fake executable is on PATH. All interpreters use absolute paths.
        env = dict(HOME=str(self.home), PATH=str(self.home), REPLY_MODE=self.mode,
                   TEST_PYTHON=sys.executable, TEST_FILE=str(Path(__file__).resolve()))
        p = subprocess.run([sys.executable, '-B', str(CLIENT), '--config', str(self.config), *args],
                           capture_output=True, text=True, cwd=self.home, env=env, timeout=10)
        self.assertNotIn(PUBLIC, p.stdout + p.stderr)
        self.assertEqual(p.returncode == 0, success, p.stdout + p.stderr)
        return p.stdout

    def register(self, success=True):
        return self.cli('enroll', '--role', ROLE, '--via', 'work-os1', '--pubkey', 'test.pub',
                        success=success)

    def connect(self):
        self.mode = 'approved'
        self.assertEqual(json.loads(self.register())['state'], 'approved')
        self.cli('configure', '--alias', 'queue-a3', '--role', ROLE, '--cluster', CLUSTER)

    def calls(self):
        return (self.home / 'calls').read_text().splitlines()

    def launch(self, success):
        program = ("import os,json,pathlib; pathlib.Path('launched.json').write_text("
                   "json.dumps([os.environ['LEASE_MASTER_HOST'],os.environ['LEASE_OS1_DEVICES'],"
                   "os.environ['LEASE_OS2_DEVICES']]))")
        self.cli('run', 'example-001', '--os', 'os2', '--half', 'high',
                 '--', sys.executable, '-c', program, success=success)

    def test_first_enrollment_and_receipt_validation(self):
        self.assertEqual(json.loads(self.register())['state'], 'pending')
        self.mode = 'bad-receipt'
        self.assertFalse(self.register(success=False))
        self.assertEqual(self.calls(), ['enroll', 'enroll'])

    def test_onboard_waits_for_approval_then_reuses_settings(self):
        # The fake transport checks only the path of this empty identity file.
        (self.home / 'test').touch()
        args = ('onboard', '--role', ROLE, '--via', 'work-os1', '--queue-user', 'queuebot',
                '--pubkey', 'test.pub', '--wait-min', '0')
        self.assertEqual(json.loads(self.cli(*args))['state'], 'pending')
        self.assertFalse(self.config.exists())
        self.mode = 'approved'
        states = [json.loads(row)['state'] for row in self.cli(*args).splitlines()]
        self.assertEqual(states, ['approved', 'connected'])
        self.assertEqual(json.loads(self.cli(*args))['state'], 'connected')
        self.assertEqual(self.calls(), ['enroll', 'enroll', 'status', 'status'])

    def test_approved_job_runs_and_releases(self):
        self.connect()
        self.assertEqual(json.loads(self.cli('status'))['active'], [])
        plan = json.loads(self.cli('plan', '--os', 'os2', '--half', 'high'))
        self.assertEqual(plan['candidates'], [{OS2: list(range(8, 16))}])
        self.launch(success=True)
        self.assertEqual(json.loads(self.output.read_text()), [OS2, '', '8,9,10,11,12,13,14,15'])
        self.assertEqual(self.calls()[-3:], ['poll', 'begin', 'finish'])

    def test_wrong_reservation_cannot_start(self):
        self.connect()
        self.mode = 'bad-reservation'
        self.launch(success=False)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.calls()[-1], 'poll')

    def test_changed_grant_cannot_start(self):
        self.connect()
        self.mode = 'bad-start'
        self.launch(success=False)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.calls()[-3:], ['poll', 'begin', 'uncertain'])


if __name__ == '__main__':
    if sys.argv[1:2] == ['--fake-ssh']:
        print(json.dumps(ssh_reply(sys.argv[2:])))
    else:
        unittest.main()
