## Why

Downstream charms (such as `tenant-service-operator` in standalone mode) need to discover the listener's gRPC ingestion endpoint (`PermissionIngestionService/IngestPermissionUpdate` on `:9091`) and advertise their Hydra OAuth2 `client_id` for caller verification without consuming `authorization-service-info` (which carries PostgreSQL credentials) or reusing `authorization_service_public_info` (which belongs to `authorization-service-operator` and serves different gRPC services).

## What Changes

- Add the `interfaces/authorization_service_listener_info/` Python package (`AuthorizationServiceListenerInfoProvider` and `AuthorizationServiceListenerInfoRequirer`) with `ProviderData(grpc_url)` and `RequirerData(client_id)`.
- Declare optional `provides.authorization-service-listener-info` (`interface: authorization_service_listener_info`) in `charmcraft.yaml` and `terraform/outputs.tf`.
- Publish `f"{self.app.name}.{self.model.name}.svc:{GRPC_PORT}"` in `AuthorizationServiceListenerCharm` once prerequisites (`authorization-service-info`, `oauth` in `standalone` mode, optional `kafka`, migrations, and TLS) and Pebble planning succeed, and clear published data when a prerequisite relation (`authorization-service-info`, or `oauth` in `standalone` mode) breaks.

## Capabilities

### New Capabilities
- `authorization-service-listener-info-integration`: Provides the `authorization-service-listener-info` relation endpoint, publishing the listener's cluster-local `grpc_url` and defining `RequirerData(client_id)` in the contract.

### Modified Capabilities
- None.

## Impact

- `interfaces/authorization_service_listener_info/` (new interface package)
- `pyproject.toml`, `uv.lock`, `charmcraft.yaml`, `terraform/outputs.tf`, `README.md`
- `src/constants.py`, `src/charm.py`
- `tests/unit/test_charm.py`, `tests/unit/test_listener_info.py`

## Non-goals

- Reading `client_id`s on the provider or wiring the workload's known-client allowlist env var in `cmd/listen.go` (tracked separately in `canonical/authorization-service#176`).
- Cross-cluster endpoint discovery (single-cluster staging layout only).
