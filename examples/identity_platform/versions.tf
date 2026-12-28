terraform {
  required_version = "~> 1.13.0"

  # The provider is not locked, so that it is the newest of its versions
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.0"
    }
  }
}

# The Application Default Credentials, as "gcloud auth application-default login" makes them. The APIs of Identity
# Platform and of the API keys need a project for their quota, which the credentials of a user do not have themselves
provider "google" {
  project               = var.project
  billing_project       = var.project
  user_project_override = true
}
