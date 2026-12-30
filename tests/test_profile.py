"""Local checks for profile creation and safe public-key handling."""
import argparse
import base64
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import lease


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.pub = self.home / 'test.pub'
        self.site = dict(cluster='00000000-0000-4000-8000-000000000001',
                         hosts=['192.0.2.11', '192.0.2.12'], enroll_path='/opt/example/enroll.py')

    def test_refuse_ambiguous_site(self):
        for changes in (dict(hosts=['192.0.2.11']*2), dict(cluster='bad'),
                        dict(enroll_path='/opt/../enroll.py'), dict(enroll_path='/opt/wrong;env/enroll.py')):
            with self.assertRaises(ValueError):
                lease.validate_site(dict(self.site, **changes))

    def test_repeat_setup_cannot_change_target(self):
        site = lease.site_path(self.home / 'queue.json')
        lease.save_config(site, self.site)
        lease.save_config(site, self.site)
        with self.assertRaises(ValueError):
            lease.save_config(site, dict(self.site, hosts=list(reversed(self.site['hosts']))))
        self.assertEqual(lease.read_json(site), self.site)

    def test_no_upload_for_malformed_key(self):
        a = argparse.Namespace(via='work-one', role='agent1', pubkey=self.pub)
        encoded = base64.b64encode(b'x'*51)
        with patch.object(lease.subprocess, 'run') as run:
            for data in [b'not a key', b'ssh-ed25519 '+encoded, b'a\nb', b' '*8193]:
                self.pub.write_bytes(data)
                with self.assertRaises(ValueError):
                    lease.enroll(a, self.site)
            a.pubkey = self.pub.with_suffix('')
            a.pubkey.write_bytes(b'private file placeholder')
            with self.assertRaises(ValueError):
                lease.enroll(a, self.site)
            run.assert_not_called()

    @unittest.skipUnless(shutil.which('ssh-keygen'), 'OpenSSH needed for temporary test key')
    def test_create_and_reuse_without_overwriting(self):
        lease.create_pair(self.pub)
        fp = lease.read_public_key(self.pub)[1]
        lease.create_pair(self.pub)
        self.assertEqual(lease.read_public_key(self.pub)[1], fp)
        self.pub.unlink()
        with self.assertRaises(ValueError):
            lease.create_pair(self.pub)
        self.assertFalse(self.pub.exists())


if __name__ == '__main__':
    unittest.main()
