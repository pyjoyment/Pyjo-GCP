# Login with Identity Platform

`app.py` is an application of `Pyjoyment.Lite` whose users log in with an email
and a password of [Identity Platform](https://cloud.google.com/identity-platform),
the identity provider of a project of Google Cloud, in the place of the
authentication Basic: a browser gets a session, and a program sends an ID token
as `Authorization: Bearer` to `/api`. The application checks the tokens itself,
with the public keys of Google and `Pyjo.GCP.RSA`, without an SDK.

The users are those of a tenant of the project, not Google Accounts. Nobody
signs up on their own: `user.py` adds and deletes them, with the credentials of
an administrator that `Pyjo.GCP.Client` finds.

## Creating the tenant

OpenTofu 1.13 creates the tenant and an API key with the Application Default
Credentials of `gcloud auth application-default login`, in the project of the
variable `project`, which `-var project=NAME` or a `terraform.tfvars` of this
directory, which git ignores, gives. The project needs billing.

Identity Platform cannot be removed from a project, so take one for
experiments. It also adds Firebase to the project, which can create an API key
of its own, `Browser key (auto created by Firebase)`, without restrictions:
delete it when nothing uses it.

```sh
tofu -chdir=examples/identity_platform init
tofu -chdir=examples/identity_platform apply -var project=myproject
```

## Running

The application takes the outputs from its environment:

```sh
export IDENTITY_PLATFORM_PROJECT=$(tofu -chdir=examples/identity_platform output -raw project)
export IDENTITY_PLATFORM_TENANT=$(tofu -chdir=examples/identity_platform output -raw tenant)
export IDENTITY_PLATFORM_API_KEY=$(tofu -chdir=examples/identity_platform output -raw api_key)

uv run python examples/identity_platform/user.py add alice@example.com
uv run python examples/identity_platform/app.py daemon
```

Log in at <http://127.0.0.1:3000>. In production, set `APP_SECRET`, which signs
the sessions, to a long random value, the same for all instances, and
`PYJO_MODE=production`, with which the cookie of the session needs HTTPS.

A program gets an ID token, which is valid for an hour, with the same password:

```sh
TOKEN=$(curl -s "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=$IDENTITY_PLATFORM_API_KEY" \
  --json "{\"tenantId\": \"$IDENTITY_PLATFORM_TENANT\", \"email\": \"alice@example.com\", \"password\": \"$PASSWORD\", \"returnSecureToken\": true}" |
  jq -r .idToken)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:3000/api/me
```

A user that is deleted or disabled keeps the session for up to 8 hours,
`MAX_AGE` of `app.py`, and a token until it expires.

## Testing

The test runs the application against an API of its own:

```sh
uv run python -m Pyjo.Prove -l t/examples/identity_platform.py
```

or against Identity Platform, with a user that it adds and deletes:

```sh
TEST_IDENTITY_PLATFORM_PROJECT=$IDENTITY_PLATFORM_PROJECT \
  TEST_IDENTITY_PLATFORM_TENANT=$IDENTITY_PLATFORM_TENANT \
  TEST_IDENTITY_PLATFORM_API_KEY=$IDENTITY_PLATFORM_API_KEY \
  uv run python -m Pyjo.Prove -l t/examples/identity_platform.py
```

## Removing

The command below deletes the tenant with its users and the API key. Identity
Platform stays in the project, without a method to sign in, and the APIs stay
enabled:

```sh
tofu -chdir=examples/identity_platform destroy -var project=myproject
```

An `apply` after it needs the import of what stayed first:

```sh
tofu -chdir=examples/identity_platform import -var project=myproject \
  google_identity_platform_config.this projects/myproject/config
```
