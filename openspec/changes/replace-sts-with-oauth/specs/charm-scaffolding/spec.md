# Spec Delta

## MODIFIED Requirements

### Requirement: Juju Relation Endpoints Definition
The `charmcraft.yaml` file SHALL explicitly define all integration relation endpoints:

#### Notes
| Endpoint | Role | Interface | Optional | Description |
|---|---|---|---|---|
| `authorization-service-info` | requires | `authorization_service_info` | `false` | Server relation providing DB credentials & migration status |
| `oauth` | requires | `oauth` | `false` | OAuth2/OIDC provider relation supplying `jwks_endpoint` for standalone gRPC JWT verification |
| `kafka` | requires | `kafka_client` | `true` | Apache Kafka relation reserved for future `platform` ingestion mode |
| `receive-ca-cert` | requires | `certificate_transfer` | `true` | Receives trusted CA certificates for verifying HTTPS JWKS endpoints with private CAs |
| `metrics-endpoint` | provides | `prometheus_scrape` | `true` | Exposes metrics to Prometheus scrape targets |
| `grafana-dashboard` | provides | `grafana_dashboard` | `true` | Delivers Grafana JSON dashboards |
| `logging` | requires | `loki_push_api` | `true` | Forwards workload logs to Loki |
| `tracing` | requires | `tracing` | `true` | Exports distributed traces to Tempo via OTLP |

#### Scenario: Metadata defines relations
- **WHEN** Juju inspects the charm's compiled metadata
- **THEN** it registers `authorization-service-info` and `oauth` as required relations, and `kafka`, `receive-ca-cert`, `logging`, `tracing`, `metrics-endpoint`, and `grafana-dashboard` as optional endpoints
