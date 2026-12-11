path "secret/data/backend" {
  capabilities = ["read"]
}

path "secret/data/postgres" {
  capabilities = ["read"]
}

path "secret/data/nginx" {
  capabilities = ["read"]
}

path "secret/data/grafana" {
  capabilities = ["read"]
}

path "secret/data/elk/*" {
  capabilities = ["read"]
}
