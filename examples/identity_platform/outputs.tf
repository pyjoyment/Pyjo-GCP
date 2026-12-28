output "project" {
  description = "The ID of the project, for IDENTITY_PLATFORM_PROJECT"
  value       = var.project
}

output "tenant" {
  description = "The ID of the tenant, for IDENTITY_PLATFORM_TENANT"
  value       = google_identity_platform_tenant.this.name
}

output "api_key" {
  description = "The API key, for IDENTITY_PLATFORM_API_KEY"
  value       = google_apikeys_key.this.key_string
  sensitive   = true
}

output "google" {
  description = "1 with the login with Google, for IDENTITY_PLATFORM_GOOGLE, or empty without it"
  value       = var.google_client_id == null ? "" : "1"
}
