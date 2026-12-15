# Spec Delta

## MODIFIED Requirements

### Requirement: Pebble service runs the listen entrypoint in standalone mode with HTTP /healthz readiness check
The Pebble layer for the listener component MUST define the service command as `/usr/bin/app listen` with `LISTENER_MODE=standalone` and `LISTENER_FEDERATED_SERVICES_STRATEGY=fs` in the environment. Because the listener exposes an HTTP health server on port 8070 (`GET /healthz`), the Pebble layer SHALL be rendered with `include_checks=True` and `check_url="http://localhost:8070/healthz"`, configuring an HTTP check named `ready` and setting `on-check-failure: {"ready": "restart"}`.

#### Scenario: Pebble layer contains the listen command, standalone mode env vars, and healthz check
- **WHEN** `PebbleService.render_pebble_layer` is called with `_charm_config`, `{"LISTENER_MODE": "standalone", "LISTENER_FEDERATED_SERVICES_STRATEGY": "fs"}`, `_database_config`, and the OAuth JWKS environment source
- **THEN** the returned `Layer` contains the service command `/usr/bin/app listen`
- **AND** the environment includes `LISTENER_MODE="standalone"`, `LISTENER_FEDERATED_SERVICES_STRATEGY="fs"`, and `EXTAUTHZ_JWK_SET_URL`
- **AND** the layer contains an HTTP check named `ready` targeting `http://localhost:8070/healthz`
- **AND** the service definition includes `on-check-failure: {"ready": "restart"}`

#### Scenario: Service opens ports, starts, and reports version on pebble_ready
- **WHEN** the charm receives the `pebble_ready` event and all required relations (`authorization-service-info` and `oauth`) are satisfied
- **THEN** the charm calls `WorkloadService.open_port()` to open HTTP (`8070`) and gRPC (`9091`) ports on the unit
- **AND** pushes the Pebble layer, starts the listener service, and calls `WorkloadService.update_workload_version()`
- **AND** `_on_collect_status` reports `ActiveStatus()`

### Requirement: Deterministic Priority Status Evaluation in `_on_collect_status`
The charm SHALL evaluate unit status in a strict, deterministic priority order during `_on_collect_status`:

#### Notes
1. **Configuration Status (`_get_config_status`)**:
   - If charm configuration has errors (invalid `log_level` or unsupported `ingestion_mode`): `BlockedStatus`
2. **Prerequisite Status (`_get_prerequisite_status`)**:
   - Container connectivity: `WaitingStatus("Waiting for container")`
   - Missing info relation: `BlockedStatus("Missing required relation: authorization-service-info")`
   - Database credentials not ready: `WaitingStatus("Waiting for database credentials")`
   - When `ingestion_mode == "standalone"`:
     - Missing `oauth` relation: `BlockedStatus("Missing required relation: oauth")`
     - OAuth provider explicitly disables JWT access tokens: `BlockedStatus("OAuth provider must issue JWT access tokens")`
     - `oauth` relation not ready: `WaitingStatus("OAuth relation is not ready yet")`
   - When optional `kafka` relation is present and not ready: `WaitingStatus("Kafka relation is not ready yet")`
3. **Migration Status (`_get_migration_status`)**:
   - Migration check error: `BlockedStatus("Failed to check database migration status, see logs")`
   - Migration pending: `WaitingStatus("Waiting for the server to run migration")`
4. **TLS Certificate Status (`_get_tls_status`)**:
   - CA certificate sync error: `BlockedStatus("Failed to update CA certificates, see logs")`
5. **Workload Status (`_get_workload_status`)**:
   - Service failing: `BlockedStatus("Failed to start the service, please check the container logs")`
   - Service not running: `WaitingStatus("Waiting for workload to start")`
6. **Resource Patch Status**: `event.add_status(self.resources_patch.get_status())`
7. **Active Status**: `ActiveStatus()`

#### Scenario: All prerequisites satisfied in standalone mode without Kafka
- **WHEN** `ingestion_mode` is `"standalone"`, `authorization-service-info` and `oauth` relations are ready, migrations are completed, and the workload is running and healthy (with no `kafka` relation present)
- **THEN** `_on_collect_status` reports `ActiveStatus()`
