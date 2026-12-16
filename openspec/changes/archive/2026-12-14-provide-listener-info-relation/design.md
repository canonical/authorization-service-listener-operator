## Context

`authorization-service-operator` provides `authorization-service-public-info` (`interface: authorization_service_public_info`), whose `:9091` gRPC server serves `PermissionsService` and `ExternalAuthz`. The listener charm manages `/usr/bin/app listen`, whose `:9091` gRPC server serves `PermissionIngestionService/IngestPermissionUpdate`. Sharing `authorization_service_public_info` would allow Juju to integrate `tenant-service` with the server charm by mistake and fail RPCs with `Unimplemented`.

Additionally, callers authenticate with Hydra OAuth2 `client_credentials` tokens, so the interface contract defines `RequirerData(client_id)` for requirers to advertise their Hydra `client_id`.

## Goals / Non-Goals

**Goals:**
- Introduce a dedicated `authorization_service_listener_info` interface package at `interfaces/authorization_service_listener_info/`.
- Publish only `grpc_url` (`<app>.<model>.svc:9091`) on the provider side (no placeholder HTTP `service_url`).
- Define `RequirerData(client_id)` and requirer write/clear helpers so downstream requirers (`tenant-service-operator#111`) can land against a stable contract.
- Gate publishing on workload prerequisites (including `oauth` in `standalone` mode, never `sts-info`) and clear published URLs when a prerequisite relation (`authorization-service-info`, or `oauth` in `standalone` mode) breaks.

**Non-Goals:**
- Reading `client_id`s on the provider or implementing the known-client allowlist check in `canonical/authorization-service` (`cmd/listen.go`) before `canonical/authorization-service#176` defines the workload contract.
- Supporting cross-cluster requirers.

## Decisions

### 1. Dedicated `authorization_service_listener_info` Interface
- **Decision**: Create `interfaces/authorization_service_listener_info/` in `authorization-service-listener-operator` (matching `authorization-service-operator/interfaces/authorization_service_public_info/`).
- **Rationale**: Prevents Juju from accepting `juju integrate tenant-service authorization-service`, removes the unused `service_url` field, and defines `RequirerData(client_id)` for caller identification.

### 2. Single-Cluster Endpoint Format
- **Decision**: Publish `f"{self.app.name}.{self.model.name}.svc:{GRPC_PORT}"` (`GRPC_PORT = 9091`).
- **Rationale**: Omitting `.cluster.local` avoids assuming the default cluster domain. This applies to the single-cluster (staging) layout only; internal service-to-service traffic must remain cluster-internal rather than using a public ingress.

### 3. Publishing and Clearing Lifecycle
- **Decision**: Publish `grpc_url` at the end of `_on_holistic_handler` after `PebbleService.plan(...)`. Call `clear_relations_app_data()` only in `_on_info_relation_broken` and `_on_oauth_relation_broken` (in `standalone` mode), where `_pebble_service.stop()` is called.
- **Rationale**: `grpc_url` is the app's stable Kubernetes Service name, not unit-local state. Clearing it on transient early returns in `_on_holistic_handler` (e.g., container unavailability on the leader, `migrate status` exec errors, or `update_status`) would withdraw the Service address while other units may still be serving and cause requirers to fall back to `noop` mode.

## Risks / Trade-offs

- **[Risk] Known-client allowlist not yet enforced in workload** → Mitigation: `RequirerData(client_id)` is in place for requirers; provider-side reading and wiring to the workload env var will follow `canonical/authorization-service#176` and the matching `cmd/listen.go` change.
- **[Risk] Single-cluster DNS assumption** → Mitigation: Documented as single-cluster staging only; cross-cluster layouts will require an internal route or explicit endpoint override.
- **[Risk] In-cluster gRPC transport security** → Mitigation: Callers send OAuth2 bearer tokens over cluster-internal gRPC (`<app>.<model>.svc:9091`); the gRPC hop is plaintext in the single-cluster layout.
