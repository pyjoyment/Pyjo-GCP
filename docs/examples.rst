Examples
========

The scripts of the directory ``examples`` of the repository, with the
Application Default Credentials that the client libraries of Google find, of
any kind, as :mod:`Pyjo.GCP.Credentials.Chain` finds them.


Cloud Storage
-------------

A bucket of Cloud Storage as a website, with :mod:`Pyjo.GCP.Client` and the
calls of :mod:`Pyjo.GCP.Call`, whose requests the actions await in the event
loop of the server, without a client library of Google: the content of an
object, as it comes, of a call that forwards it to the client, with the
headers of its metadata, ``index.html`` of a folder, or the list of its
folders and objects. ::

    uv run python examples/gcs.py --bucket mybucket daemon

.. include:: ../examples/gcs.py
   :code: python


Gmail
-----

A message of the standard input sent with the Gmail API, in the place of
``sendmail``, with its options that PHP, cron and the others give it, as the
user of the credentials, or the subject of the domain-wide delegation of a
service account, of a key or impersonated without one, and a call of
:mod:`Pyjo.GCP.Call` whose request has the message itself, of the media
upload of ``messages.send``. With ``-bd``, an SMTP server of
:mod:`Pyjo.IOLoop`, whose sessions are coroutines that send their messages
to the Gmail API in its event loop, and log them with :mod:`Pyjo.Log`. ::

    uv run python examples/sendmail.py --subject noreply@example.com -t -i < message.eml
    uv run python examples/sendmail.py --subject noreply@example.com -bd --listen 127.0.0.1:2525

.. include:: ../examples/sendmail.py
   :code: python


Metrics on Cloud Run
--------------------

An application on Google Cloud Run that sends its metrics to Cloud Monitoring,
with the plugin of the distribution Pyjo-OpenTelemetry, the access tokens of
:meth:`~Pyjo.GCP.Client.Pyjo_GCP_Client.authorize` and the attributes of
:mod:`Pyjo.GCP.Resource`, without a collector. The directory of the example has
the OpenTofu that deploys it, with a dashboard, and its ``README.md`` says how,
and what the metrics cost. ::

    uv run python examples/cloud_run_metrics/app/app.py daemon

.. include:: ../examples/cloud_run_metrics/app/app.py
   :code: python


Login with Identity Platform
----------------------------

An application whose users log in with an email and a password of Identity
Platform, which gives a browser a session, and takes an ID token of a program
in the header ``Authorization``. The users can log in with a Google Account too,
with an OAuth client of the console. The application checks the signature and the
claims of the tokens itself, with the public keys of Google and
:func:`Pyjo.GCP.RSA.verify`. The directory of the example has the OpenTofu of
the tenant, and ``user.py``, which adds and deletes the users with
:mod:`Pyjo.GCP.Client`; its ``README.md`` says how to run them. ::

    uv run python examples/identity_platform/app.py daemon

.. include:: ../examples/identity_platform/app.py
   :code: python

.. include:: ../examples/identity_platform/user.py
   :code: python
