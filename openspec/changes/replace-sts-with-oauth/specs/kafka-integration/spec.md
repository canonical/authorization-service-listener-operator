# Spec Delta

## MODIFIED Requirements

### Requirement: Charm does not block when kafka relation is missing
Because the `kafka` relation is optional (`optional: true`), the charm SHALL NOT report `BlockedStatus` when no `kafka` relation is present.

#### Scenario: No Kafka relation present in standalone mode
- **WHEN** the charm is deployed with `ingestion_mode=standalone`, valid `authorization-service-info` and `oauth` relations, and no `kafka` relation
- **THEN** the charm plans and starts the `/usr/bin/app listen` Pebble service with `LISTENER_MODE=standalone`
- **AND** `_on_collect_status` reports `ActiveStatus()`
