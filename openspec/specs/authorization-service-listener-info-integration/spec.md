# authorization-service-listener-info-integration Specification

## Purpose

Governs the `authorization-service-listener-info` provider relation on `authorization-service-listener-operator`, advertising its cluster-local gRPC endpoint (`9091`) to standalone publishers and defining the `RequirerData(client_id)` contract for requirers.

## Requirements

### Requirement: Authorization Service Listener Info Relation Provider
The Listener charm SHALL declare an optional `authorization-service-listener-info` provides endpoint (`interface: authorization_service_listener_info`) in `charmcraft.yaml` and Terraform outputs, publish `grpc_url` once workload prerequisites and Pebble planning succeed, and clear it when a prerequisite relation (`authorization-service-info`, or `oauth` in `standalone` mode) breaks.

#### Scenario: Leader unit publishes cluster-local grpc_url when workload is ready
- **WHEN** an `authorization-service-listener-info` relation exists on the leader unit and all prerequisites (`authorization-service-info`, `oauth` in `standalone` mode, `kafka` if present, migrations, and TLS) are satisfied
- **THEN** the Listener charm SHALL publish `grpc_url` as `<app>.<model>.svc:9091` into the relation application databag

#### Scenario: Listener info is not published before prerequisites are ready
- **WHEN** reconciliation runs while configuration is invalid, the container is unavailable, `authorization-service-info`, `oauth` (in `standalone` mode), `kafka` (if present), or migrations are unready, or TLS synchronization fails
- **THEN** the Listener charm SHALL NOT publish `grpc_url`

#### Scenario: Published grpc_url is cleared when a prerequisite relation breaks
- **WHEN** `authorization-service-info` or `oauth` (in `standalone` mode) breaks on the leader unit
- **THEN** the Listener charm SHALL clear `grpc_url` from all active `authorization-service-listener-info` application databags and stop the workload

#### Scenario: Non-leader unit does not modify the relation databag
- **WHEN** reconciliation or relation-broken handling runs on a non-leader unit
- **THEN** the unit SHALL NOT write to or clear the `authorization-service-listener-info` application databag

### Requirement: Listener Info Interface Contract
The `authorization_service_listener_info` package SHALL validate `ProviderData(grpc_url)` (non-empty string) and `RequirerData(client_id)` (non-empty string), and expose provider/requirer helpers and lifecycle events.

#### Scenario: Provider emits ready on relation creation
- **WHEN** a `relation_created` event fires on `AuthorizationServiceListenerInfoProvider`
- **THEN** the provider SHALL emit `ready`

#### Scenario: Requirer emits changed when valid grpc_url is present
- **WHEN** a `relation_changed` event fires on `AuthorizationServiceListenerInfoRequirer` and the provider databag contains a non-empty `grpc_url`
- **THEN** `is_ready()` SHALL return `True`, `get_grpc_url()` SHALL return the `grpc_url`, and the requirer SHALL emit `authorization_service_listener_info_changed`

#### Scenario: Requirer emits removed when provider data is cleared, invalid, or relation breaks
- **WHEN** a `relation_changed` event fires with an empty or invalid provider databag, or `relation_broken` fires on `AuthorizationServiceListenerInfoRequirer`
- **THEN** `is_ready()` SHALL return `False`, `get_grpc_url()` SHALL return `None`, and the requirer SHALL emit `authorization_service_listener_info_removed`
