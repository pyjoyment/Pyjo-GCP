"""
The users of the tenant, with the Application Default Credentials, as nobody signs up on their own:

    python user.py add alice@example.com < password.txt
    python user.py add alice@gmail.com < /dev/null  # no password, for a login with Google only
    python user.py delete alice@example.com
"""

import Pyjo.GCP.Call
import Pyjo.GCP.Client

from Pyjo.Util import die

import getpass
import os
import sys


USAGE = 'Usage: user.py add|delete EMAIL\n'
if len(sys.argv) != 3 or sys.argv[1] not in ('add', 'delete'):
    die(USAGE)
action, email = sys.argv[1:]

project, tenant = (
    os.environ.get(name) or die(f'Missing the environment variable {name}')
    for name in ('IDENTITY_PLATFORM_PROJECT', 'IDENTITY_PLATFORM_TENANT')
)
accounts = f'/v1/projects/{project}/tenants/{tenant}/accounts'

# The API bills a project, which the credentials of a user of gcloud do not have themselves
client = Pyjo.GCP.Client.new(service='identitytoolkit', quota_project=project)


def call(path, data):
    return client.call(Pyjo.GCP.Call.new('POST', path, data))


if action == 'add':
    password = getpass.getpass() if sys.stdin.isatty() else sys.stdin.readline().rstrip('\n')
    user = call(accounts, {'email': email, **({'password': password} if password else {})})
    print(user['localId'])
else:
    users = call(f'{accounts}:lookup', {'email': [email]}).get('users') or die(f'No user {email}\n')
    call(f'{accounts}:delete', {'localId': users[0]['localId']})
