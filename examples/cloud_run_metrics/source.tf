# The archive of "generate cloud-run-source" in the directory of the application, in a bucket of its own. Its name has
# the hash of the archive, which is the same for the same files, so that a new build changes only what has changed
locals {
  archive = "${path.module}/app/dist/source.tar.gz"
}

resource "google_project_service" "this" {
  provider = google-beta
  for_each = toset([
    "monitoring.googleapis.com",
    "run.googleapis.com",
    "storage.googleapis.com",
    "telemetry.googleapis.com",
  ])

  service = each.value

  # Other resources of the project can need them
  disable_on_destroy = false
}

resource "google_storage_bucket" "source" {
  provider = google-beta

  # The names of the buckets are the same for all projects
  name                        = "${var.project}-${var.name}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true

  depends_on = [google_project_service.this]
}

resource "google_storage_bucket_object" "source" {
  provider = google-beta

  name         = "source-${substr(filesha256(local.archive), 0, 12)}.tar.gz"
  bucket       = google_storage_bucket.source.name
  source       = local.archive
  content_type = "application/gzip"
}
