"""Check SSH argument construction and the remote guard without opening a network connection."""
import argparse
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import launch_ssh as launcher


def devices(first, count):
    return ','.join(str(i) for i in range(first, first + count))


LOW, HIGH, FULL = devices(0, 8), devices(8, 8), devices(0, 16)
IP1, IP2 = '192.0.2.11', '192.0.2.12'


def grant(role, one, two):
    return dict(LEASE_JOB='sample-job', LEASE_ROLE=role, LEASE_TICKET='1',
                LEASE_MASTER_HOST=IP1 if one else IP2, LEASE_MASTER_PORT='29601',
                LEASE_OS1_HOST=IP1, LEASE_OS1_DEVICES=one,
                LEASE_OS2_HOST=IP2, LEASE_OS2_DEVICES=two)


def args():
    return argparse.Namespace(os1='work-one', os2='work-two', program='/opt/demo/launch',
                              args=['two words', "x'; exit 42; #", '$(exit 42)', '--mode', ''])


class TestLaunchSSH(unittest.TestCase):
    def test_all_assignments(self):
        for role, one, two in [('agent1', FULL, FULL), ('agent2', FULL, ''), ('agent2', '', FULL),
                               ('agent3', HIGH, ''), ('agent3', '', LOW), ('agent4', LOW, HIGH),
                               ('agent4', HIGH, LOW)]:
            with self.subTest(role=role, one=one, two=two):
                e, a = grant(role, one, two), args()
                e['UNRELATED'] = 'ignored'
                argv = launcher.build(e, a)
                self.assertEqual(argv[0], 'ssh')
                self.assertEqual(argv[-2], 'work-one' if one else 'work-two')
                for opt in ('ControlMaster=no', 'ControlPath=none', 'ForwardAgent=no',
                            'StrictHostKeyChecking=yes', 'ClearAllForwardings=yes'):
                    self.assertIn('-o' + opt, argv)
                payload = shlex.split(argv[-1].split('; exec ', 1)[1])
                self.assertEqual(payload[0], 'env')
                self.assertNotIn('UNRELATED=ignored', payload)
                self.assertIn('LEASE_DEVICES=' + (one or two), payload)
                self.assertIn('ASCEND_RT_VISIBLE_DEVICES=' + (one or two), payload)
                for name in launcher.FIELDS:
                    self.assertIn(name + '=' + e[name], payload)
                self.assertEqual(payload[payload.index(a.program):], [a.program] + a.args)

    def test_invalid_assignment(self):
        for env in [grant('agent4', LOW, ''), grant('agent3', '', ''), grant('agent3', HIGH, LOW),
                    grant('agent2', LOW, ''), grant('agent1', FULL, LOW), grant('other', LOW, ''),
                    grant('agent4', LOW, '0,1,2,3,4,5,6,6'), grant('agent3', '1,2,3,4,5,6,7,8', '')]:
            with self.subTest(env=env), self.assertRaises(ValueError):
                launcher.build(env, args())

    def test_bad_hosts_or_target(self):
        for changes in [dict(LEASE_OS2_HOST=IP1), dict(LEASE_OS2_HOST='invalid'),
                        dict(LEASE_MASTER_HOST=IP2), dict(LEASE_OS1_HOST=IP1+'; exit 42'),
                        dict(LEASE_MASTER_PORT='99999'), dict(LEASE_TICKET='')]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                launcher.build(dict(grant('agent4', HIGH, LOW), **changes), args())

    def test_bad_alias_or_program(self):
        for changes in [dict(os1='-V'), dict(os1='work one'), dict(os1=None),
                        dict(program='relative'), dict(program='/opt/demo=x')]:
            a = args()
            vars(a).update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                launcher.build(grant('agent2', FULL, ''), a)

    @unittest.skipUnless(shutil.which('sh'), 'Shell guard requires POSIX sh')
    def test_remote_host_guard(self):
        a = args()
        a.program = '/bin/echo'
        command = launcher.build(grant('agent3', '', LOW), a)[-1]
        for addr, status, rc in [('192.0.2.120', 0, 125), (IP2, 1, 125), (IP1+' '+IP2, 0, 0)]:
            with self.subTest(addr=addr, status=status):
                # The remote command uses this shell function in place of hostname.
                sh = 'hostname() { echo "%s"; return %d; }; ' % (addr, status) + command
                result = subprocess.run(['sh', '-c', sh], capture_output=True, text=True)
                self.assertEqual(result.returncode, rc, result.stderr)
                self.assertEqual(result.stdout, '' if rc else ' '.join(a.args)+'\n')


if __name__ == '__main__':
    unittest.main()
