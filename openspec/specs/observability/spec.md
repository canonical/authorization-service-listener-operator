# observability Specification

## Purpose

This capability governs how the Authorization Service Listener integrates with the Canonical Observability Stack (COS) and Kubernetes compute resource management. It covers Prometheus metrics scraping, log forwarding to Loki, Grafana dashboard publishing, distributed tracing via Tempo, and Kubernetes resource patching.

## Requirements
### Requirement: Charm exposes Prometheus scraping metrics via metrics-endpoint relation
The charm SHALL provide a `metrics-endpoint` relation (interface: `prometheus_scrape`, requirer: `prometheus-k8s`) utilizing `MetricsRelationHandler` from `authorization-service-operator-shared`.

#### Scenario: Metrics handler configures Pebble environment
- **WHEN** `MetricsRelationHandler` is initialized and passed to `render_pebble_layer`
- **THEN** `METRICS_ENABLED=true`, `METRICS_PORT=9100`, and `METRICS_PATH=/metrics` are added to the Pebble environment

#### Scenario: Metrics relation is established
- **WHEN** the `metrics-endpoint` relation is joined
- **THEN** each unit publishes its scrape metadata to its unit databag, and the leader unit publishes `scrape_jobs` (port `9100`, path `/metrics`) and Prometheus alert rules from `src/prometheus_alert_rules/` to the application databag

---

### Requirement: Charm forwards logs to Loki via logging relation
The charm SHALL consume the `logging` relation endpoint (interface: `loki_push_api`, provider: `loki-k8s`) utilizing `LogForwarder` / Loki charm library.

#### Scenario: Loki relation is established
- **WHEN** the `logging` relation is joined and the Loki endpoint is available
- **THEN** each unit configures the workload to forward logs to the provided Loki push URL, and the leader unit publishes Loki alert rules from `src/loki_alert_rules/` to the application databag

#### Scenario: Loki relation is absent
- **WHEN** no `logging` relation is present
- **THEN** the charm continues to operate and logs are emitted locally only

---

### Requirement: Charm provides a Grafana dashboard via relation
The charm SHALL provide a `grafana-dashboard` relation endpoint (interface: `grafana_dashboard`, requirer: `grafana-k8s`) utilizing `GrafanaDashboardHandler` from the shared library.

#### Scenario: Grafana relation is established
- **WHEN** the `grafana-dashboard` relation is joined
- **THEN** `GrafanaDashboardHandler` automatically publishes the pre-configured JSON dashboards inside `src/grafana_dashboards` to the relation databag

---

### Requirement: Charm enables distributed tracing when the tracing relation is joined
The charm SHALL consume the `tracing` relation (interface: `tracing`, provider: `tempo-coordinator-k8s`) requesting the `otlp_grpc` protocol. `OTEL_SERVICE_NAME` SHALL always be set to `"authorization-service-listener"` in the Pebble environment. When the relation is joined and ready, `TELEMETRY_ENABLED` SHALL be set to `true` and `OTEL_EXPORTER_OTLP_ENDPOINT` SHALL be set from the `otlp_grpc` relation data; otherwise `TELEMETRY_ENABLED` defaults to `false`.

#### Scenario: Tracing relation is established
- **WHEN** the `tracing` relation is joined and the provider publishes an `otlp_grpc` endpoint
- **THEN** the charm sets `TELEMETRY_ENABLED=true`, `OTEL_EXPORTER_OTLP_ENDPOINT=<endpoint>`, and `OTEL_SERVICE_NAME="authorization-service-listener"` in the Pebble environment
- **AND** `_on_holistic_handler()` re-applies the Pebble layer with the updated env vars

#### Scenario: Tracing relation is joined but endpoint is not yet readable
- **WHEN** the `tracing` relation is joined but no `otlp_grpc` endpoint is readable (for example, before the provider publishes the `otlp_grpc` receiver, including on non-leader units which cannot read the local application databag)
- **THEN** `TELEMETRY_ENABLED=false`, `OTEL_SERVICE_NAME="authorization-service-listener"`, and `OTEL_EXPORTER_OTLP_ENDPOINT` is unset
- **AND** the Pebble layer still renders without error

#### Scenario: Tracing relation is absent
- **WHEN** no `tracing` relation is present
- **THEN** `TELEMETRY_ENABLED=false` (from `DEFAULT_CONTAINER_ENV`) and `OTEL_SERVICE_NAME="authorization-service-listener"`
- **AND** the unit does NOT enter `BlockedStatus`

---

### Requirement: Kubernetes Compute Resources Patching
The charm SHALL instantiate `KubernetesComputeResourcesPatch` to manage container CPU and memory requests/limits based on charm configuration.
- The charm SHALL observe `resources_patch.on.patch_failed` and include `self.resources_patch.get_status()` in `_on_collect_status`.

#### Scenario: Compute resource patch fails
- **WHEN** resource limits cannot be applied by K8s
- **THEN** `_on_collect_status` reflects the non-active patch status

