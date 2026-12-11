## Why

In `standalone` mode, downstream Identity Platform services (such as `tenant-service` in [canonical/tenant-service-operator#111](https://github.com/canonical/tenant-service-operator/pull/111)) publish permission updates directly to the Authorization Service Listener over gRPC (`PermissionIngestionService/IngestPermissionUpdate` registered in `cmd/listen.go` on port `9091`). Because the existing `authorization-service-info` relation is an internal relation that carries sensitive PostgreSQL credentials intended only for Authorization Service subcomponents, `authorization-service-listener-operator` needs to provide the non-sensitive `authorization-service-public-info` relation (`interface: authorization_service_public_info`) using `AuthorizationServicePublicInfoProvider` from `authorization-service-public-info` (`authorization-service-operator`).

## What Changes

- Add `authorization-service-public-info` (`git+https://github.com/canonical/authorization-service-operator@6347ee5ef43c2a61a59121fdf18875739bb586da#subdirectory=interfaces/authorization_service_public_info`) to `pyproject.toml` and `uv.lock`.
- Declare `authorization-service-public-info` (`interface: authorization_service_public_info`, `optional: true`) under `provides` in `charmcraft.yaml` and expose it in `terraform/outputs.tf`.
- Add `AUTHORIZATION_SERVICE_PUBLIC_INFO_INTEGRATION_NAME = "authorization-service-public-info"` in `src/constants.py` and import `GRPC_PORT` and `HTTP_PORT` from `authorization_service_operator_shared.constants` in `src/charm.py`.
- Instantiate `AuthorizationServicePublicInfoProvider` in `src/charm.py`, observe `self.authz_public_info_provider.on.ready` -> `self._on_holistic_handler`, and publish `service_url` (`f"http://{self.app.name}.{self.model.name}.svc.cluster.local:{HTTP_PORT}"`) and `grpc_url` (`f"{self.app.name}.{self.model.name}.svc.cluster.local:{GRPC_PORT}"`) from the leader unit after Pebble planning succeeds in `_on_holistic_handler`.
- Add Scenario unit tests in `tests/unit/conftest.py` and `tests/unit/test_charm.py` verifying public endpoint publication when ready, delayed publication when prerequisites become ready after the relation is created, gating when prerequisites are unready, and leader-only writes.

## Capabilities

### New Capabilities
- `authorization-service-public-info-integration`: Provider implementation for the `authorization-service-public-info` relation in `authorization-service-listener-operator` advertising cluster-local HTTP (`service_url`) and gRPC (`grpc_url`) endpoints to related applications once the listener workload is planned.

### Modified Capabilities
- `charm-scaffolding`: Add `authorization-service-public-info` package dependency in `pyproject.toml` and `authorization-service-public-info` provides endpoint in `charmcraft.yaml` and `terraform/outputs.tf`.

## Impact

- **Metadata, dependencies & Terraform**: `charmcraft.yaml`, `pyproject.toml`, `uv.lock`, `terraform/outputs.tf`.
- **Charm code**: `src/constants.py`, `src/charm.py`.
- **Tests**: `tests/unit/conftest.py`, `tests/unit/test_charm.py`.
- **OpenSpec configuration**: `openspec/config.yaml`.
