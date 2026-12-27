# Metrics of an application on Google Cloud Run

`app/app.py` is an application of `Pyjoyment.Lite` on Cloud Run that sends its
metrics to Cloud Monitoring, next to those that Cloud Run has of the service:
the orders of the application, the requests by their routes, and the memory of
its workers. The plugin `OpenTelemetry` of
[Pyjo-OpenTelemetry](https://github.com/pyjoyment/Pyjo-OpenTelemetry) sends
them with OTLP to the Telemetry API of Google Cloud, with the access tokens of
`Pyjo.GCP.Client` and the attributes of `Pyjo.GCP.Resource`, without a
collector in a container next to the application and without an SDK.

The OpenTofu of this directory deploys it from its source, without an image, as
[`cloud_run_source/`](https://github.com/pyjoyment/Pyjoyment/tree/main/examples/cloud_run_source)
of Pyjoyment, with a service account that only writes metrics, and a dashboard
of them. This deployment is a preview of Cloud Run, so it needs the provider
`google-beta`.

## Running locally

Without `OTEL_EXPORTER_OTLP_ENDPOINT` the application sends nothing:

```sh
uv run python examples/cloud_run_metrics/app/app.py daemon
```

Its test runs it against a metadata server and a Telemetry API of its own:

```sh
uv run python -m Pyjo.Prove -l t/examples/cloud_run_metrics.py
```

## Deploying to Google Cloud

The generator writes the archive to `app/dist`, which git ignores, for the
Python of the base image of the variable `base_image`,
`google-24/runtimes/python315` by default:

```sh
uv run --directory examples/cloud_run_metrics/app python app.py generate cloud-run-source --python 3.15
```

OpenTofu 1.13 deploys it with the Application Default Credentials of
`gcloud auth application-default login`, to the project of the variable
`project`, which `-var project=NAME` or a `terraform.tfvars` of this directory,
which git ignores, gives:

```hcl
project = "myproject"
region  = "europe-central2"
```

```sh
tofu -chdir=examples/cloud_run_metrics init
tofu -chdir=examples/cloud_run_metrics apply
```

The output `url` is the URL of the service, which the test takes in
`TEST_CLOUD_RUN_METRICS_URL`, and `dashboard` the one of the dashboard:

```sh
TEST_CLOUD_RUN_METRICS_URL=$(tofu -chdir=examples/cloud_run_metrics output -raw url) \
  uv run python -m Pyjo.Prove -l t/examples/cloud_run_metrics.py
```

The Metrics explorer has the metrics too, with PromQL. A name of OpenTelemetry
has dots, so it goes in quotes inside the braces:

```promql
sum by (status) (rate({"shop.orders", job="pyjoyment-metrics"}[5m]))
```

An instance stops when no request comes for a while, and the next request
starts one. To keep the resources without any instance, scale the service to
zero, where it answers 503 until an `apply` without the variable:

```sh
tofu -chdir=examples/cloud_run_metrics apply -var enabled=false
```

The resources go away with the command below, which leaves the APIs of the
project enabled, and the metrics until their retention ends:

```sh
tofu -chdir=examples/cloud_run_metrics destroy
```

## CPU between the requests

An instance has its CPU only while it serves a request or a probe, unless
`cpu_always` is `true`, so an export between the requests waits for the next
probe, the one of `liveness_probe` of `service.tf`, each 30 seconds. Without
it, the metrics of a service with little traffic would wait for a request. The
last export comes when Cloud Run stops the instance, in the 10 seconds that it
gives it, which `PYJO_GRACEFUL_TIMEOUT` and `OTEL_EXPORTER_OTLP_TIMEOUT` of
`service.tf` share.

With `cpu_always`, the exports have the CPU whenever they come, and Cloud Run bills the instance
for all its life, not for its requests.

## Cost

Cloud Monitoring bills each sample that it takes, as the samples of
[Managed Service for Prometheus](https://cloud.google.com/stackdriver/pricing),
and has no free allotment for them. A counter or a gauge is a sample in each
export, and a histogram two, and one more for each of its buckets that is not
empty, for each set of its attributes and for each worker. What bounds them:

- `export_interval`, the seconds between two exports,
- `workers` and `max_instances`, as each worker sends metrics of its own,
- attributes of few values, as `status` of the orders, never the number of an
  order or of a customer.
