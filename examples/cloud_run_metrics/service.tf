# The identity of the application, whose roles only write metrics, in the place of the default one of Compute Engine,
# which can have the role of an editor of the project
resource "google_service_account" "this" {
  provider = google-beta

  account_id   = var.name
  display_name = "Cloud Run service ${var.name}"
}

resource "google_project_iam_member" "this" {
  provider = google-beta
  for_each = toset(["roles/serviceusage.serviceUsageConsumer", "roles/telemetry.metricsWriter"])

  project = var.project
  role    = each.value
  member  = google_service_account.this.member
}

resource "google_cloud_run_v2_service" "this" {
  provider = google-beta

  name                 = var.name
  location             = var.region
  deletion_protection  = false
  invoker_iam_disabled = var.public

  # Cloud Run keeps no maximum with the manual scaling, so a plan would set it again each time
  scaling {
    scaling_mode          = var.enabled ? "AUTOMATIC" : "MANUAL"
    manual_instance_count = var.enabled ? null : 0
    max_instance_count    = var.enabled ? var.max_instances : null
  }

  template {
    service_account = google_service_account.this.email

    # The most time of a request, also of a stream of events and of a WebSocket
    timeout = "300s"

    containers {
      # No image of the service, but the source on the base image, whose security updates Cloud Run applies itself
      image          = "scratch"
      base_image_uri = "${var.region}-docker.pkg.dev/serverless-runtimes/${var.base_image}"
      command        = ["python"]
      args           = ["app.py", "prefork"]

      source_code {
        cloud_storage_source {
          bucket     = google_storage_bucket.source.name
          object     = google_storage_bucket_object.source.name
          generation = google_storage_bucket_object.source.generation
        }
      }

      # The port that PORT gives the server
      ports {
        container_port = 8080
      }

      env {
        name  = "PYJO_MODE"
        value = "production"
      }

      # The scheme and the address of the client are those of the headers of the proxy of Cloud Run
      env {
        name  = "PYJO_REVERSE_PROXY"
        value = "1"
      }

      # Lines of JSON, whose severity and fields Cloud Logging reads
      env {
        name  = "PYJO_LOG_FORMAT"
        value = "json"
      }

      env {
        name  = "PYJO_WORKERS"
        value = var.workers
      }

      # The graceful stop and the last export after it, in the 10 seconds that Cloud Run gives an instance to stop
      env {
        name  = "PYJO_GRACEFUL_TIMEOUT"
        value = "4"
      }

      env {
        name  = "OTEL_EXPORTER_OTLP_TIMEOUT"
        value = "4000"
      }

      env {
        name  = "OTEL_EXPORTER_OTLP_ENDPOINT"
        value = "https://telemetry.googleapis.com"
      }

      env {
        name  = "OTEL_METRIC_EXPORT_INTERVAL"
        value = var.export_interval * 1000
      }

      # The label "job" of the metrics
      env {
        name  = "OTEL_SERVICE_NAME"
        value = var.name
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle          = !var.cpu_always
        startup_cpu_boost = true
      }

      # No request comes to the instance before the application is ready
      startup_probe {
        period_seconds    = 1
        timeout_seconds   = 1
        failure_threshold = 30

        http_get {
          path = "/health/ready"
        }
      }

      # A new instance replaces one whose application does not answer
      liveness_probe {
        period_seconds    = 30
        timeout_seconds   = 5
        failure_threshold = 3

        http_get {
          path = "/health/live"
        }
      }
    }
  }

  depends_on = [google_project_iam_member.this, google_project_service.this]
}
