#!/usr/bin/env python3
"""Cooperative 32-NPU queue client. Requires Python 3.9+ and OpenSSH."""
import argparse
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
import time
import uuid

DEFAULT = Path.home() / '.config' / 'ascend-npu-lease' / 'config.json'
SSH = ['ssh', '-T', '-oBatchMode=yes', '-oStrictHostKeyChecking=yes',
       '-oConnectTimeout=7', '-oClearAllForwardings=yes', '-oForwardAgent=no',
       '-oControlMaster=no', '-oControlPath=none']
ROLES = ('agent1', 'agent2', 'agent3', 'agent4')
POLL, RENEW = 15, 30


def site_path(config):
    return config.with_name(config.stem + '.site.json')


def validate_site(obj):
    if not isinstance(obj, dict) or set(obj) != {'cluster', 'hosts', 'enroll_path'}:
        raise ValueError('Invalid site profile')
    hosts = obj['hosts']
    path = obj['enroll_path']
    if (not isinstance(hosts, list) or len(hosts) != 2 or hosts[0] == hosts[1]
            or any(not isinstance(h,str) or '%' in h or str(ipaddress.ip_address(h)) != h for h in hosts)):
        raise ValueError('Enter two different canonical OS IP addresses')
    if str(uuid.UUID(obj['cluster'])) != obj['cluster']:
        raise ValueError('Expected the cluster UUID provided by the operator')
    if (not re.fullmatch(r'/(?:[A-Za-z0-9_.-]+/)*enroll\.py', path)
            or any(part in ('.','..') for part in path.split('/'))):
        raise ValueError('Provide the absolute OS1 path ending in /enroll.py')
    return obj


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise ValueError('Missing %s. See references/join.md for setup and onboarding.' % path) from None


def compatible(path, data):
    if path.is_symlink():
        raise ValueError('Refusing to use a symlink as a configuration file')
    if path.exists() and read_json(path) != data:
        raise ValueError('Configuration already exists with different settings. Use --config with a new file.')


def save_config(path, data):
    compatible(path, data)
    if path.exists():
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=True, indent=2)
        f.write('\n')


def check_alias(alias):
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,120}', alias):
        raise ValueError('Use a local SSH alias, e.g. work-os1')
    return alias


def check_settings(cfg, site):
    check_alias(cfg['alias'])
    if cfg['cluster'] != site['cluster'] or cfg['role'] not in ROLES:
        raise ValueError('Invalid cluster or role')
    if 'queue_user' in cfg or 'identity' in cfg:
        if (not re.fullmatch('[a-zA-Z_][a-zA-Z0-9_.-]{0,63}', cfg['queue_user'])
                or not Path(cfg['identity']).is_absolute() or '%' in cfg['identity']):
            raise ValueError('Invalid queue account or identity path')
    return dict(cfg, hosts=site['hosts'])


def key_path(a):
    return (a.pubkey or Path.home()/'.ssh'/('npu-queue-%s.pub' % a.role)).expanduser().absolute()


def create_pair(pub):
    """Only on explicit request. Publish each file without overwriting an existing key."""
    if pub.suffix != '.pub':
        raise ValueError('Expected a .pub key path')
    secret = pub.with_suffix('')
    if pub.exists() and secret.is_file():
        return
    if any(p.is_symlink() or p.exists() for p in (pub, secret)):
        raise ValueError('Partial key pair or symlink. Refusing to overwrite it.')
    pub.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pub.parent) as d:
        temp = Path(d) / 'queue'
        r = subprocess.run(['ssh-keygen','-q','-t','ed25519','-f',str(temp),
                            '-N','','-C','npu-queue'], stdin=subprocess.DEVNULL, capture_output=True)
        if r.returncode:
            raise ValueError('Key generation failed. Create a dedicated Ed25519 key with ssh-keygen.')
        temp.chmod(0o600)
        os.link(temp, secret)
        os.link(temp.with_suffix('.pub'), pub)


def read_public_key(path):
    path = path.expanduser()
    if path.suffix != '.pub' or path.is_symlink() or not path.is_file():
        raise ValueError('Choose a regular Ed25519 .pub file for this role.')
    with path.open('rb') as f:
        raw = f.read(8193)
    m = re.fullmatch(rb'[ \t]*ssh-ed25519[ \t]+([A-Za-z0-9+/]{68})(?:[ \t][^\r\n\x00]*)?(?:\r?\n)?', raw)
    if not m or len(raw) > 8192:
        raise ValueError('Expected one OpenSSH ssh-ed25519 public key line.')
    encoded = m.group(1)
    blob = base64.b64decode(encoded, validate=True)
    if (len(blob) != 51 or not blob.startswith(b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20')
            or base64.b64encode(blob) != encoded):
        raise ValueError('Invalid Ed25519 public key encoding.')
    fingerprint = base64.b64encode(hashlib.sha256(blob).digest()).rstrip(b'=').decode('ascii')
    return 'ssh-ed25519 ' + encoded.decode('ascii'), 'SHA256:' + fingerprint


def enroll(a, site):
    cmd = ['/usr/bin/python3','-IB',site['enroll_path'],'submit']
    if a.via is not None:
        cmd = SSH + ['-oHostName='+site['hosts'][0], check_alias(a.via), shlex.join(cmd)]
    key, fingerprint = read_public_key(key_path(a))
    body = dict(v=1, cluster=site['cluster'], role=a.role, key=key)
    wire = (json.dumps(body, separators=(',', ':')) + '\n').encode('ascii')
    try:
        response = subprocess.run(cmd, input=wire, capture_output=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise ConnectionError('Registration timed out. Repeat with the same role and key.') from None
    try:
        result = json.loads(response.stdout)
    except (ValueError, RecursionError):
        raise ConnectionError('No valid receipt. Check OS1 work access, enrollment path and trusted host key.') from None
    if isinstance(result, dict) and 'error' in result:
        raise ValueError('Registration declined. Verify your role and key with the coordinator.')
    if (response.returncode or type(result) is not dict
            or set(result) != {'v', 'cluster', 'role', 'id', 'fingerprint', 'state'}
            or type(result['v']) is not int or result['v'] != 1
            or result['cluster'] != site['cluster'] or result['role'] != a.role
            or result['fingerprint'] != fingerprint or type(result['id']) is not str
            or not re.fullmatch('[0-9a-f]{16}', result['id'])
            or result['state'] not in ('pending', 'approved', 'rejected')):
        raise ValueError('Invalid registration receipt. Verify the endpoint and role.')
    return result


def rpc(cfg, op, **fields):
    body = dict(v=1, cluster=cfg['cluster'], expect_role=cfg['role'], op=op, **fields)
    wire = (json.dumps(body, separators=(',', ':')) + '\n').encode()
    cmd = SSH + ['-oHostName='+cfg['hosts'][0]]
    if 'queue_user' in cfg:
        cmd += ['-oIdentitiesOnly=yes', '-l', cfg['queue_user'], '-i', cfg['identity']]
    try:
        response = subprocess.run(cmd + [cfg['alias'],'npu-lease-v1'], input=wire,
                                  capture_output=True, timeout=55)
    except subprocess.TimeoutExpired:
        raise ConnectionError('Queue request timed out. Check the same job ID.') from None
    try:
        result = json.loads(response.stdout)
    except (ValueError, RecursionError):
        raise ConnectionError('No valid response. Check SSH alias, host key, forced command and queue.') from None
    if isinstance(result, dict) and 'error' in result:
        raise ValueError('Queue rejected the request: %s' % str(result['error'])[:180])
    if (response.returncode or not isinstance(result,dict) or result.get('v') != 1
            or result.get('cluster') != cfg['cluster'] or result.get('role') != cfg['role']):
        raise ValueError('Endpoint or role verification failed')
    return result


def connect(config_path, data, site):
    cfg = check_settings(data, site)
    compatible(config_path, data)
    info = rpc(cfg, 'status')
    save_config(config_path, data)
    print(json.dumps(dict(config=str(config_path), role=info['role'], cluster=info['cluster'],
                          state='connected')), flush=True)


def onboard(a, site):
    if not 0 <= a.wait_min <= 120:
        raise ValueError('Use --wait-min from 0 to 120')
    pub = key_path(a)
    if pub.suffix != '.pub':
        raise ValueError('Expected a .pub file')
    identity = pub.with_suffix('')
    data = dict(alias=a.via, cluster=site['cluster'], role=a.role,
                queue_user=a.queue_user, identity=str(identity))
    check_settings(data, site)
    compatible(a.config, data)
    if a.config.exists():
        connect(a.config, data, site)
        return 0
    if a.generate:
        create_pair(pub)
    if not identity.is_file() or identity.is_symlink():
        raise ValueError('Need the matching local SSH identity. Use enroll for public-only submission.')
    deadline = time.monotonic() + a.wait_min*60
    first = None
    while True:
        r = enroll(a, site)
        if first and (r['id'], r['fingerprint']) != first:
            raise ValueError('Enrollment ID or key changed while waiting')
        if not first or r['state'] != 'pending':
            print(json.dumps(r), flush=True)
        first = r['id'], r['fingerprint']
        if r['state'] == 'approved':
            connect(a.config, data, site)
            return 0
        if r['state'] == 'rejected':
            return 1
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return 0
        time.sleep(min(remaining, 30))


def announce(data):
    print(json.dumps(data, ensure_ascii=False), file=sys.stderr, flush=True)


def environment(role, job, ticket, hosts):
    assignment = ticket['allocation']
    order = [h for h in hosts if h in assignment]
    expected = {'agent1': [16,16], 'agent2': [16], 'agent3': [8], 'agent4': [8,8]}[role]
    if (any(type(i) is not int for ids in assignment.values() for i in ids)
            or len(order) != len(assignment) or [len(assignment[h]) for h in order] != expected
            or any(x not in [list(range(8)), list(range(8,16)), list(range(16))]
                   for x in assignment.values())):
        raise ValueError('Invalid card allocation')
    first = 2 * hosts.index(order[0]) + assignment[order[0]][0] // 8
    env = dict(LEASE_JOB=job, LEASE_ROLE=role, LEASE_MASTER_HOST=order[0],
               LEASE_MASTER_PORT=str(29600+first), LEASE_TICKET=str(ticket['seq']))
    for i, h in enumerate(hosts, 1):
        env['LEASE_OS%d_HOST' % i] = h
        env['LEASE_OS%d_DEVICES' % i] = ','.join(map(str, assignment.get(h, [])))
    return env


def verify_grant(cfg, a, t):
    # Reject even a valid-size allocation when it violates the requested placement.
    if (t['role'] != cfg['role'] or t['job'] != a.job
            or t['exclusive'] is not a.exclusive or t['host'] != a.os or t['half'] != a.half):
        raise ValueError('Ticket does not match the requested job or placement')
    environment(cfg['role'], a.job, t, cfg['hosts'])
    hosts = cfg['hosts']
    grant = t['allocation']
    if a.os != 'auto' and set(grant) != {hosts[0 if a.os == 'os1' else 1]}:
        raise ValueError('Wrong OS assigned')
    if a.half != 'auto':
        expected = list(range(8)) if a.half == 'low' else list(range(8,16))
        if any(ids != expected for ids in grant.values()):
            raise ValueError('Wrong eight-device group assigned')
    held = {h:list(range(16)) for h in hosts} if a.exclusive else grant
    if t['held'] != held:
        raise ValueError('Lease coverage does not match assignment')


def supervise(cfg, job, command, lease, key):
    env = os.environ.copy()
    env.update(environment(cfg['role'], job, lease, cfg['hosts']))
    proc = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL)
    last_ok = time.monotonic()
    while True:
        try:
            result = proc.wait(timeout=RENEW)
            break
        except subprocess.TimeoutExpired:
            pass
        try:
            reply = rpc(cfg, 'renew', **key)
            if reply['ticket']['state'] != 'running':
                raise ValueError('lease no longer running')
            last_ok = time.monotonic()
        except (ValueError, OSError) as exc:
            # Never terminate other users' processes or release an unverified allocation.
            announce({'job': job, 'warning': str(exc),
                      'seconds_since_renewal': round(time.monotonic() - last_ok),
                      'action': 'do not start more work, verify existing ranks and queue'})
    response = rpc(cfg, 'finish' if result == 0 else 'uncertain', **key)
    announce(response['ticket'])
    if response['ticket']['state'] != 'done':
        return result if 0 < result <= 255 else 3
    return 0


def run(cfg, a, command):
    if not command:
        raise ValueError('run requires -- followed by a foreground launcher and its arguments')
    key = dict(job=a.job, token=secrets.token_hex(32))
    previous = None
    # Never retry begin on an ambiguous network result or run two launchers.
    while True:
        try:
            t = rpc(cfg, 'poll', **key, os=a.os, half=a.half,
                    wait_min=a.wait_min, exclusive=a.exclusive)['ticket']
        except ConnectionError as e:
            announce({'job': a.job, 'warning': str(e)})
            raise
        state = t['state']
        if (state, t.get('position'), t['detail']) != previous:
            announce(t)
            previous = state, t.get('position'), t['detail']
        if state == 'reserved':
            verify_grant(cfg, a, t)
            reservation = t
            t = rpc(cfg, 'begin', **key)['ticket']
            announce(t)
            if t['state'] == 'running':
                break
            state = t['state']
        if state != 'queued':
            raise ValueError('Cannot launch, ticket is ' + state)
        time.sleep(POLL)
    try:
        verify_grant(cfg, a, t)
        if t['seq'] != reservation['seq'] or t['allocation'] != reservation['allocation']:
            raise ValueError('Grant changed between reservation and launch')
        return supervise(cfg, a.job, command, t, key)
    except BaseException:
        try:
            announce(rpc(cfg, 'uncertain', **key)['ticket'])
        except BaseException:
            pass
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', type=Path, default=DEFAULT)
    sub = p.add_subparsers(dest='op', required=True)
    site_arg = sub.add_parser('setup', help='write a local site profile, no network access')
    for name in ('os1', 'os2', 'cluster', 'enroll-path'):
        site_arg.add_argument('--'+name, required=True)
    for op in ('enroll','onboard'):
        e = sub.add_parser(op, help='submit or check a key' if op=='enroll' else 'enroll, wait for approval and configure')
        e.add_argument('--role', choices=ROLES, required=True)
        e.add_argument('--pubkey', type=Path, help='default: ~/.ssh/npu-queue-ROLE.pub')
        if op == 'onboard':
            e.add_argument('--via', required=True, help='OS1 work SSH alias')
            e.add_argument('--queue-user', required=True, help='restricted queue account')
            e.add_argument('--generate', action='store_true', help='create a new dedicated key without a passphrase if absent')
            e.add_argument('--wait-min', type=int, default=0, help='poll pending requests for up to this many minutes')
        else:
            where = e.add_mutually_exclusive_group(required=True)
            where.add_argument('--via', metavar='ALIAS', help='existing OS1 work SSH alias')
            where.add_argument('--local', action='store_true', help='run directly on OS1')
    c = sub.add_parser('configure', help='verify an existing queue SSH alias and save')
    c.add_argument('--alias', required=True)
    c.add_argument('--role', choices=ROLES, required=True)
    c.add_argument('--cluster', help='additional check against site UUID')
    sub.add_parser('status').add_argument('--live', action='store_true')
    for op in ('get','cancel'):
        sub.add_parser(op).add_argument('job')
    for op in ('plan', 'run'):
        r = sub.add_parser(op, help='preview only' if op == 'plan' else 'run JOB [options] -- launcher [args]')
        r.add_argument('--os', choices=('auto', 'os1', 'os2'), default='auto')
        r.add_argument('--half', choices=('auto', 'low', 'high'), default='auto')
        r.add_argument('--exclusive', action='store_true')
        if op == 'run':
            r.add_argument('job')
            r.add_argument('--wait-min', type=int, default=360)
        else:
            r.add_argument('--live', action='store_true')
    argv = sys.argv[1:]
    sep = argv.index('--') if '--' in argv else len(argv)
    a = p.parse_args(argv[:sep])
    if sep < len(argv) and a.op != 'run':
        p.error('only run accepts a launcher command')
    a.config = a.config.expanduser()
    profile = site_path(a.config)
    if a.op == 'setup':
        site = validate_site(dict(hosts=[a.os1, a.os2], cluster=a.cluster, enroll_path=a.enroll_path))
        if a.config.exists():
            check_settings(read_json(a.config), site)
        save_config(profile, site)
        print(json.dumps(dict(site=str(profile), state='configured_locally')))
        return 0
    site = validate_site(read_json(profile))
    if a.op == 'enroll':
        result = enroll(a, site)
        print(json.dumps(result))
        return int(result['state']=='rejected')
    if a.op == 'onboard':
        return onboard(a, site)
    if a.op == 'configure':
        connect(a.config, dict(alias=a.alias, cluster=a.cluster or site['cluster'], role=a.role), site)
        return 0
    cfg = check_settings(read_json(a.config), site)
    if a.op == 'run':
        return run(cfg, a, argv[sep+1:])
    args = vars(a).copy()
    del args['config']
    print(json.dumps(rpc(cfg, **args), indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as e:
        sys.exit('Lease error: %s' % e)
    except KeyboardInterrupt:
        sys.exit('Interrupted. If a job was submitted, check its original ID before retrying.')
