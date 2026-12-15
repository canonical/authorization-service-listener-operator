# Design

## Context

See `proposal.md` for motivation. Currently `authorization-service-listener-operator` runs `/usr/bin/app listen` in `standalone` mode (`LISTENER_MODE=standalone`), exposes gRPC on port `9091` (`PermissionIngestionService/IngestPermissionUpdate`), and consumes `sts-info` via `STSRelationHandler` to set `EXTAUTHZ_JWK_SET_URL`. `sts-info` supplies STS's own JWKS (used for gateway-forwarded user tokens), whereas service-to-service gRPC calls from `tenant-service` (`canonical/tenant-service-operator#111`) carry OAuth2 `client_credentials` JWTs signed by the `oauth` provider (Hydra or Authentik). Endpoint discovery (`authorization-service-public-info`) is being added separately in `canonical/authorization-service-listener-operator#8`.

## Goals / Non-Goals

**Goals:**
- Replace `sts-info` with `oauth` (`charmlibs.interfaces.oauth.OAuthRequirer` from `charmlibs-interfaces-oauth~=1.2.0`) in `standalone` mode to populate `EXTAUTHZ_JWK_SET_URL` from `provider_info.jwks_endpoint`, gating startup on readiness and stopping the workload on relation removal.
- Support optional `receive-ca-cert` (`certificate_transfer`) integration to push trusted CAs to `/etc/ssl/certs/charm-receive-ca.pem` in the listener container and force-restart the Go workload on certificate changes so private-CA HTTPS `jwks_endpoint` URLs verify cleanly.
- Keep Terraform module outputs (`terraform/outputs.tf`), `README.md`, and unit tests (`ops.testing` Scenario) aligned with the `oauth` and `receive-ca-cert` relations.

**Non-Goals:**
- Implementing `platform` or `hybrid` ingestion modes in `authorization-service-listener-operator`.
- Adding or modifying the listener's `provides` endpoint for gRPC discovery (handled in `canonical/authorization-service-listener-operator#8`).

## Decisions

### Decision 1: Use `oauth` via `charmlibs-interfaces-oauth` Instead of `hydra-endpoint-info` or `sts-info` for `EXTAUTHZ_JWK_SET_URL`
- **Choice**: Require the `oauth` relation using `charmlibs-interfaces-oauth~=1.2.0` (`from charmlibs.interfaces.oauth import ClientConfig, DataValidationError, OAuthRequirer`) in `standalone` mode and read `jwks_endpoint` from `get_provider_info()`.
- **Rationale**:
  - Service-to-service gRPC calls across Canonical Identity (`tenant-service`, `hook-service`, `secure-token-service`) use OAuth2 `client_credentials` JWTs signed by the `oauth` provider (Hydra or Authentik), whereas `sts-info` exposes STS's separate keypair used for gateway-forwarded user tokens.
  - `oauth` is provider-agnostic: both `hydra-operator` and `authentik-server-operator` implement `oauth` and publish `jwks_endpoint` directly (Authentik's JWKS URL is `/application/o/<slug>/jwks/`, not `/.well-known/jwks.json`).
  - `charms.hydra.v0.oauth` is deprecated in favor of the PyPI package `charmlibs-interfaces-oauth` (already adopted by `hydra-operator` and `authentik-server-operator`), avoiding vendored charm libs and bringing `jsonschema` transitively.
- **Alternatives considered**:
  - *Keep `sts-info`*: Rejected — breaks standalone ingestion from `tenant-service` because Hydra-signed JWTs fail verification against STS's JWKS.
  - *Use `hydra-endpoint-info` (`hydra_endpoints`)*: Rejected — Hydra-specific (incompatible with Authentik), only used by `identity-platform-login-ui-operator` for Hydra Admin API access, and requires hardcoding `/.well-known/jwks.json`.
  - *Vendor `charms.hydra.v0.oauth`*: Rejected — deprecated upstream in favor of `charmlibs-interfaces-oauth`.
- **Client registration & runtime semantics**:
  - `OAuthRequirer` registers `ClientConfig(redirect_uri=None, grant_types=["client_credentials"], scope="openid")` (`redirect_uri` is optional when `authorization_code` is not in `grant_types`, so no dummy URL is needed).
  - `src/charm.py` observes `oauth_requirer.on.oauth_info_changed`, `oauth_requirer.on.invalid_client_config`, and `self.on["oauth"].relation_broken`.
  - Because `OAuthRequirer._on_relation_changed_event()` only emits `oauth_info_changed` once both `client_id` and `client_secret_id` exist, and `get_provider_info()` can raise `DataValidationError` (partial/invalid provider databag), `ops.ModelError` / `SecretNotFoundError` (inaccessible `client_secret_id`), or `KeyError` (secret missing the `"secret"` key), `OAuthIntegration.is_ready()` and `to_env_vars()` SHALL gate on `is_client_created()` and a non-empty `jwks_endpoint`, catching `(DataValidationError, ops.ModelError, KeyError)` and returning `False` / `{}` so `_on_collect_status` reports `WaitingStatus("OAuth relation is not ready yet")` rather than crashing. Note that `OAuthRequirer._on_relation_changed_event()` itself does not catch `DataValidationError` on malformed databags, so charm-level invalid-schema unit tests should exercise `collect_unit_status` / `config_changed`.
  - On `self.on["oauth"].relation_broken`, the charm stops the Pebble service when `ingestion_mode == "standalone"`. Observing `relation_broken` directly (without also observing `oauth_info_removed`) avoids duplicate teardown calls and avoids relying on `oauth_info_removed`; `ops~=3.0` already excludes the breaking relation from `model.relations` so `_on_collect_status` immediately reports `BlockedStatus("Missing required relation: oauth")`.
  - On `invalid_client_config`, the charm logs the validation error so configuration mismatches are visible in Juju logs.

### Decision 2: Local OAuth Wrapper Instead of Modifying `authorization-service-operator-shared`
- **Choice**: Add a small `OAuthIntegration` / `OAuthJwksData` wrapper in `src/integrations.py` (implementing `EnvVarConvertible` → `{"EXTAUTHZ_JWK_SET_URL": jwks_endpoint}` and `is_ready()`) rather than coupling this change to a release of `authorization-service-operator-shared`.
- **Rationale**: Keeps the change self-contained in `authorization-service-listener-operator` without cross-repo package release latency; the wrapper is minimal (~40 lines) and can be promoted to `authorization-service-operator-shared` later if another authz charm needs it.

## Risks / Trade-offs

- **[Breaking relation change on existing deployments]** Replacing `sts-info` with `oauth` is a breaking change for any deployment currently integrated via `sts-info` (Juju refuses `juju refresh` while an active `sts-info` relation exists). → Acceptable because the charm is pre-release and `sts-info` was functionally mismatched with Hydra-signed gRPC tokens; document removing `sts-info` before refreshing.
- **[Readiness coupled to OAuth client secret]** Gating readiness on `is_client_created()` and `get_provider_info()` means a missing secret grant or rejected client config holds the unit in `WaitingStatus("OAuth relation is not ready yet")` even if `jwks_endpoint` is already present. → Acceptable trade-off to use `OAuthRequirer`'s public API cleanly; `invalid_client_config` is logged to aid diagnosis.
- **[Unused OAuth2 client & provider compatibility]** `OAuthRequirer` registers a client with `redirect_uri=None`, which requires an `oauth` provider on `charmlibs-interfaces-oauth` (or `charms.hydra.v0.oauth` `LIBPATCH>=14`, matching current `hydra-operator` and `authentik-server-operator`). → Verify against `charmlibs-interfaces-oauth~=1.2.0` during implementation.
- **[JWT access tokens prerequisite]** JWKS verification requires the OAuth provider to issue JWT access tokens (e.g. `jwt_access_tokens=true` on `hydra-operator`, which is its default). → Document as a prerequisite in `README.md`, and report `BlockedStatus("OAuth provider must issue JWT access tokens")` when the provider explicitly publishes `jwt_access_token=false` in the raw relation databag (ignoring an absent key so providers that do not publish the flag are not blocked).
- **[Signature-only JWKS verification]** `authorization-service` (`config/helper.go`) currently builds its OIDC verifier with `SkipClientIDCheck: true, SkipIssuerCheck: true`, and `IngestPermissionUpdate` only calls `verifier.Verify`. As a result, `:9091` accepts any client's token from the related provider (including the listener's own client), and if related to the identity platform's Hydra it also accepts users' JWT access tokens and ID tokens because Hydra publishes both signing keys on the same JWKS. → Tracked in [canonical/authorization-service#176](https://github.com/canonical/authorization-service/issues/176) to add issuer verification plus a `sub == client_id` caller allow-list. The charm half of that follow-up will pass `provider_info.issuer_url` and the allowed client IDs (sourced from Juju config or a relation with the callers — to be decided before additional producers integrate), keeping the listener's own client off the list. **Until that follow-up lands, staging deployments must not relate the listener to the identity platform's Hydra.**
- **[HTTPS JWKS with self-signed CA]** When the `oauth` provider's `jwks_endpoint` uses an internal CA (e.g. `self-signed-certificates`), operators must integrate `receive-ca-cert` (`certificate_transfer`). Go's `crypto/x509` `loadOnDiskRoots` loads the system bundle and then reads every file in `/etc/ssl/certs`, so `_ensure_tls()` pushes (or removes) `/etc/ssl/certs/charm-receive-ca.pem` directly without replacing the workload image's own root CAs, and passes `force_restart=True` whenever the file changes (since Go caches the root pool via `sync.Once`).
- **[Coordination with PR #8]** `canonical/authorization-service-listener-operator#8` touches `charmcraft.yaml`, `src/charm.py`, `src/constants.py`, and `terraform/outputs.tf` to add `authorization-service-public-info`. → Keep edits cleanly scoped to `sts-info` → `oauth` so rebasing either order is straightforward.

## Migration Plan

1. Remove any existing `sts-info` integration first (`juju remove-relation authorization-service-listener:sts-info ...`) — Juju rejects a refresh that drops an endpoint with an active relation.
2. Refresh `authorization-service-listener`.
3. Integrate `authorization-service-listener:oauth` with `hydra:oauth` (with `jwt_access_tokens=true`) or another `oauth` provider.
