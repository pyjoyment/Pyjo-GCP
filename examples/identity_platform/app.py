"""
__DATA__

@@ index.html.ep
<!DOCTYPE html>
<html>
  <head><title>Identity Platform</title></head>
  <body>
    <p>Hello <%= email %>!</p>
    %= csrf_button_to('Log out', 'logout')
  </body>
</html>

@@ login.html.ep
<!DOCTYPE html>
<html>
  <head><title>Log in</title></head>
  <body>
    % if error:
    <p class="error"><%= error %></p>
    % end
    <form action="<%= url_for('login') %>" method="POST">
      %= csrf_field()
      <label>Email <input type="email" name="email" autocomplete="username" required></label>
      <label>Password <input type="password" name="password" autocomplete="current-password" required></label>
      <button>Log in</button>
    </form>
    % if google:
    <p><a href="<%= url_for('google') %>">Log in with Google</a></p>
    % end
  </body>
</html>
"""

import Pyjo.Exception
import Pyjo.GCP.Config
import Pyjo.GCP.RSA
import Pyjo.JSON

from Pyjo.Util import b64url_decode, die, generate_secret, secure_compare
from Pyjoyment.Lite import *

import os
import re
import time


def setting(name):
    return os.environ.get(name) or die(f'Missing the environment variable {name}')


# The outputs of the OpenTofu of this directory. The API key is of the server only here, but it is not a secret of
# Identity Platform: it names the project, and a page with the SDK of Firebase shows it to anyone
PROJECT = setting('IDENTITY_PLATFORM_PROJECT')
TENANT = setting('IDENTITY_PLATFORM_TENANT')
API_KEY = setting('IDENTITY_PLATFORM_API_KEY')

# Whether the tenant has the provider google.com too, for the users with a Google Account, as of Gmail
GOOGLE = bool(os.environ.get('IDENTITY_PLATFORM_GOOGLE'))

# The endpoint of the API, or the one of IDENTITYTOOLKIT_EMULATOR_HOST, and the public keys of its tokens
ENDPOINT = Pyjo.GCP.Config.new().endpoint_url('identitytoolkit')
KEYS_URL = (
    os.environ.get('IDENTITY_PLATFORM_KEYS_URL')
    or 'https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com'
)

# The session is refreshed by every request, so it has a limit of its own, after which a disabled user is out too
MAX_AGE = 8 * 3600

# The difference of the clocks of Google and of the server, in seconds
LEEWAY = 30

# The errors of the API that are of who logs in; any other, as of the API key, is one of the configuration
REJECTED = {
    'ADMIN_ONLY_OPERATION',
    'EMAIL_NOT_FOUND',
    'INVALID_EMAIL',
    'INVALID_IDP_RESPONSE',
    'INVALID_LOGIN_CREDENTIALS',
    'INVALID_PASSWORD',
    'TOO_MANY_ATTEMPTS_TRY_LATER',
    'USER_DISABLED',
}

app.secrets = [os.environ.get('APP_SECRET') or generate_secret()]
app.sessions.secure = app.mode != 'development'


# The public keys by their IDs, kept as long as Cache-Control of Google says. A key that is not there is requested
# again, as Google rotates them, but at most once a minute, as anyone can send a token with an ID of a key
class Keys:
    def __init__(self):
        self.keys = {}
        self.expires = 0
        self.requested = float('-inf')

    async def get(self, c, kid):
        now = time.monotonic()
        if now >= self.expires or (kid not in self.keys and now >= self.requested + 60):
            self.requested = now
            res = (await c.ua().get_p(KEYS_URL)).result
            if res.code != 200:
                raise Pyjo.Exception.new(f'The keys of Identity Platform: {res.code}')
            self.keys = {
                key['kid']: (int.from_bytes(b64url_decode(key['n'])), int.from_bytes(b64url_decode(key['e'])))
                for key in res.json('/keys')
                if key['kty'] == 'RSA'
            }
            max_age = re.search(r'max-age=(\d+)', res.headers.cache_control or '')
            self.expires = now + (int(max_age[1]) if max_age else 300)
        return self.keys.get(kid)


keys = Keys()


class InvalidToken(Exception):
    pass


# The claims of an ID token of Identity Platform, once all of it is checked:
# https://cloud.google.com/identity-platform/docs/verify-id-tokens. The algorithm, the URL of the keys, the issuer, the
# audience and the tenant are those of the application, never the ones that the token names
async def verify(c, token):
    # b64url_decode skips what is not Base64, so that the form of the token is checked first
    if len(token) > 8192 or not re.fullmatch(r'[\w-]+\.[\w-]+\.[\w-]+', token, re.ASCII):
        raise InvalidToken('not a JSON Web Token')
    data = token.rpartition('.')[0]
    try:
        header, claims, signature = (b64url_decode(part) for part in token.split('.'))
        header, claims = Pyjo.JSON.decode_json(header), Pyjo.JSON.decode_json(claims)
    except (Pyjo.Exception.object, RecursionError, ValueError):
        raise InvalidToken('not Base64 of JSON') from None
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise InvalidToken('not objects of JSON')

    if header.get('alg') != 'RS256' or not isinstance(header.get('kid'), str):
        raise InvalidToken('another algorithm')
    if (key := await keys.get(c, header['kid'])) is None:
        raise InvalidToken('an unknown key')
    if not Pyjo.GCP.RSA.verify(*key, data.encode(), signature):
        raise InvalidToken('an invalid signature')

    now = time.time()
    if claims.get('iss') != f'https://securetoken.google.com/{PROJECT}' or claims.get('aud') != PROJECT:
        raise InvalidToken('of another project')
    if (claims.get('firebase') or {}).get('tenant') != TENANT:
        raise InvalidToken('of another tenant')
    if not claims.get('sub') or claims.get('exp', 0) <= now - LEEWAY or claims.get('iat', now) > now + LEEWAY:
        raise InvalidToken('expired, or not valid yet')
    return claims


# The response of a method of the accounts, or an empty one if the API rejects who logs in
async def accounts(c, method, **data):
    url = Pyjo.URL.new(f'{ENDPOINT}/v1/accounts:{method}')
    url.query = {'key': API_KEY}
    res = (await c.ua().post_p(url, json={'tenantId': TENANT, **data})).result
    if res.code == 200:
        return res.json()

    # As "INVALID_LOGIN_CREDENTIALS" or "TOO_MANY_ATTEMPTS_TRY_LATER : Access to this account ..."
    message = res.json('/error/message') or ''
    if message.split(' ')[0] in REJECTED:
        c.log().info(f'Login rejected: {message}')
        return {}
    raise Pyjo.Exception.new(f'Identity Platform: {res.code} {message}')


# The session of the user of an ID token. The token itself does not go there, as the session is signed, but not encrypted
async def log_in(c, token):
    claims = await verify(c, token)
    c.session(user={'sub': claims['sub'], 'email': claims.get('email')}, login_time=int(time.time()))
    c.redirect_to('index')


def rejected(c, error):
    c.render('login', error=error, google=GOOGLE, status=403)


@get('/login')
def login_form(c):
    c.render('login', error=None, google=GOOGLE)


@post('/login')
async def login(c):
    # The route has the name of the template, which would be rendered by itself at the first await
    c.render_later()
    if c.validation().csrf_protect().has_error('csrf_token'):
        return rejected(c, 'The form has expired, try again')

    # The same answer for an unknown user and a wrong password
    email, password = c.param('email') or '', c.param('password') or ''
    result = await accounts(c, 'signInWithPassword', email=email, password=password, returnSecureToken=True)
    if not (token := result.get('idToken')):
        return rejected(c, 'Wrong email or password')
    await log_in(c, token)


# Google asks the user and redirects back to the application with a code, which Identity Platform, the one that has the
# secret of the OAuth client, changes for an ID token of its own, as the one of a password
if GOOGLE:

    @get('/login/google', 'google')
    async def google(c):
        result = await accounts(
            c,
            'createAuthUri',
            providerId='google.com',
            continueUri=str(c.url_for('google_callback').to_abs()),
            authFlowType='CODE_FLOW',
            oauthScope='openid email',
            customParameter={'prompt': 'select_account'},
        )
        url = Pyjo.URL.new(result['authUri'])
        c.session(google={'state': url.query.param('state'), 'session_id': result['sessionId']})
        c.redirect_to(url)

    @get('/login/google/callback', 'google_callback')
    async def google_callback(c):
        # The login has to be the one that this browser has started, and only once
        attempt = c.session().pop('google', None)
        if not attempt or not secure_compare(c.param('state') or '', attempt['state']):
            return rejected(c, 'The login has expired, try again')
        if not c.param('code'):
            return rejected(c, 'The login with Google was cancelled')

        # Without a token for a user that nobody has added, or whose email Google has not verified
        result = await accounts(
            c,
            'signInWithIdp',
            requestUri=str(c.req.url.to_abs()),
            sessionId=attempt['session_id'],
            returnSecureToken=True,
        )
        if not (token := result.get('idToken')):
            return rejected(c, 'This Google Account has no access')
        await log_in(c, token)


# A program has an ID token in the header Authorization, in the place of the user and the password of Basic
@under('/api')
async def bearer(c):
    scheme, _, token = (c.req.headers.authorization or '').partition(' ')
    try:
        if scheme.lower() != 'bearer':
            raise InvalidToken('missing')
        claims = await verify(c, token.strip())
    except InvalidToken as e:
        c.log().info(f'Token rejected: {e}')
        c.res.headers.www_authenticate = 'Bearer'
        c.render(json={'error': 'Invalid token'}, status=401)
        return None
    c.stash(claims=claims)
    return True


@get('/me')
def me(c):
    claims = c.stash('claims')
    c.render(json={'sub': claims['sub'], 'email': claims.get('email')})


# A browser has a session
@under('/')
def logged_in(c):
    if c.session('user') and time.time() - c.session('login_time') < MAX_AGE:
        return True
    c.redirect_to('login')
    return None


@get('/', 'index')
def index(c):
    c.render('index', email=c.session('user')['email'])


@post('/logout')
def logout(c):
    if c.validation().csrf_protect().has_error('csrf_token'):
        return c.render(text='Invalid CSRF token', status=403)
    c.session(expires=1)
    c.redirect_to('login')


app.start()
