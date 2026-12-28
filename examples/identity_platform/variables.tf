variable "project" {
  description = "The ID of the project of Google Cloud, best one of its own, as Identity Platform cannot be removed from it"
  type        = string
}

variable "name" {
  description = "The name of the tenant and of the API key, of 4 to 20 letters, digits and hyphens"
  type        = string
  default     = "pyjoyment-login"

  # Only the API checks the name of a tenant, so that a wrong one would fail in the middle of an apply
  validation {
    condition     = can(regex("^[A-Za-z][A-Za-z0-9-]{3,19}$", var.name))
    error_message = "The name has 4 to 20 letters, digits and hyphens, and starts with a letter."
  }
}

variable "domains" {
  description = "The domains of the application, which a login with Google redirects back to"
  type        = list(string)
  default     = ["localhost"]
}

variable "google_client_id" {
  description = "The ID of the OAuth client of the login with Google, or null without it"
  type        = string
  default     = null
}

variable "google_client_secret" {
  description = "The secret of the OAuth client of the login with Google"
  type        = string
  default     = null
  sensitive   = true

  validation {
    condition     = (var.google_client_id == null) == (var.google_client_secret == null)
    error_message = "The login with Google needs both google_client_id and google_client_secret."
  }
}
