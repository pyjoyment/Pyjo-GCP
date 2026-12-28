import Pyjo.File
import Pyjo.GCP.RSA
import Pyjo.IOLoop.Server
import Pyjo.JSON
import Pyjo.URL
import Pyjo.UserAgent

from Pyjo.Test import *
from Pyjo.Util import b64url_decode, b64url_encode, hmac_sha256_bytes

import os
import re
import subprocess
import sys
import time


# The example against Identity Platform of TEST_IDENTITY_PLATFORM_PROJECT, TEST_IDENTITY_PLATFORM_TENANT and
# TEST_IDENTITY_PLATFORM_API_KEY, the outputs of its OpenTofu, with a user that user.py adds and deletes, or otherwise
# against an API of the test, in a process of its own, whose tokens have a signature of RS256

tmp = Pyjo.File.tempdir()
ROOT = Pyjo.File.curfile().dirname().dirname().dirname()
EXAMPLE = ROOT.child('examples', 'identity_platform')
LIB = ROOT.child('t', 'lib').to_str()
sys.path.insert(0, LIB)

import Key  # noqa: E402  # "Module level import not at top of file", as it is in t/lib


REAL = {name: os.environ.get(f'TEST_{name}') or '' for name in (
    'IDENTITY_PLATFORM_PROJECT', 'IDENTITY_PLATFORM_TENANT', 'IDENTITY_PLATFORM_API_KEY'
)}  # fmt: skip
real = all(REAL.values())
PROJECT = REAL['IDENTITY_PLATFORM_PROJECT'] or 'myproject'
TENANT = REAL['IDENTITY_PLATFORM_TENANT'] or 'users-ab12c'
EMAIL = f'pyjoyment-{os.getpid()}-{int(time.time())}@example.com'
PASSWORD = b64url_encode(os.urandom(18))

GOOGLE = tmp.child('google.py').spew("""\
import Key
import Pyjo.GCP.RSA

from Pyjo.Util import b64url_encode
from Pyjoyment.Lite import *

import time

app.log.level = 'fatal'
key = Pyjo.GCP.RSA.new(Key.N, Key.E, Key.D, Key.P, Key.Q)
users = {}
requests = {'keys': 0}
logins = {}


def error(c, message, status=400):
    c.render(json={'error': {'code': status, 'message': message}}, status=status)


@get('/')
def ping(c):
    c.render(text='OK')


@get('/requests')
def count(c):
    c.render(json=requests)


@get('/keys')
def keys(c):
    requests['keys'] += 1
    c.res.headers.cache_control = 'public, max-age=3600'
    n, e = (b64url_encode(x.to_bytes((x.bit_length() + 7) // 8)) for x in (Key.N, Key.E))
    c.render(json={'keys': [{'kid': 'key-1', 'kty': 'RSA', 'alg': 'RS256', 'use': 'sig', 'n': n, 'e': e}]})


# A colon in a pattern would be a placeholder
@post('/v1/<#method>')
def method(c):
    if c.param('key') != 'api-key':
        return error(c, 'API key not valid. Please pass a valid API key.')
    match c.param('method'):
        case 'accounts:signInWithPassword':
            sign_in(c)
        case 'accounts:createAuthUri':
            create_auth_uri(c)
        case 'accounts:signInWithIdp':
            sign_in_with_idp(c)


def sign_in(c):
    data = c.req.json()
    if data['tenantId'] != 'users-ab12c' or users.get(data['email']) != data['password']:
        return error(c, 'INVALID_LOGIN_CREDENTIALS')
    c.render(json={'idToken': id_token(data['email'])})


def id_token(email):
    now = int(time.time())
    claims = {
        'iss': 'https://securetoken.google.com/myproject', 'aud': 'myproject', 'sub': 'user-1', 'iat': now,
        'exp': now + 3600, 'email': email, 'firebase': {'tenant': 'users-ab12c'},
    }
    return key.jwt(claims, key_id='key-1')


# The login with Google, whose code is the email of the account
def create_auth_uri(c):
    data = c.req.json()
    if (data['tenantId'], data['providerId'], data['authFlowType']) != ('users-ab12c', 'google.com', 'CODE_FLOW'):
        return error(c, 'OPERATION_NOT_ALLOWED')
    n = str(len(logins))
    logins[f'session-{n}'] = data['continueUri']
    c.render(json={'authUri': f'https://accounts.google.com/o/oauth2/auth?state=state-{n}', 'sessionId': f'session-{n}'})


def sign_in_with_idp(c):
    data = c.req.json()
    url = Pyjo.URL.new(data['requestUri'])
    email = url.query.param('code')
    if logins.pop(data['sessionId'], None) != str(url).split('?')[0]:
        return error(c, 'INVALID_IDP_RESPONSE : Another session')
    if email.startswith('unverified'):
        return c.render(json={'needConfirmation': True})
    if email not in users:
        return error(c, 'ADMIN_ONLY_OPERATION')
    c.render(json={'idToken': id_token(email)})


# The API of an administrator
@post('/v1/projects/myproject/tenants/users-ab12c/<#accounts>')
def accounts(c):
    data = c.req.json()
    match c.param('accounts'):
        case 'accounts':
            users[data['email']] = data['password']
            c.render(json={'localId': data['email']})
        case 'accounts:lookup':
            c.render(json={'users': [{'localId': email} for email in data['email'] if email in users]})
        case 'accounts:delete':
            del users[data['localId']]
            c.render(json={})


app.start()
""")

ua = Pyjo.UserAgent.new(max_connections=0)
servers = []

NAMES = re.compile(r'^(GOOGLE_|GCLOUD_|CLOUDSDK_|GCE_|IDENTITY|APP_SECRET|PYJO_LISTEN)')
ENV = {name: value for name, value in os.environ.items() if real or not NAMES.match(name)}
ENV.update(APP_SECRET='secret', PYJO_LOG_LEVEL='fatal', PYTHONPATH=os.pathsep.join(path for path in sys.path if path))


def serve(script, path, **env):
    base = f'http://127.0.0.1:{Pyjo.IOLoop.Server.object.generate_port()}'
    servers.append(subprocess.Popen([sys.executable, str(script), 'daemon', '-l', base], env={**ENV, **env}))
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and servers[-1].poll() is None:
        if ua.get(f'{base}{path}').res.code == 200:
            break
        time.sleep(0.1)
    return base


def user(action, **kwargs):
    command = [sys.executable, EXAMPLE.child('user.py').to_str(), action, EMAIL]
    return subprocess.run(command, env={**ENV, **env}, capture_output=True, text=True, timeout=60, **kwargs)


def log_in(browser, email, password):
    form = browser.get(f'{base}/login').res.dom()
    token = form.at('input[name=csrf_token]')['value']
    return browser.post(f'{base}/login', form={'csrf_token': token, 'email': email, 'password': password})


def me(token):
    tx = ua.get(f'{base}/api/me', {'Authorization': f'Bearer {token}'})
    return tx.res.code


added = None
try:
    if real:
        google, env = None, REAL
        endpoint = 'https://identitytoolkit.googleapis.com'
    else:
        google = endpoint = serve(GOOGLE, '/')
        env = {
            'CLOUDSDK_CONFIG': str(tmp),
            'IDENTITYTOOLKIT_EMULATOR_HOST': google,
            'IDENTITY_PLATFORM_API_KEY': 'api-key',
            'IDENTITY_PLATFORM_GOOGLE': '1',
            'IDENTITY_PLATFORM_KEYS_URL': f'{google}/keys',
            'IDENTITY_PLATFORM_PROJECT': PROJECT,
            'IDENTITY_PLATFORM_TENANT': TENANT,
        }
    added = user('add', input=f'{PASSWORD}\n')
    is_ok(added.returncode, 0, 'user added') or diag(added.stderr)
    base = serve(EXAMPLE.child('app.py'), '/login', **env)

    with subtest('Session of a browser'):
        browser = Pyjo.UserAgent.new(max_connections=0)
        tx = browser.get(f'{base}/')
        is_deeply_ok((tx.res.code, tx.res.headers.location), (302, '/login'), 'login needed')

        tx = browser.post(f'{base}/login', form={'email': EMAIL, 'password': PASSWORD})
        is_ok(tx.res.code, 403, 'login without the CSRF token')
        for email, password in ((EMAIL, 'wrong-password'), (f'no-{EMAIL}', PASSWORD), ('', '')):
            tx = log_in(browser, email, password)
            is_ok(tx.res.code, 403, 'login rejected')
            is_ok(tx.res.dom().at('p.error').text, 'Wrong email or password', 'the same error')
        is_ok(browser.get(f'{base}/').res.code, 302, 'still no session')

        tx = log_in(browser, EMAIL, PASSWORD)
        is_deeply_ok((tx.res.code, tx.res.headers.location), (302, '/'), 'logged in')
        tx = browser.get(f'{base}/')
        is_ok(tx.res.dom().at('p').text, f'Hello {EMAIL}!', 'user of the session')

        is_ok(browser.post(f'{base}/logout').res.code, 403, 'logout without the CSRF token')
        token = tx.res.dom().at('input[name=csrf_token]')['value']
        is_ok(browser.post(f'{base}/logout', form={'csrf_token': token}).res.code, 302, 'logged out')
        is_ok(browser.get(f'{base}/').res.code, 302, 'no session')

    with subtest('Login with Google'):
        if real:
            is_ok(ua.get(f'{base}/login/google').res.code, 404, 'no login with Google without its variable')
        else:
            is_ok(ua.get(f'{base}/login').res.dom().at('a')['href'], '/login/google', 'link of the form')

            def login_with_google(query, state=None):
                browser = Pyjo.UserAgent.new(max_connections=0)
                url = Pyjo.URL.new(browser.get(f'{base}/login/google').res.headers.location)
                is_ok(url.host, 'accounts.google.com', 'redirect to Google')
                callback = f'{base}/login/google/callback?state={state or url.query.param("state")}&{query}'
                return browser, callback, browser.get(callback)

            browser, callback, tx = login_with_google(f'code={EMAIL}')
            is_deeply_ok((tx.res.code, tx.res.headers.location), (302, '/'), 'logged in')
            is_ok(browser.get(f'{base}/').res.dom().at('p').text, f'Hello {EMAIL}!', 'user of the session')
            is_ok(browser.get(callback).res.code, 403, 'callback only once')
            is_ok(ua.get(callback).res.code, 403, 'callback of another browser')

            for name, message, args in (
                ('another state', 'The login has expired, try again', (f'code={EMAIL}', 'other')),
                ('cancelled', 'The login with Google was cancelled', ('error=access_denied',)),
                ('unknown user', 'This Google Account has no access', (f'code=no-{EMAIL}',)),
                ('unverified email', 'This Google Account has no access', (f'code=unverified-{EMAIL}',)),
            ):
                browser, callback, tx = login_with_google(*args)
                is_deeply_ok((tx.res.code, tx.res.dom().at('p.error').text), (403, message), name)
                is_ok(browser.get(f'{base}/').res.code, 302, 'no session')

    with subtest('Token of a program'):
        tx = ua.post(
            f'{endpoint}/v1/accounts:signInWithPassword?key={env["IDENTITY_PLATFORM_API_KEY"]}',
            json={'email': EMAIL, 'password': PASSWORD, 'tenantId': TENANT, 'returnSecureToken': True},
        )
        token = tx.res.json('/idToken')
        tx = ua.get(f'{base}/api/me', {'Authorization': f'Bearer {token}'})
        is_deeply_ok((tx.res.code, tx.res.json('/email')), (200, EMAIL), 'user of the token')

        tx = ua.get(f'{base}/api/me')
        is_deeply_ok((tx.res.code, tx.res.headers.www_authenticate), (401, 'Bearer'), 'no token')

        header, payload, signature = token.split('.')
        claims = Pyjo.JSON.decode_json(b64url_decode(payload))

        def segment(value):
            return b64url_encode(Pyjo.JSON.encode_json(value))

        none = segment({'alg': 'none', 'typ': 'JWT'})
        hs256 = segment({**Pyjo.JSON.decode_json(b64url_decode(header)), 'alg': 'HS256'})
        is_ok(me(f'{header}.{segment({**claims, "sub": "admin"})}.{signature}'), 401, 'changed claims')
        is_ok(me(f'{none}.{payload}.'), 401, 'no signature')
        is_ok(me(f'{none}.{payload}.{signature}'), 401, 'algorithm none')
        mac = b64url_encode(hmac_sha256_bytes(f'{hs256}.{payload}'.encode(), b'secret'))
        is_ok(me(f'{hs256}.{payload}.{mac}'), 401, 'algorithm HS256')
        is_ok(me(f'{header}.{payload}.{signature}!'), 401, 'characters that are not Base64')
        is_ok(me(f'{header}.{payload}'), 401, 'two parts')
        is_ok(me(f'{segment([])}.{segment([])}.{signature}'), 401, 'not objects')
        is_ok(me('a.b.c'), 401, 'not Base64')
        is_ok(me(f'{header}.{payload}.a'), 401, 'signature that is not Base64')
        is_ok(me(f'{header}.{b64url_encode(b"{")}.{signature}'), 401, 'not JSON')
        is_ok(me(f'{header}.{b64url_encode(b"[" * 5000)}.{signature}'), 401, 'nested JSON')

    with subtest('Claims'):
        if real:
            skip('only Google signs the tokens', 1)
        else:
            key = Pyjo.GCP.RSA.new(Key.N, Key.E, Key.D, Key.P, Key.Q)
            is_ok(me(key.jwt(claims, key_id='key-1')), 200, 'token of the test')
            now = int(time.time())
            for name, change in (
                ('another issuer', {'iss': 'https://securetoken.google.com/other'}),
                ('another audience', {'aud': 'other'}),
                ('another tenant', {'firebase': {'tenant': 'other-ab12c'}}),
                ('no tenant', {'firebase': {}}),
                ('expired', {'exp': now - 60}),
                ('of the future', {'iat': now + 600}),
                ('no subject', {'sub': ''}),
            ):
                is_ok(me(key.jwt({**claims, **change}, key_id='key-1')), 401, name)
            requested = ua.get(f'{google}/requests').res.json('/keys')
            for n in range(3):
                is_ok(me(key.jwt(claims, key_id=f'other-{n}')), 401, 'unknown key')
            ok(ua.get(f'{google}/requests').res.json('/keys') <= requested + 1, 'keys are not requested for each token')
finally:
    if added is not None and added.returncode == 0:
        deleted = user('delete')
        is_ok(deleted.returncode, 0, 'user deleted') or diag(deleted.stderr)
    for server in servers:
        server.terminate()
    for server in servers:
        server.wait()

is_deeply_ok([server.returncode for server in servers], [0] * len(servers), 'servers stopped')

done_testing()
