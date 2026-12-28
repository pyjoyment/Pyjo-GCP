resource "google_project_service" "this" {
  for_each = toset([
    "apikeys.googleapis.com",
    "identitytoolkit.googleapis.com",
  ])

  service = each.value

  # Other resources of the project can need them
  disable_on_destroy = false
}

# Identity Platform of the project, which the API creates once and never deletes. It has no method to sign in of its
# own, so that nobody signs in after the tenant is destroyed
resource "google_identity_platform_config" "this" {
  # The API refuses a tenant without it, with INVALID_PROJECT_ID
  multi_tenant {
    allow_tenants = true
  }

  sign_in {
    email {
      enabled = false
    }

    # The provider reads a method that is off as this block, so that each plan would remove it without the block
    phone_number {
      enabled = false
    }
  }

  depends_on = [google_project_service.this]
}

# The users of the application, with an ID that the API makes
resource "google_identity_platform_tenant" "this" {
  display_name          = var.name
  allow_password_signup = true

  # The API key is public, so that anyone could make an account otherwise
  client {
    permissions {
      disabled_user_signup = true
    }
  }

  depends_on = [google_identity_platform_config.this]
}

# The API key of the application, for Identity Platform only
resource "google_apikeys_key" "this" {
  name         = var.name
  display_name = var.name

  restrictions {
    api_targets {
      service = "identitytoolkit.googleapis.com"
    }
  }

  depends_on = [google_project_service.this]
}
