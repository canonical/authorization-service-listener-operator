# Tasks

## 1. Charm Metadata, Dependencies & Terraform Outputs

- [x] 1.1 Add `charmlibs-interfaces-oauth~=1.2.0` to `pyproject.toml`, remove unused `lib/charms/secure_token_service/v0/sts_info.py`, and update `uv.lock` via `uv lock` (verify with `uv lock --check`)
- [x] 1.2 Update `charmcraft.yaml` to replace `requires.sts-info` with `requires.oauth` (`interface: oauth`, `limit: 1`, `optional: false`), verifying YAML parses cleanly
- [x] 1.3 Update `terraform/outputs.tf` to replace `sts-info` with `oauth` under `requires`, verifying with `terraform -chdir=terraform init -backend=false && terraform -chdir=terraform validate && terraform fmt -recursive -check`

## 2. Replace `sts-info` with `oauth` Integration

- [x] 2.1 Add `OAuthIntegration` / `OAuthJwksData` in `src/integrations.py` wrapping `charmlibs.interfaces.oauth.OAuthRequirer` (`ClientConfig(redirect_uri=None, grant_types=["client_credentials"], scope="openid")`), gating readiness on `is_client_created()` and non-empty `jwks_endpoint` while catching `(DataValidationError, ops.ModelError, KeyError)`, exposing `to_env_vars()` (`{"EXTAUTHZ_JWK_SET_URL": jwks_endpoint}`), and verify with unit tests (`tox -e unit`)
- [x] 2.2 Update `src/charm.py` and `src/constants.py` to replace `STSRelationHandler` / `STS_INFO_INTEGRATION_NAME` with `OAuthIntegration` / `OAUTH_INTEGRATION_NAME = "oauth"` across `_pebble_layer`, `_on_holistic_handler`, `_get_prerequisite_status`, observed events (`oauth_info_changed`, `invalid_client_config`, and `self.on["oauth"].relation_broken`), and workload teardown (`PebbleService.stop()`), updating `tests/unit/conftest.py` and `tests/unit/test_charm.py` (dropping `STS_ADDRESS`/`STS_USE_TLS` assertions and old STS tests, keeping DB secret `secret:123` when passing `secrets=` to `create_state`, and adding `testing.Secret` fixtures covering leader/non-leader client registration, missing, partial, invalid-schema via `collect_unit_status`/`config_changed`, secret-missing, missing-secret-key, and `relation_broken` scenarios) (`tox -e unit`)
- [x] 2.3 Update `README.md` (description, prerequisites, deploy commands, and required relations) to replace `sts-info` with `oauth`, noting `jwt_access_tokens=true` on Hydra and optional `receive-ca-cert` for HTTPS `jwks_endpoint` with private CAs, verifying docs match `charmcraft.yaml`
- [x] 2.4 Fetch `charms.certificate_transfer_interface.v1.certificate_transfer`, add optional `requires.receive-ca-cert` (`interface: certificate_transfer`) in `charmcraft.yaml` and `terraform/outputs.tf`, implement `TLSCertificates` in `src/integrations.py` and `_ensure_tls` (pushing/removing `/etc/ssl/certs/charm-receive-ca.pem` with `force_restart=True` on change and `BlockedStatus` on error) in `src/charm.py`, and add unit tests covering v1/v0 cert loading, container CA push + restart, unchanged no-restart, removal, and error status (`tox -e unit`)

## 3. Verification

- [x] 3.1 Run full quality gates (`tox -e fmt`, `tox -e lint`, `tox -e unit`, `charmcraft pack`, `openspec validate --all --strict`) and confirm all checks pass with zero errors (note: `tests/integration/test_charm.py` only asserts `Blocked` without relations today and does not yet exercise `oauth`)

## Workflow follow-up

- `retire_capabilities: true` is configured in `.openspec.yaml` so `openspec archive` retires `openspec/specs/sts-integration/` cleanly while preserving the Reason/Migration record.
