# The metrics of the application next to those that Cloud Run has itself, whose page of the service shows only its own.
# The names of OpenTelemetry have dots, so PromQL takes them in quotes inside the braces
locals {
  charts = [
    {
      title = "Orders per second, by status"
      unit  = "1/s"
      query = "sum by (status) (rate({\"shop.orders\", job=\"${var.name}\"}[$${__interval}]))"
    },
    {
      title = "Duration of 95% of the requests, by route"
      unit  = "s"
      query = "histogram_quantile(0.95, sum by (le, \"http.route\") (rate({\"http.server.request.duration_bucket\", job=\"${var.name}\"}[$${__interval}])))"
    },
    {
      title = "Memory of the workers"
      unit  = "By"
      query = "sum by (instance) ({\"process.memory.usage\", job=\"${var.name}\"})"
    },
    {
      title = "Requests per second, of Cloud Run"
      unit  = "1/s"
      query = "sum by (response_code_class) (rate(run_googleapis_com:request_count{monitored_resource=\"cloud_run_revision\", service_name=\"${var.name}\"}[$${__interval}]))"
    },
  ]
}

resource "google_monitoring_dashboard" "this" {
  provider = google-beta

  dashboard_json = jsonencode({
    displayName = var.name
    mosaicLayout = {
      columns = 48
      tiles = [
        # Without a position of 0, which Cloud Monitoring does not keep, so that it would be a change of each plan
        for i, chart in local.charts : merge(
          { for name, value in { xPos = i % 2 * 24, yPos = floor(i / 2) * 16 } : name => value if value != 0 },
          {
            width  = 24
            height = 16
            widget = {
              title = chart.title
              xyChart = {
                dataSets = [{
                  plotType = "LINE"
                  timeSeriesQuery = {
                    prometheusQuery = chart.query
                    unitOverride    = chart.unit
                  }
                }]
              }
            }
          }
        )
      ]
    }
  })

  depends_on = [google_project_service.this]
}
