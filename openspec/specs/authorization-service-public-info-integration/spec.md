# authorization-service-public-info-integration Specification

## Purpose
Governs the `authorization-service-public-info` provider relation on `authorization-service-listener-operator`, advertising its cluster-local HTTP (`8070`) and gRPC (`9091`) endpoints to related applications once the listener workload is planned.

## Requirements
### Requirement: Authorization Service Public Info Relation Provider in Listener Charm
The Listener charm SHALL declare an optional `authorization-service-public-info` provides endpoint (`interface: authorization_service_public_info`) in `charmcraft.yaml` and Terraform outputs, and publish `service_url` and `grpc_url` via `AuthorizationServicePublicInfoProvider` once workload prerequisites and Pebble planning succeed. Published URLs are retained across transient prerequisite drops until updated or the relation is removed.

#### Scenario: Leader unit publishes cluster-local service_url and grpc_url when workload is ready
- **WHEN** an `authorization-service-public-info` relation is established on the leader unit and all workload prerequisites are satisfied
- **THEN** the Listener charm SHALL publish `grpc_url` as `f"{self.app.name}.{self.model.name}.svc.cluster.local:{GRPC_PORT}"` (`GRPC_PORT = 9091`) and `service_url` as `f"http://{self.app.name}.{self.model.name}.svc.cluster.local:{HTTP_PORT}"` (`HTTP_PORT = 8070`) into the `authorization-service-public-info` application relation databag

#### Scenario: Public info is not published before workload prerequisites are ready
- **WHEN** `_on_holistic_handler` runs while the container is not connected or `authorization-service-info`, database, `sts-info`, or migration prerequisites are not yet ready
- **THEN** the Listener charm SHALL NOT write `service_url` or `grpc_url` to the `authorization-service-public-info` relation databag

#### Scenario: Public info is published once prerequisites become ready on an existing relation
- **WHEN** an `authorization-service-public-info` relation already exists with an empty databag because prerequisites were previously unready, and the missing prerequisites (`authorization-service-info` and `sts-info`) subsequently become ready
- **THEN** `_on_holistic_handler` SHALL plan the Pebble layer and publish `service_url` and `grpc_url` into the `authorization-service-public-info` application relation databag

#### Scenario: Provider ready event triggers holistic reconciliation
- **WHEN** a requirer charm creates the `authorization-service-public-info` relation
- **THEN** `AuthorizationServicePublicInfoProvider` emits `on.ready`, triggering `_on_holistic_handler` on the Listener charm to evaluate readiness and publish `service_url` and `grpc_url`

#### Scenario: Non-leader unit does not write to relation databag
- **WHEN** `_on_holistic_handler` runs on a non-leader unit with an active `authorization-service-public-info` relation
- **THEN** the unit SHALL NOT write to the `authorization-service-public-info` application relation databag

