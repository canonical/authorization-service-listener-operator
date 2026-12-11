## Context

In the Authorization Service architecture, the `PermissionIngestionService/IngestPermissionUpdate` gRPC service is registered in `cmd/listen.go` (`/usr/bin/app listen`, managed by `authorization-service-listener-operator` on `GRPC_PORT = 9091`), while `cmd/serve.go` (`/usr/bin/app serve`, managed by `authorization-service-operator`) serves `PermissionsService` and `ExternalAuthz`. The listener also runs an HTTP health check server on `HTTP_PORT = 8070` (`GET /healthz`) and opens both ports (`8070` and `9091`) on the unit in `_on_pebble_ready`.

Downstream services such as `tenant-service` ([canonical/tenant-service-operator#111](https://github.com/canonical/tenant-service-operator/pull/111)) need to discover the listener's gRPC endpoint (`host:port`) to publish permission updates in `standalone` mode without consuming `authorization-service-info` (which carries sensitive PostgreSQL credentials). `authorization-service-operator` defines the `authorization_service_public_info` interface library at `interfaces/authorization_service_public_info` and provides `authorization-service-public-info` for its own `serve` endpoints. Reusing `AuthorizationServicePublicInfoProvider` in `authorization-service-listener-operator` allows the listener charm to advertise its own HTTP and gRPC endpoints over the same interface.

## Goals / Non-Goals

**Goals:**
- Depend on `authorization-service-public-info` from `canonical/authorization-service-operator` (`#subdirectory=interfaces/authorization_service_public_info`) in `pyproject.toml`.
- Declare `authorization-service-public-info` (`interface: authorization_service_public_info`, `optional: true`) under `provides` in `charmcraft.yaml` and `terraform/outputs.tf`.
- Instantiate `AuthorizationServicePublicInfoProvider` in `AuthorizationServiceListenerCharm` (`src/charm.py`), observe `self.authz_public_info_provider.on.ready` via `_on_holistic_handler`, and publish `service_url` and `grpc_url` to all active `authorization-service-public-info` relation databags once the listener Pebble layer is planned.
- Compute `grpc_url` as `f"{self.app.name}.{self.model.name}.svc.cluster.local:{GRPC_PORT}"` (`GRPC_PORT = 9091`, bare `host:port`) and `service_url` as `f"http://{self.app.name}.{self.model.name}.svc.cluster.local:{HTTP_PORT}"` (`HTTP_PORT = 8070`).

**Non-Goals:**
- Modifying the `authorization_service_public_info` library interface or removing the `authorization-service-public-info` provider from `authorization-service-operator`.
- Clearing published URLs from the relation databag when prerequisites are broken (which would require a library change in `authorization_service_public_info`).
- Switching the listener's gRPC token verification from `sts-info` to Hydra `client_credentials` tokens in this PR (tracked in [canonical/authorization-service-listener-operator#9](https://github.com/canonical/authorization-service-listener-operator/issues/9)).
- Adding new charm configuration options or container environment variables.

## Decisions

### 1. Reusing `authorization-service-public-info` from `authorization-service-operator`
- **Decision**: Add `authorization-service-public-info @ git+https://github.com/canonical/authorization-service-operator@6347ee5ef43c2a61a59121fdf18875739bb586da#subdirectory=interfaces/authorization_service_public_info` to `dependencies` in `pyproject.toml`.
- **Rationale**: Reuses the `AuthorizationServicePublicInfoProvider` and `ProviderData` schema (`service_url` and scheme-free `host:port` `grpc_url`) from `authorization-service-operator` (and consumed in `canonical/tenant-service-operator#111`) without introducing a second interface library.
- **Note on shared interface semantics**: Although both `authorization-service-operator` and `authorization-service-listener-operator` provide `interface: authorization_service_public_info` and publish `<app>.<model>.svc.cluster.local:9091`, their gRPC servers expose different RPC services (`PermissionsService`/`ExternalAuthz` on the server charm vs `PermissionIngestionService` on the listener charm). `ProviderData` does not distinguish which component is publishing, so operators must relate `tenant-service` specifically to `authorization-service-listener:authorization-service-public-info`.

### 2. Endpoint Resolution (`_service_url` and `_grpc_url`) and In-Cluster Assumption
- **Decision**: Define properties on `AuthorizationServiceListenerCharm` in `src/charm.py`:
  - `_grpc_url`: `f"{self.app.name}.{self.model.name}.svc.cluster.local:{GRPC_PORT}"` (`GRPC_PORT = 9091`, bare `host:port`).
  - `_service_url`: `f"http://{self.app.name}.{self.model.name}.svc.cluster.local:{HTTP_PORT}"` (`HTTP_PORT = 8070`).
- **Rationale**: Unlike the server charm, the listener charm does not integrate with an external Istio ingress route because its HTTP (`8070`) and gRPC (`9091`) servers are accessed only in-cluster. Publishing the cluster-local HTTP URL as `service_url` and the bare `host:port` address as `grpc_url` satisfies `ProviderData` validation while giving `tenant-service` the `host:port` dial target required for `AUTHORIZATION_SERVICE_GRPC_ADDRESS`. This assumes requirers run in the same Kubernetes cluster with the default `.cluster.local` domain (matching the server charm's `grpc_url`).

### 3. Publishing Lifecycle in `_on_holistic_handler` and Databag Retention
- **Decision**:
  - Observe `self.authz_public_info_provider.on.ready` -> `self._on_holistic_handler`.
  - Add a leader-only `_publish_public_info()` helper method on `AuthorizationServiceListenerCharm` that calls `self.authz_public_info_provider.update_relations_app_data(service_url=self._service_url, grpc_url=self._grpc_url)`.
  - Call `self._publish_public_info()` at the end of `_on_holistic_handler`, right after `self._pebble_service.plan(self._pebble_layer)`.
- **Rationale**: Placing `_publish_public_info()` after all prerequisite checks (`container_connectivity`, `authorization-service-info`, database readiness, `sts-info` readiness, optional `kafka` readiness, and migration checks) and `self._pebble_service.plan(self._pebble_layer)` ensures requirers do not receive the listener's gRPC address before all charm prerequisite checks and Pebble service planning have succeeded (note that `plan()` starts the Pebble service without waiting for `/healthz`). Once published, `service_url` and `grpc_url` are retained in the relation databag across transient prerequisite drops (such as `_on_info_relation_broken` or `_on_sts_relation_broken` stopping the Pebble service) until updated or the relation is removed, as `AuthorizationServicePublicInfoProvider` does not provide a method to clear databag entries.

## Risks / Trade-offs

- **[Risk] Shared `authorization_service_public_info` interface between server and listener charms** → Mitigation: Because both charms provide `authorization_service_public_info` with different gRPC services (`serve` vs `listen`), integrating `tenant-service` (`limit: 1`) with `authorization-service` by mistake is accepted by Juju and causes `IngestPermissionUpdate` calls to fail with `Unimplemented` while both charms report `ActiveStatus`. Deployment documentation and Terraform modules must explicitly target `authorization-service-listener:authorization-service-public-info`.
- **[Risk] Published URLs are retained when listener prerequisites break** → Mitigation: Known limitation shared with `authorization-service-operator`. When `authorization-service-info` or `sts-info` is broken, `_on_info_relation_broken` / `_on_sts_relation_broken` stops the listener Pebble service, but `service_url` and `grpc_url` remain in the `authorization-service-public-info` databag, so requirers will continue attempting to dial the stopped listener until prerequisites recover or the relation is removed.
- **[Risk] In-cluster Kubernetes DNS (`*.svc.cluster.local`) does not reach cross-cluster requirers** → Mitigation: Stated assumption that requirers run in the same Kubernetes cluster with the default `.cluster.local` domain (matching the server charm's `grpc_url`). Supporting cross-cluster requirers over cross-model relations will require an ingress/route integration or configurable endpoint override.
- **[Risk] Token verification mismatch on the ingestion endpoint (`sts-info` vs Hydra `client_credentials`)** → Mitigation: The listener currently gates on `sts-info` and verifies gRPC bearer tokens against the STS JWKS (`EXTAUTHZ_JWK_SET_URL` at `cmd/listen.go:119`), whereas `tenant-service` (`canonical/tenant-service-operator#111`) sends Hydra `client_credentials` tokens. Updating the listener to accept Hydra tokens is tracked in [canonical/authorization-service-listener-operator#9](https://github.com/canonical/authorization-service-listener-operator/issues/9); the `sts-info` gate here reflects only the current implementation.
- **[Risk] Requirer joins `authorization-service-public-info` before listener prerequisites (`authorization-service-info` or `sts-info`) are ready** → Mitigation: `_on_holistic_handler` returns early before `_publish_public_info()`, leaving the databag empty so the requirer waits; once prerequisites become ready, their relation events trigger `_on_holistic_handler`, which plans Pebble and publishes the URLs.
