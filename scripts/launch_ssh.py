#!/usr/bin/env python3
"""Start a foreground workload on its assigned OS, or a dual-OS controller on OS1."""
import argparse
import ipaddress
import os
import re
import shlex
import subprocess
import sys

FIELDS = ('LEASE_JOB', 'LEASE_ROLE', 'LEASE_TICKET', 'LEASE_MASTER_HOST', 'LEASE_MASTER_PORT',
          'LEASE_OS1_HOST', 'LEASE_OS1_DEVICES', 'LEASE_OS2_HOST', 'LEASE_OS2_DEVICES')
LOW = ','.join(map(str, range(8)))
HIGH = ','.join(map(str, range(8, 16)))
ALL = LOW + ',' + HIGH
SIZES = {LOW: 8, HIGH: 8, ALL: 16, '': 0}
LEGACY = {'agent1': 'train-32p', 'agent2': 'train-16p',
          'agent3': 'infer-8p', 'agent4': 'infer-16p'}
SHAPES = {'train-32p': ((16, 16),), 'train-16p': ((16, 0), (0, 16)),
          'infer-8p': ((8, 0), (0, 8)), 'infer-16p': ((8, 8),)}


def validate(env):
    hosts = (env['LEASE_OS1_HOST'], env['LEASE_OS2_HOST'])
    for host in hosts:
        if '%' in host or str(ipaddress.ip_address(host)) != host:
            raise ValueError('Expected a canonical IP address for each OS')
    if hosts[0] == hosts[1]:
        raise ValueError('The two OS addresses must be different')

    devices = (env['LEASE_OS1_DEVICES'], env['LEASE_OS2_DEVICES'])
    shape = tuple(SIZES.get(ids, -1) for ids in devices)
    agent = env['LEASE_ROLE']
    if (not re.fullmatch('[a-z][a-z0-9_-]{0,31}', agent)
            or agent in {'admin', 'root', 'npulease', 'system', 'anonymous'}
            or env.get('LEASE_AGENT', agent) != agent
            or ('LEASE_AGENT' in env) != ('LEASE_TASK' in env)):
        raise ValueError('Invalid or inconsistent lease identity')
    task = env.get('LEASE_TASK', LEGACY.get(agent))
    if shape not in SHAPES.get(task, ()):
        raise ValueError('Device assignment does not match the task')
    # A cross-OS controller starts exactly once on OS1 and manages both ranks.
    index = 0 if devices[0] else 1
    if env['LEASE_MASTER_HOST'] != hosts[index]:
        raise ValueError('The controller host does not match the assignment')
    port = env['LEASE_MASTER_PORT']
    if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
        raise ValueError('Invalid master port')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', env['LEASE_JOB']):
        raise ValueError('Invalid job ID')
    if not re.fullmatch(r'[1-9][0-9]*', env['LEASE_TICKET']):
        raise ValueError('Invalid ticket number')
    return index, devices[index]


def build(e, a):
    env = {key: e[key] for key in FIELDS}
    for key in ('LEASE_AGENT', 'LEASE_TASK'):
        if key in e:
            env[key] = e[key]
    index, local = validate(env)
    env.setdefault('LEASE_AGENT', env['LEASE_ROLE'])
    if 'LEASE_TASK' not in env:
        env['LEASE_TASK'] = LEGACY[env['LEASE_ROLE']]
    alias = (a.os1, a.os2)[index]
    if not alias or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,120}', alias):
        raise ValueError('Set a workload SSH alias for the assigned OS')
    # env treats any word containing "=" before the program as another assignment.
    if not a.program.startswith('/') or '=' in a.program:
        raise ValueError('Use an absolute executable path without "="')
    env.update(LEASE_DEVICES=local, ASCEND_RT_VISIBLE_DEVICES=local)
    args = ['env'] + ['%s=%s' % kv for kv in env.items()] + [a.program] + a.args
    # Require a complete IP token even if the alias points at a different machine.
    cmd = ('ips=$(hostname -I) || exit 125; '
           'printf "%s\\n" "$ips" | tr " " "\\n" | grep -Fxq '
           + shlex.quote(env['LEASE_MASTER_HOST']) + ' || exit 125; exec ' + shlex.join(args))
    return ['ssh', '-T', '-oBatchMode=yes', '-oStrictHostKeyChecking=yes',
            '-oForwardAgent=no', '-oForwardX11=no', '-oClearAllForwardings=yes',
            '-oControlMaster=no', '-oControlPath=none', '-oConnectTimeout=8',
            '-oServerAliveInterval=15', '-oServerAliveCountMax=3', alias, cmd]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--os1', help='SSH alias for OS1 workload access')
    parser.add_argument('--os2', help='SSH alias for OS2 workload access')
    parser.add_argument('program', help='absolute executable path on the controller host')
    parser.add_argument('args', nargs=argparse.REMAINDER)
    return subprocess.call(build(os.environ, parser.parse_args()), stdin=subprocess.DEVNULL)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError) as exc:
        sys.exit('Workload launcher error: %s' % exc)
