# /// script
# requires-python = ">=3.12"
# dependencies = ["Pyjo-GCP", "Pyjo-OpenTelemetry"]
#
# [tool.uv.sources]
# Pyjo-GCP = { path = "../../.." }
# Pyjo-OpenTelemetry = { git = "https://github.com/pyjoyment/Pyjo-OpenTelemetry" }
# ///
import Pyjo.GCP.Client
import Pyjo.GCP.Resource
import Pyjo.Metrics
import Pyjo.Metrics.Runtime
import Pyjo.UserAgent

from Pyjoyment.Lite import *

import os


# Cloud Run keeps some paths that end with "z" for itself, as "/healthz"
plugin('Health', livez='/health/live', readyz='/health/ready', healthz=None)

# The metrics of the application and of Pyjoyment, sent to the Telemetry API of OTEL_EXPORTER_OTLP_ENDPOINT, which takes
# 200 data points in a request. The requests of the tokens have metrics of their own, which nobody reads
if os.environ.get('OTEL_EXPORTER_OTLP_ENDPOINT'):
    gcp = Pyjo.GCP.Client.new(service='telemetry', ua=Pyjo.UserAgent.new(metrics=Pyjo.Metrics.new()))
    plugin('OpenTelemetry', authorize=gcp.authorize, max_data_points=200)

    # The region and the service, which Cloud Monitoring files the metrics under
    @hook('after_server_start')
    async def after_server_start(server, app):
        attributes = await Pyjo.GCP.Resource.new().detect_p()
        app.metrics.resource = {**attributes, **app.metrics.resource}


# The metrics of the process and of Python
Pyjo.Metrics.Runtime.new(app.metrics)

# The metrics of the application, which Cloud Run cannot know
orders = app.metrics.meter('shop').create_counter('shop.orders', unit='{order}', description='Orders.')


@get('/')
def index(c):
    c.render(text='Hello Pyjoyment on Cloud Run, with metrics!')


@post('/orders')
def order(c):
    paid = (c.req.json('/amount') or 0) > 0
    orders.add(1, {'status': 'paid' if paid else 'declined'})
    c.render(json={'paid': paid}, status=201)


app.start()
