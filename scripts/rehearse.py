#!/usr/bin/env python3
"""Hold a real logical reservation briefly, without launching a model or touching NPUs."""
import argparse
import json
import os
import time

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('seconds', type=int, choices=range(1,181), metavar='1..180')
a = p.parse_args()
keys = ('LEASE_ROLE','LEASE_JOB','LEASE_TICKET','LEASE_OS1_DEVICES','LEASE_OS2_DEVICES')
keys += tuple(k for k in ('LEASE_AGENT','LEASE_TASK') if k in os.environ)
print(json.dumps({k: os.environ[k] for k in keys}), flush=True)
time.sleep(a.seconds)
