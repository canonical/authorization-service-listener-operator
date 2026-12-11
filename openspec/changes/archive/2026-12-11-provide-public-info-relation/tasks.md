## 1. Dependencies, Metadata, Terraform, and Constants

- [x] 1.1 Add `authorization-service-public-info` (`git+https://github.com/canonical/authorization-service-operator@6347ee5ef43c2a61a59121fdf18875739bb586da#subdirectory=interfaces/authorization_service_public_info`) to `pyproject.toml` and update `uv.lock`.
- [x] 1.2 In `charmcraft.yaml` and `terraform/outputs.tf`, add `authorization-service-public-info` (`interface: authorization_service_public_info`, `optional: true`) under `provides`.
- [x] 1.3 In `src/constants.py`, add `AUTHORIZATION_SERVICE_PUBLIC_INFO_INTEGRATION_NAME = "authorization-service-public-info"`, and import `GRPC_PORT` and `HTTP_PORT` from `authorization_service_operator_shared.constants` in `src/charm.py`.

## 2. Charm Implementation

- [x] 2.1 In `src/charm.py`, instantiate `AuthorizationServicePublicInfoProvider` from `authorization_service_public_info` on `AUTHORIZATION_SERVICE_PUBLIC_INFO_INTEGRATION_NAME` and observe `self.authz_public_info_provider.on.ready` to trigger `self._on_holistic_handler`.
- [x] 2.2 In `src/charm.py`, add `_grpc_url` (`f"{self.app.name}.{self.model.name}.svc.cluster.local:{GRPC_PORT}"`), `_service_url` (`f"http://{self.app.name}.{self.model.name}.svc.cluster.local:{HTTP_PORT}"`), and `_publish_public_info()` called in `_on_holistic_handler` after workload prerequisites and Pebble planning succeed.

## 3. Unit Tests, Verification, and Archive

- [x] 3.1 In `tests/unit/conftest.py` and `tests/unit/test_charm.py`, add `authz_public_info_relation` fixture and unit tests verifying that `authorization-service-public-info` publishes cluster-local `service_url` and `grpc_url` (`host:port`) when ready, publishes when prerequisites become ready after relation creation, does not publish when workload prerequisites are unready, and does not write on non-leader units.
- [x] 3.2 Run `tox -e fmt`, `tox -e lint`, `tox -e unit`, and `openspec validate --all --strict` to verify all checks pass.
- [x] 3.3 Archive the OpenSpec change (`openspec archive provide-public-info-relation --yes`).
