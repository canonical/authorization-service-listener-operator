# Charmed Authorization Service Listener Operator

A Juju Charmed Operator for the Canonical Authorization Service Listener on Kubernetes.

## Description

The Authorization Service Listener manages permission-update event ingestion and state synchronization in PostgreSQL for the Charmed Authorization Service.

The charm currently operates in **`standalone` mode** (`ingestion_mode=standalone`), running the listener workload (`/usr/bin/app listen`) with:
- A gRPC ingestion server (`GRPC_PORT=9091`) exposing `PermissionIngestionService/IngestPermissionUpdate`, authenticated via Bearer JWTs verified against the OAuth2/OIDC provider's JWKS endpoint (`EXTAUTHZ_JWK_SET_URL`).
- An HTTP health check server (`HTTP_PORT=8070`, `GET /healthz`) and Prometheus metrics endpoint (`METRICS_PORT=9100`, `GET /metrics`).
- Direct state persistence to the shared PostgreSQL database (without requiring OpenFGA or a Kafka broker).

> **Note**: Support for additional ingestion modes (such as `platform` mode backed by Kafka) is planned for future iterations via the `ingestion_mode` configuration option.

This charm does not connect to PostgreSQL directly; instead, it receives database connection credentials and schema migration status from the `authorization-service-operator` (server charm) via the `authorization-service-info` relation.

## Usage

### Prerequisites

- A Kubernetes cluster with Juju bootstrapped.
- Deployed instances of:
  - `postgresql-k8s`
  - `openfga-k8s`
  - An OAuth2/OIDC provider implementing the `oauth` interface (e.g. `hydra` with `jwt_access_tokens=true` — its default — or `authentik-server`)
  - `authorization-service` (the server charm)

> **Note on HTTPS JWKS with private CAs**: When the `oauth` provider's `jwks_endpoint` uses an internal or self-signed CA, integrate `authorization-service-listener:receive-ca-cert` with the CA provider (e.g. `self-signed-certificates:send-ca-cert`) so the listener container trusts the CA bundle.

### Deployment

Deploy the listener charm and integrate it with the Authorization Service server and OAuth2 provider:

```bash
# Deploy the listener charm
juju deploy authorization-service-listener --trust

# Integrate with the Authorization Service server (provides DB credentials & migration state)
juju integrate authorization-service-listener:authorization-service-info authorization-service:authorization-service-info

# Integrate with an OAuth2 provider such as Hydra (provides JWKS endpoint for standalone gRPC ingestion)
juju integrate authorization-service-listener:oauth hydra:oauth

# Optional: if the OAuth2 provider uses a private/self-signed CA
juju integrate authorization-service-listener:receive-ca-cert self-signed-certificates:send-ca-cert
```

### Configuration

| Option | Type | Default | Description |
|---|---|---|---|
| `ingestion_mode` | `string` | `standalone` | Permission-update ingestion mode for the listener workload (`standalone`). |
| `log_level` | `string` | `info` | Log verbosity (`debug`, `info`, `warn`, `error`). |
| `dev` | `boolean` | `false` | Enable development mode. |
| `http_proxy` | `string` | — | HTTP proxy URL (`HTTP_PROXY`). |
| `https_proxy` | `string` | — | HTTPS proxy URL (`HTTPS_PROXY`). |
| `no_proxy` | `string` | — | Comma-separated list of domains excluded from proxying (`NO_PROXY`). |
| `cpu` | `string` | — | Kubernetes CPU limit (e.g. `"500m"`). |
| `memory` | `string` | — | Kubernetes memory limit (e.g. `"512Mi"`). |

## Integrations (Relations)

### Required Relations

- **`authorization-service-info`** (`authorization_service_info`): Receives PostgreSQL connection details (including Juju secret credentials) and verifies that database migrations have been executed by the server charm.
- **`oauth`** (`oauth`): Receives the OAuth2/OIDC provider's JWKS URL (`EXTAUTHZ_JWK_SET_URL`) required in `standalone` ingestion mode. Requires the provider to issue JWT access tokens (e.g. `jwt_access_tokens=true` on `hydra`).

### Optional Relations

- **`receive-ca-cert`** (`certificate_transfer`): Receives trusted CA certificates (e.g. from `self-signed-certificates`) and writes `/etc/ssl/certs/charm-receive-ca.pem` in the listener container so HTTPS JWKS verification succeeds with private CAs.
- **`authorization-service-listener-info`** (`authorization_service_listener_info`): Advertises the listener's cluster-local gRPC endpoint (`<app>.<model>.svc:9091`) to standalone publisher charms (e.g. `tenant-service`) and defines the `RequirerData(client_id)` contract.
- **`kafka`** (`kafka_client`): Reserved for future `platform` ingestion mode support. Not required in `standalone` mode.
- **`metrics-endpoint`** (`prometheus_scrape`): Exposes Prometheus metrics on port `9100` (`/metrics`).
- **`grafana-dashboard`** (`grafana_dashboard`): Provides pre-configured Grafana dashboards to COS.
- **`logging`** (`loki_push_api`): Forwards container logs to Loki.
- **`tracing`** (`tracing`): Sends OpenTelemetry traces to Tempo (`otlp_grpc`).

## Development

Run linters and unit tests using `tox`:

```bash
tox -e lint
tox -e unit
```

## License

This software is licensed under the [Apache License 2.0](LICENSE).
