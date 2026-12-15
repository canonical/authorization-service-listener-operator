# oauth-integration Specification

## Purpose

Integrates `authorization-service-listener-operator` with an OAuth2/OIDC provider over the `oauth` Juju relation so the standalone gRPC ingestion server receives `EXTAUTHZ_JWK_SET_URL` from the provider's `jwks_endpoint` to verify incoming service-to-service Bearer JWTs, gates startup on readiness, and stops the workload when the relation is removed.

## Requirements

### Requirement: OAuth Integration Endpoint
The charm SHALL require the `oauth` relation (`interface: oauth`, `limit: 1`) when operating in `standalone` ingestion mode and SHALL report `BlockedStatus("Missing required relation: oauth")` when the relation is absent.

#### Scenario: No oauth relation present in standalone mode
- **WHEN** `ingestion_mode` is `"standalone"` and no `oauth` relation is joined
- **THEN** unit status reports `BlockedStatus("Missing required relation: oauth")`
- **AND** the Pebble service is not started

### Requirement: OAuth Client Registration
The leader unit SHALL register a non-interactive OAuth2 client on the `oauth` relation when created using `ClientConfig` with `redirect_uri=None`, `grant_types=["client_credentials"]`, and `scope="openid"`, and SHALL log an error if `invalid_client_config` is emitted.

#### Scenario: Leader publishes OAuth client configuration on relation created
- **WHEN** the `oauth` relation is created on the leader unit
- **THEN** the leader publishes `grant_types=["client_credentials"]` and `scope="openid"` (with `redirect_uri` omitted) to the `oauth` requirer databag

#### Scenario: Non-leader unit does not write client configuration
- **WHEN** the `oauth` relation is created on a non-leader unit
- **THEN** the non-leader unit does not write client configuration to the application databag

#### Scenario: Invalid client configuration event is logged
- **WHEN** the `oauth` requirer emits `invalid_client_config`
- **THEN** the charm logs the validation error message

### Requirement: OAuth JWKS Environment Mapping and Readiness Gate
When `ingestion_mode` is `"standalone"`, the charm SHALL gate workload startup until the OAuth client is created (`is_client_created()`) and the `oauth` relation provides a non-empty `jwks_endpoint`, block if the provider explicitly publishes `jwt_access_token=false`, handle incomplete databags or unavailable secrets gracefully during status collection and reconciliation, and inject `EXTAUTHZ_JWK_SET_URL` set to that `jwks_endpoint` into the workload Pebble environment.

#### Scenario: OAuth relation provides complete client and jwks_endpoint
- **WHEN** `ingestion_mode` is `"standalone"` and the `oauth` relation has created the client and provides a valid `jwks_endpoint`
- **THEN** the Pebble layer environment includes `EXTAUTHZ_JWK_SET_URL` set to the provider's `jwks_endpoint`
- **AND** the charm re-plans the Pebble layer with the updated environment

#### Scenario: OAuth relation data is incomplete or secret is unavailable
- **WHEN** `ingestion_mode` is `"standalone"` and the `oauth` relation is joined but the client is not yet created, `jwks_endpoint` is missing, or the provider secret is unavailable
- **THEN** unit status reports `WaitingStatus("OAuth relation is not ready yet")`
- **AND** the Pebble service is not started

#### Scenario: OAuth provider explicitly disables JWT access tokens
- **WHEN** `ingestion_mode` is `"standalone"` and the `oauth` provider explicitly publishes `jwt_access_token=false` in its relation databag
- **THEN** unit status reports `BlockedStatus("OAuth provider must issue JWT access tokens")`
- **AND** the Pebble service is not started

### Requirement: OAuth Relation Teardown Stops Workload in Standalone Mode
When `ingestion_mode` is `"standalone"`, the charm SHALL stop the listener Pebble service and report `BlockedStatus("Missing required relation: oauth")` when the `oauth` relation is broken or removed.

#### Scenario: OAuth relation is broken in standalone mode
- **WHEN** the `oauth` relation is broken while `ingestion_mode` is `"standalone"`
- **THEN** the listener Pebble service is stopped
- **AND** unit status reports `BlockedStatus("Missing required relation: oauth")`

### Requirement: Optional CA Certificate Trust via `receive-ca-cert`
The charm SHALL declare an optional `receive-ca-cert` relation (`interface: certificate_transfer`) to receive trusted CA certificates (v1 and v0), synchronize `/etc/ssl/certs/charm-receive-ca.pem` in the listener container, and force-restart the Pebble service whenever the file is created, updated, or removed.

#### Scenario: CA certificate file is updated via receive-ca-cert
- **WHEN** a `receive-ca-cert` provider publishes a CA certificate and all standalone prerequisites are satisfied
- **THEN** the charm pushes the certificate bundle to `/etc/ssl/certs/charm-receive-ca.pem` in the listener container and force-restarts the Pebble service

#### Scenario: CA certificate file is removed when receive-ca-cert is broken
- **WHEN** the `receive-ca-cert` relation is removed while `/etc/ssl/certs/charm-receive-ca.pem` exists in the listener container
- **THEN** the charm deletes `/etc/ssl/certs/charm-receive-ca.pem` from the listener container and force-restarts the Pebble service

#### Scenario: CA certificate update fails
- **WHEN** reading, pushing, or removing `/etc/ssl/certs/charm-receive-ca.pem` in the listener container fails
- **THEN** the charm skips Pebble planning and reports `BlockedStatus("Failed to update CA certificates, see logs")`
