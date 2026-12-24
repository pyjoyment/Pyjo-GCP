import Pyjo.File
import Pyjo.IOLoop.Server
import Pyjo.UserAgent

from Pyjo.Test import *

import os
import re
import subprocess
import sys
import time


# The service of examples/cloud_run_metrics on Cloud Run, at the URL of TEST_CLOUD_RUN_METRICS_URL, which "tofu output
# -raw url" gives, or otherwise the example in a process of its own, with the environment of Cloud Run, against a
# metadata server and a Telemetry API of the test, in another one

tmp = Pyjo.File.tempdir()
ROOT = Pyjo.File.curfile().dirname().dirname().dirname()
EXAMPLE = ROOT.child('examples', 'cloud_run_metrics', 'app', 'app.py').to_str()
URL = (os.environ.get('TEST_CLOUD_RUN_METRICS_URL') or '').rstrip('/')

GOOGLE = tmp.child('google.py').spew("""\
from Pyjoyment.Lite import *

app.log.level = 'fatal'
exports = []
METADATA = {
    'instance/id': '00ab',
    'instance/region': 'projects/123/regions/europe-central2',
    'project/project-id': 'myproject',
}


@get('/')
def ping(c):
    c.res.headers.header('Metadata-Flavor', 'Google')
    c.render(text='computeMetadata/')


@get('/computeMetadata/v1/instance/service-accounts/default/token')
def token(c):
    c.render(json={'access_token': 'ya29.metrics', 'expires_in': 3599, 'token_type': 'Bearer'})


@get('/computeMetadata/v1/<*name>')
def value(c):
    text = METADATA.get(c.param('name'))
    c.render(text=text) if text else c.rendered(404)


@post('/v1/metrics')
def export(c):
    metrics = c.req.json()['resourceMetrics'][0]
    # As the Telemetry API does, which answers with a Status in Protobuf
    if 'gcp.project_id' not in [attribute['key'] for attribute in metrics['resource']['attributes']]:
        c.render(data=b'\\x08\\x03\\x12\\x07Missing', format='bin', status=400)
        return
    exports.append({'authorization': c.req.headers.authorization, 'metrics': metrics})
    c.render(json={})


@get('/exports')
def exports_action(c):
    c.render(json=exports)


app.start()
""")

ua = Pyjo.UserAgent.new(max_connections=0)
servers = []


# Until the path answers with 200, as the one of the readiness does once the hooks of the start are done
def serve(script, path, **env):
    base = f'http://127.0.0.1:{Pyjo.IOLoop.Server.object.generate_port()}'
    env = {'PYTHONPATH': os.pathsep.join(path for path in sys.path if path), **env}
    process = subprocess.Popen([sys.executable, str(script), 'daemon', '-l', base], env={**ENV, **env})
    servers.append(process)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and process.poll() is None:
        if ua.get(f'{base}{path}').res.code == 200:
            break
        time.sleep(0.1)
    return base


# The environment without the credentials and the variables of OpenTelemetry of whoever runs the test
NAMES = re.compile(r'^(GOOGLE_|GCLOUD_|CLOUDSDK_|GCE_|NO_GCE_|OTEL_|PYJO_LISTEN)')
ENV = {name: value for name, value in os.environ.items() if not NAMES.match(name)}

try:
    if URL:
        google, base = None, URL
    else:
        google = serve(GOOGLE, '/')
        host = google.removeprefix('http://')
        base = serve(
            EXAMPLE,
            '/health/ready',
            CLOUDSDK_CONFIG=str(tmp),
            GCE_METADATA_HOST=host,
            GCE_METADATA_IP=host,
            K_CONFIGURATION='shop',
            K_REVISION='shop-00001-abc',
            K_SERVICE='shop',
            OTEL_EXPORTER_OTLP_ENDPOINT=google,
            OTEL_METRIC_EXPORT_INTERVAL='500',
            OTEL_SERVICE_NAME='shop',
            PYJO_LOG_LEVEL='warn',
        )

    with subtest('Application'):
        like_ok(ua.get(f'{base}/').res.text, r'^Hello Pyjoyment', 'hello')
        is_ok(ua.get(f'{base}/health/ready').res.code, 200, 'ready')
        for amount, paid in ((10, True), (0, False), (5, True)):
            tx = ua.post(f'{base}/orders', json={'amount': amount})
            is_deeply_ok((tx.res.code, tx.res.json()), (201, {'paid': paid}), f'order of {amount}')

    with subtest('Metrics'):
        if google is None:
            skip('the metrics are in Cloud Monitoring', 1)
        else:
            # The export after the last order
            found = {}
            deadline = time.monotonic() + 30
            while 'shop.orders' not in found and time.monotonic() < deadline:
                time.sleep(0.2)
                exports = ua.get(f'{google}/exports').res.json()
                for export in exports:
                    for scope in export['metrics']['scopeMetrics']:
                        found.update({metric['name']: metric for metric in scope['metrics']})

            is_deeply_ok({export['authorization'] for export in exports}, {'Bearer ya29.metrics'}, 'token')
            attributes = exports[-1]['metrics']['resource']['attributes']
            resource = {item['key']: item['value'].get('stringValue') for item in attributes}
            expected = {
                'cloud.account.id': 'myproject',
                'cloud.platform': 'gcp_cloud_run',
                'cloud.region': 'europe-central2',
                'faas.name': 'shop',
                'faas.version': 'shop-00001-abc',
                'gcp.project_id': 'myproject',
                'service.name': 'shop',
            }
            is_deeply_ok({name: resource.get(name) for name in expected}, expected, 'resource')
            points = found['shop.orders']['sum']['dataPoints']
            counts = {point['attributes'][0]['value']['stringValue']: point['asInt'] for point in points}
            is_deeply_ok(counts, {'paid': '2', 'declined': '1'}, 'orders')
            ok('http.server.request.duration' in found, 'requests of the application')
            ok('process.uptime' in found, 'process')
            ok('http.client.request.duration' not in found, 'no requests of the exporter and of the credentials')
finally:
    for process in reversed(servers):
        process.terminate()
        process.wait()

done_testing()
