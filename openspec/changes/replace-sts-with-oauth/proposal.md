# Proposal

## Why

In standalone mode, federated services such as `tenant-service` (`canonical/tenant-service-operator#111`) authenticate outgoing `PermissionIngestionService/IngestPermissionUpdate` gRPC calls using OAuth2 `client_credentials` Bearer JWTs issued by Ory Hydra (or any `oauth` provider). Currently, `authorization-service-listener-operator` wires `EXTAUTHZ_JWK_SET_URL` from `sts-info` (the Secure Token Service's own signing keys for gateway-forwarded user tokens), causing every Hydra-signed gRPC ingestion call to fail with `codes.Unauthenticated`.

## What Changes

- **BREAKING**: Replace the `sts-info` (`sts_info`) relation with the `oauth` (`oauth`) relation (`charmlibs.interfaces.oauth.OAuthRequirer` via `charmlibs-interfaces-oauth~=1.2.0`) as the required JWKS source in `standalone` mode, mapping `provider_info.jwks_endpoint` to `EXTAUTHZ_JWK_SET_URL`. Existing deployments must remove any `sts-info` relation before refreshing.
- Add an optional `receive-ca-cert` (`certificate_transfer`) relation (`charms.certificate_transfer_interface.v1.certificate_transfer.CertificateTransferRequires`) to push private/self-signed CAs to `/etc/ssl/certs/charm-receive-ca.pem` in the listener container and force-restart the Go workload when CA certs change.
- Update workload orchestration (`_pebble_layer`, `_on_holistic_handler`, `_get_prerequisite_status`, and relation teardown) to gate `standalone` mode on `oauth` readiness instead of `sts-info`.
- Update `charmcraft.yaml`, `terraform/outputs.tf`, `pyproject.toml`, `uv.lock`, `README.md`, and unit tests to reflect `oauth` and `receive-ca-cert` in place of `sts-info`.

## Capabilities

### New Capabilities
- `oauth-integration`: Integrates with an OAuth2/OIDC provider via the `oauth` relation to register a non-interactive client, supply `EXTAUTHZ_JWK_SET_URL` in `standalone` mode, gate startup on readiness, and stop the workload on teardown.

### Modified Capabilities
- `sts-integration`: Retire and remove all `sts-info` integration requirements (superseded by `oauth-integration`; delete `openspec/specs/sts-integration/` on archive).
- `charm-scaffolding`: Update declared Juju relation endpoints in `charmcraft.yaml` to replace `sts-info` with `oauth` (`requires`).
- `workload-orchestration`: Update Pebble layer environment sources, startup gating, and deterministic priority status checks in `_on_collect_status` to use `oauth` instead of `sts-info` in `standalone` mode.
- `kafka-integration`: Update the standalone-mode scenario to reference the `oauth` relation instead of `sts-info`.

## Impact

- **Charm metadata, Docs & Terraform**: `charmcraft.yaml`, `terraform/outputs.tf`, `pyproject.toml`, `uv.lock`, `README.md`.
- **Dependencies & charm libraries**: Add `charmlibs-interfaces-oauth~=1.2.0` to `pyproject.toml`; fetch `lib/charms/certificate_transfer_interface/v1/certificate_transfer.py`; remove unused `lib/charms/secure_token_service/v0/sts_info.py`.
- **Charm source & tests**: `src/charm.py`, `src/constants.py`, `src/integrations.py` (new), `tests/unit/conftest.py`, `tests/unit/test_charm.py`.
- **Downstream consumers**: Unblocks end-to-end standalone gRPC permission ingestion from `tenant-service-operator#111` (and coordinates cleanly with `authorization-service-listener-operator#8`).
