# Spec Delta

## REMOVED Requirements

### Requirement: STS Info Integration via Shared Library
**Reason**: The listener verifies service-to-service Bearer JWTs issued by an OAuth2/OIDC provider (e.g., Ory Hydra or Authentik), not user-facing Secure Token Service (STS) tokens. Using `sts-info` pointed `EXTAUTHZ_JWK_SET_URL` at STS's own signing keys and rejected Hydra-minted tokens.
**Migration**: Integrate `authorization-service-listener:oauth` with an OAuth2/OIDC provider (such as `hydra:oauth`) as defined in `oauth-integration`.

### Requirement: Charm blocks when sts-info relation is missing in standalone mode
**Reason**: Superseded by requiring the `oauth` relation in `standalone` mode.
**Migration**: Remove any `sts-info` integration and relate `authorization-service-listener:oauth` to the OAuth2 provider.

### Requirement: STS Environment Mapping and Readiness Gate
**Reason**: `EXTAUTHZ_JWK_SET_URL` is now sourced from the `oauth` relation's `jwks_endpoint`; the listener workload does not use `STS_ADDRESS` or `STS_USE_TLS`.
**Migration**: Supply JWKS via the `oauth` integration as defined in `oauth-integration`.

### Requirement: STS relation teardown stops the workload in standalone mode
**Reason**: Superseded by `oauth` relation teardown handling in `oauth-integration`.
**Migration**: Rely on `oauth` relation lifecycle handling.
