## 1. Interface Library
- [x] 1.1 Create `interfaces/authorization_service_listener_info/` (`pyproject.toml`, `README.md`, `src/authorization_service_listener_info/__init__.py`) with `ProviderData(grpc_url)` and `RequirerData(client_id)`
- [x] 1.2 Add `authorization-service-listener-info` dependency to root `pyproject.toml` and regenerate `uv.lock`

## 2. Charm & Metadata Integration
- [x] 2.1 Declare `authorization-service-listener-info` in `charmcraft.yaml`, `terraform/outputs.tf`, and `src/constants.py`
- [x] 2.2 Wire `AuthorizationServiceListenerInfoProvider` in `src/charm.py` to publish `<app>.<model>.svc:9091` on readiness and clear on broken prerequisite relations
- [x] 2.3 Document `authorization-service-listener-info` in `README.md`

## 3. Verification & Archive
- [x] 3.1 Add unit tests in `tests/unit/test_charm.py` and `tests/unit/test_listener_info.py`
- [x] 3.2 Run `tox -e fmt,lint,unit`, `terraform fmt -recursive -check`, `terraform validate`, and `openspec validate --all --strict`
- [x] 3.3 Archive `provide-listener-info-relation` with `openspec archive provide-listener-info-relation --yes`
