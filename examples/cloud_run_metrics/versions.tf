terraform {
  required_version = "~> 1.13.0"

  # The provider is not locked, so that it is the newest of its versions. The deployment of source without a build is a
  # preview of Cloud Run, which only the beta provider has
  required_providers {
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 8.0"
    }
  }
}

# The Application Default Credentials, as "gcloud auth application-default login" makes them
provider "google-beta" {
  project = var.project
  region  = var.region

  default_labels = {
    name = var.name
  }
}
