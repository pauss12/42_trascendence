pid_file = "/tmp/vault-agent.pid"

template_config {
  static_secret_render_interval = "15s"
}

vault {
  address = "https://vault:8200"
  ca_cert = "/vault/tls/ca.crt"
}

auto_auth {
  method "approle" {
    mount_path = "auth/approle"
    config = {
      role_id_file_path                   = "/vault/agent-auth/role_id"
      secret_id_file_path                 = "/vault/agent-auth/secret_id"
      remove_secret_id_file_after_reading = false
    }
  }

  sink "file" {
    config = {
      path = "/tmp/vault-agent-token"
      mode = 0600
    }
  }
}

template {
  source      = "/vault/templates/backend_django_secret_key.ctmpl"
  destination = "/run/out/backend/django_secret_key"
  perms       = "0444"
}

template {
  source      = "/vault/templates/backend_google_client_secret.ctmpl"
  destination = "/run/out/backend/google_client_secret"
  perms       = "0444"
}

template {
  source      = "/vault/templates/backend_email_host_password.ctmpl"
  destination = "/run/out/backend/email_host_password"
  perms       = "0444"
}

template {
  source      = "/vault/templates/postgres_password.ctmpl"
  destination = "/run/out/backend/postgres_password"
  perms       = "0444"
}

template {
  source      = "/vault/templates/postgres_password.ctmpl"
  destination = "/run/out/db/postgres_password"
  perms       = "0444"
}

template {
  source      = "/vault/templates/nginx_prometheus_user.ctmpl"
  destination = "/run/out/nginx/prometheus_user"
  perms       = "0444"
}

template {
  source      = "/vault/templates/nginx_prometheus_password.ctmpl"
  destination = "/run/out/nginx/prometheus_password"
  perms       = "0444"
}

template {
  source      = "/vault/templates/grafana_admin_user.ctmpl"
  destination = "/run/out/grafana/admin_user"
  perms       = "0444"
}

template {
  source      = "/vault/templates/grafana_admin_password.ctmpl"
  destination = "/run/out/grafana/admin_password"
  perms       = "0444"
}

template {
  source      = "/vault/templates/elk_elastic_password.ctmpl"
  destination = "/run/out/elk/elastic_password"
  perms       = "0444"
}

template {
  source      = "/vault/templates/elk_logstash_password.ctmpl"
  destination = "/run/out/elk/logstash_password"
  perms       = "0444"
}

template {
  source      = "/vault/templates/elk_kibana_system_password.ctmpl"
  destination = "/run/out/elk/kibana_system_password"
  perms       = "0444"
}
