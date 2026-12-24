import Pyjo.File
import Pyjo.GCP.Credentials.Chain
import Pyjo.GCP.Credentials.Metadata
import Pyjo.GCP.Resource
import Pyjo.IOLoop.Server
import Pyjo.Metrics
import Pyjo.Metrics.Export
import Pyjo.UserAgent

from Pyjo.Test import *

import contextlib
import os
import re
import socket
import subprocess
import sys
import time


# The attributes of the platforms of Google Cloud, against a metadata server in a process of its own, as in
# t/GCP_Credentials_Metadata.py, whose paths the test gives

tmp = Pyjo.File.tempdir()

SERVER = tmp.child('server.py').spew("""\
from Pyjoyment.Lite import *

app.log.level = 'fatal'
paths = {}
calls = []


@put('/paths')
def paths_action(c):
    paths.clear()
    paths.update(c.req.json())
    calls.clear()
    c.render(json={})


@get('/calls')
def calls_action(c):
    c.render(json=calls)


@get('/')
def ping(c):
    calls.append('/')
    c.res.headers.header('Metadata-Flavor', 'Google')
    c.render(text='computeMetadata/')


@get('/computeMetadata/v1/<*name>')
def value(c):
    calls.append(c.param('name'))
    if c.req.headers.header('Metadata-Flavor') != 'Google':
        return c.rendered(403)
    if c.param('name') not in paths:
        return c.rendered(404)
    c.render(text=paths[c.param('name')])


app.start()
""")

port = Pyjo.IOLoop.Server.object.generate_port()
base = f'127.0.0.1:{port}'
closed = f'127.0.0.1:{Pyjo.IOLoop.Server.object.generate_port()}'
server = subprocess.Popen(
    [sys.executable, str(SERVER), 'daemon', '-l', f'http://{base}'],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
deadline = time.monotonic() + 30
while True:
    try:
        socket.create_connection(('127.0.0.1', port), timeout=1).close()
        break
    except OSError:
        if time.monotonic() > deadline or server.poll() is not None:
            server.kill()
            raise
        time.sleep(0.1)

control = Pyjo.UserAgent.new(max_connections=0)


def calls():
    return control.get(f'http://{base}/calls').res.json()


# The variables of the platforms, and those of the credentials
NAMES = re.compile(r'^(GOOGLE_|GCLOUD_|CLOUDSDK_|GCE_|NO_GCE_|CLOUD_RUN_|K_|KUBERNETES_)')


@contextlib.contextmanager
def platform(paths, **values):
    control.put(f'http://{base}/paths', json={'project/project-id': 'myproject', **paths})
    saved = dict(os.environ)
    try:
        for name in [name for name in os.environ if NAMES.match(name)]:
            del os.environ[name]
        os.environ.update({'GCE_METADATA_HOST': base, 'GCE_METADATA_IP': base, 'CLOUDSDK_CONFIG': str(tmp), **values})
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def detect():
    return Pyjo.GCP.Resource.new().detect()


try:
    with subtest('Cloud Run'):
        paths = {'instance/region': 'projects/123/regions/europe-central2', 'instance/id': '00ab', 'instance/zone': 'z'}
        run = {
            'cloud.provider': 'gcp',
            'cloud.platform': 'gcp_cloud_run',
            'cloud.account.id': 'myproject',
            'gcp.project_id': 'myproject',
            'cloud.region': 'europe-central2',
            'faas.instance': '00ab',
        }
        env = {'K_SERVICE': 'shop', 'K_REVISION': 'shop-00001-abc', 'K_CONFIGURATION': 'shop'}
        with platform(paths, GCE_METADATA_IP=closed, **env):
            expected = {**run, 'faas.name': 'shop', 'faas.version': 'shop-00001-abc'}
            is_deeply_ok(detect(), expected, 'service')
            is_deeply_ok(sorted(calls()), ['instance/id', 'instance/region', 'project/project-id'], 'requests')
            results = []
            Pyjo.GCP.Resource.new().detect_p().then(results.append).wait()
            is_deeply_ok(results, [expected], 'non-blocking')

        env = {'CLOUD_RUN_JOB': 'report', 'CLOUD_RUN_EXECUTION': 'report-x1', 'CLOUD_RUN_TASK_INDEX': '0'}
        with platform(paths, **env):
            job = {'gcp.cloud_run.job.execution': 'report-x1', 'gcp.cloud_run.job.task_index': 0}
            is_deeply_ok(detect(), {**run, 'faas.name': 'report', **job}, 'job')

        with platform(paths, CLOUD_RUN_WORKER_POOL='queue', CLOUD_RUN_REVISION='queue-1'):
            is_deeply_ok(detect(), {**run, 'faas.name': 'queue', 'faas.version': 'queue-1'}, 'worker pool')

    with subtest('Google Kubernetes Engine'):
        paths = {
            'instance/attributes/cluster-name': 'prod',
            'instance/attributes/cluster-location': 'europe-central2',
            'instance/id': '42',
        }
        engine = {
            'cloud.provider': 'gcp',
            'cloud.platform': 'gcp_kubernetes_engine',
            'cloud.account.id': 'myproject',
            'gcp.project_id': 'myproject',
            'k8s.cluster.name': 'prod',
            'host.id': '42',
        }
        with platform(paths, KUBERNETES_SERVICE_HOST='10.0.0.1'):
            is_deeply_ok(detect(), {**engine, 'cloud.region': 'europe-central2'}, 'regional cluster')
        paths['instance/attributes/cluster-location'] = 'europe-central2-a'
        with platform(paths, KUBERNETES_SERVICE_HOST='10.0.0.1'):
            is_deeply_ok(detect(), {**engine, 'cloud.availability_zone': 'europe-central2-a'}, 'zonal cluster')

    with subtest('Compute Engine'):
        paths = {
            'instance/zone': 'projects/123/zones/europe-central2-a',
            'instance/machine-type': 'projects/123/machineTypes/e2-medium',
            'instance/id': '42',
            'instance/name': 'web-1',
        }
        engine = {
            'cloud.provider': 'gcp',
            'cloud.platform': 'gcp_compute_engine',
            'cloud.account.id': 'myproject',
            'gcp.project_id': 'myproject',
            'cloud.availability_zone': 'europe-central2-a',
            'cloud.region': 'europe-central2',
            'host.id': '42',
            'host.name': 'web-1',
            'host.type': 'e2-medium',
        }
        with platform(paths):
            is_deeply_ok(detect(), engine, 'instance')
        with platform(paths, KUBERNETES_SERVICE_HOST='10.0.0.1'):
            is_deeply_ok(detect(), engine, 'Kubernetes that is not of GKE')

    with subtest('Elsewhere'):
        missing = str(tmp.child('missing'))
        with platform({}, GCE_METADATA_IP=closed, GCE_METADATA_TIMEOUT='1'):
            metadata = Pyjo.GCP.Credentials.Metadata.new(attempts=1, product_name_file=missing)
            is_deeply_ok(Pyjo.GCP.Resource.new(metadata=metadata).detect(), {}, 'no metadata server')
        with platform({}, NO_GCE_CHECK='true', K_SERVICE='shop', K_CONFIGURATION='shop'):
            is_deeply_ok(detect(), {}, 'NO_GCE_CHECK')
            is_deeply_ok(calls(), [], 'no requests')
        with platform({}, GCE_METADATA_HOST=closed, GCE_METADATA_TIMEOUT='1', K_SERVICE='s', K_CONFIGURATION='s'):
            throws_ok(detect, re.compile(r'^Cannot reach the metadata server'), 'a server that does not answer')

    # The requests to the metadata server are not in the metrics of an application
    with subtest('Metrics'):
        reader = Pyjo.Metrics.Export.MetricReader.new()
        with platform({'instance/service-accounts/default/token': '{"access_token": "ya29", "expires_in": 3599}'}):
            Pyjo.Metrics.singleton.add_reader(reader)
            detect()
            ua = Pyjo.UserAgent.new(metrics=Pyjo.Metrics.new())
            is_ok(Pyjo.GCP.Credentials.Chain.new(ua=ua).credentials().token, 'ya29', 'token of the chain')
            is_deeply_ok(list(reader.collect().resource_metrics[0].scope_metrics), [], 'no requests')
            Pyjo.GCP.Credentials.Chain.new().credentials()
            is_ok(len(reader.collect().resource_metrics[0].scope_metrics), 1, 'requests of the default user agent')
        reader.shutdown()
finally:
    server.terminate()
    server.wait()

done_testing()
