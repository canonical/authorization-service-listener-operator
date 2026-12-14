# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Unit tests for Authorization Service Listener Operator."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from authorization_service_operator_shared.constants import (
    GRPC_PORT,
    HTTP_PORT,
    PEBBLE_SERVICE_NAME,
)
from authorization_service_operator_shared.exceptions import WorkloadError
from authorization_service_operator_shared.services import PebbleService
from conftest import APP_NAME, CONTAINER_NAME, MODEL_NAME, create_state
from ops import ActiveStatus, BlockedStatus, WaitingStatus, pebble, testing
from pytest_mock import MockerFixture

from constants import (
    AUTHORIZATION_SERVICE_LISTENER_INFO_INTEGRATION_NAME,
    CERTIFICATE_TRANSFER_INTEGRATION_NAME,
    CHARM_CERTIFICATES_FILE,
    KAFKA_INTEGRATION_NAME,
    OAUTH_INTEGRATION_NAME,
)


def test_cannot_connect_status(ctx: testing.Context) -> None:
    """Test unit status when container cannot connect."""
    state = create_state(can_connect=False)
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("Waiting for container")


def test_missing_info_relation_status(
    ctx: testing.Context,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status when authorization-service-info relation is missing."""
    state = create_state(
        relations=[oauth_relation],
    )
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == BlockedStatus(
        "Missing required relation: authorization-service-info"
    )


def test_waiting_database_credentials_status(
    ctx: testing.Context,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status when database credentials are missing from info relation."""
    empty_info_relation = testing.Relation(
        endpoint="authorization-service-info",
        interface="authorization_service_info",
        remote_app_name="authorization-service",
        remote_app_data={},
    )
    state = create_state(relations=[empty_info_relation, oauth_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("Waiting for database credentials")


def test_missing_oauth_relation_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
) -> None:
    """Test unit status when oauth relation is missing in standalone mode."""
    state = create_state(relations=[authz_info_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == BlockedStatus("Missing required relation: oauth")


def test_waiting_oauth_ready_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
) -> None:
    """Test unit status when oauth relation is joined but not yet ready."""
    empty_oauth_relation = testing.Relation(
        endpoint=OAUTH_INTEGRATION_NAME,
        interface="oauth",
        remote_app_name="hydra",
        remote_app_data={},
    )
    state = create_state(relations=[authz_info_relation, empty_oauth_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("OAuth relation is not ready yet")


def test_waiting_oauth_invalid_schema_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
) -> None:
    """Test unit status when oauth databag is missing required schema fields."""
    partial_oauth_relation = testing.Relation(
        endpoint=OAUTH_INTEGRATION_NAME,
        interface="oauth",
        remote_app_name="hydra",
        remote_app_data={
            "client_id": "listener-client-id",
            "client_secret_id": "secret:oauth-client",
        },
    )
    state = create_state(relations=[authz_info_relation, partial_oauth_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("OAuth relation is not ready yet")

    out_cfg = ctx.run(ctx.on.config_changed(), state)
    assert PEBBLE_SERVICE_NAME not in out_cfg.get_container(CONTAINER_NAME).plan.services


def test_waiting_oauth_secret_missing_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status when oauth client secret is not accessible yet."""
    secrets = [
        testing.Secret(
            id="secret:123",
            tracked_content={"db-password": "authz_pass"},
            latest_content={"db-password": "authz_pass"},
        ),
    ]
    state = create_state(
        relations=[authz_info_relation, oauth_relation],
        secrets=secrets,
    )
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("OAuth relation is not ready yet")


def test_waiting_oauth_secret_missing_key_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status when oauth client secret is missing the 'secret' key."""
    secrets = [
        testing.Secret(
            id="secret:123",
            tracked_content={"db-password": "authz_pass"},
            latest_content={"db-password": "authz_pass"},
        ),
        testing.Secret(
            id="secret:oauth-client",
            tracked_content={"wrong-key": "val"},
            latest_content={"wrong-key": "val"},
            owner="remote",
        ),
    ]
    state = create_state(
        relations=[authz_info_relation, oauth_relation],
        secrets=secrets,
    )
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("OAuth relation is not ready yet")


@pytest.mark.parametrize("leader", [True, False])
def test_oauth_relation_created_publishes_client_config(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    leader: bool,
) -> None:
    """Test leader publishes client_credentials config without redirect_uri; non-leader does not."""
    rel = testing.Relation(
        endpoint=OAUTH_INTEGRATION_NAME,
        interface="oauth",
        remote_app_name="hydra",
    )
    state = create_state(leader=leader, relations=[authz_info_relation, rel])
    out = ctx.run(ctx.on.relation_created(rel), state)
    out_rel = out.get_relation(rel.id)

    if leader:
        assert json.loads(out_rel.local_app_data["grant_types"]) == ["client_credentials"]
        assert out_rel.local_app_data["scope"] == "openid"
        assert "redirect_uri" not in out_rel.local_app_data
    else:
        assert out_rel.local_app_data == {}


def test_invalid_oauth_client_config_logs_error(
    ctx: testing.Context,
    caplog,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test invalid_client_config event logs the validation error."""
    state = create_state(relations=[authz_info_relation, oauth_relation])
    with ctx(ctx.on.config_changed(), state) as manager:
        manager.charm._oauth.requirer.on.invalid_client_config.emit("bad redirect_uri")

    assert "Invalid OAuth client configuration: bad redirect_uri" in caplog.text


def test_oauth_relation_changed_plans_pebble_layer(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test oauth relation_changed emits oauth_info_changed and plans the Pebble layer."""
    state = create_state(relations=[authz_info_relation, oauth_relation])
    out = ctx.run(ctx.on.relation_changed(oauth_relation), state)

    container = out.get_container(CONTAINER_NAME)
    assert PEBBLE_SERVICE_NAME in container.plan.services
    assert (
        container.plan.services[PEBBLE_SERVICE_NAME].environment["EXTAUTHZ_JWK_SET_URL"]
        == "https://hydra.internal/.well-known/jwks.json"
    )
    assert container.service_statuses[PEBBLE_SERVICE_NAME] == pebble.ServiceStatus.ACTIVE


def test_oauth_relation_changed_replans_on_jwks_update(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test updating jwks_endpoint on an existing oauth relation replans the Pebble layer."""
    initial_state = create_state(relations=[authz_info_relation, oauth_relation])
    planned_state = ctx.run(ctx.on.relation_changed(oauth_relation), initial_state)

    updated_oauth_relation = testing.Relation(
        id=oauth_relation.id,
        endpoint=OAUTH_INTEGRATION_NAME,
        interface="oauth",
        remote_app_name="hydra",
        remote_app_data={
            **oauth_relation.remote_app_data,
            "jwks_endpoint": "https://hydra-new.internal/.well-known/jwks.json",
        },
    )
    updated_state = create_state(
        relations=[authz_info_relation, updated_oauth_relation],
        service_status=dict(planned_state.get_container(CONTAINER_NAME).service_statuses),
    )
    out = ctx.run(ctx.on.relation_changed(updated_oauth_relation), updated_state)

    container = out.get_container(CONTAINER_NAME)
    assert (
        container.plan.services[PEBBLE_SERVICE_NAME].environment["EXTAUTHZ_JWK_SET_URL"]
        == "https://hydra-new.internal/.well-known/jwks.json"
    )


def test_waiting_kafka_ready_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status when kafka relation is joined but not yet ready."""
    empty_kafka_relation = testing.Relation(
        endpoint="kafka",
        interface="kafka_client",
        remote_app_name="kafka-k8s",
        remote_app_data={},
    )
    state = create_state(relations=[authz_info_relation, oauth_relation, empty_kafka_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("Kafka relation is not ready yet")


def test_waiting_server_migration_status(
    ctx: testing.Context,
    mocker,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status when server database migration is pending."""
    mocker.patch(
        "authorization_service_operator_shared.cli.CommandLine.migrate_status",
        return_value=True,
    )
    state = create_state(relations=[authz_info_relation, oauth_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("Waiting for the server to run migration")


def test_waiting_server_migration_on_workload_error(
    ctx: testing.Context,
    mocker,
    caplog,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status is BlockedStatus and DB password is redacted when migrate_status fails."""
    mocker.patch(
        "authorization_service_operator_shared.cli.CommandLine.migrate_status",
        side_effect=WorkloadError(
            "Command ['/usr/bin/app', 'migrate', 'status', '--dsn', 'postgres://authz_user:authz_pass@pg.internal:5432/authorization_service'] failed"
        ),
    )
    state = create_state(relations=[authz_info_relation, oauth_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == BlockedStatus("Failed to check database migration status, see logs")
    assert "authz_pass" not in out.unit_status.message
    assert "Failed to check migration status:" in caplog.text
    assert "<redacted>" in caplog.text
    assert "authz_pass" not in caplog.text


def test_invalid_log_level_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status is BlockedStatus when log_level is invalid."""
    state = create_state(
        config={"log_level": "trace"},
        relations=[authz_info_relation, oauth_relation],
    )
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert isinstance(out.unit_status, BlockedStatus)
    assert "Invalid configuration" in out.unit_status.message


def test_invalid_ingestion_mode_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status is BlockedStatus when ingestion_mode is not standalone."""
    state = create_state(
        config={"ingestion_mode": "platform"},
        relations=[authz_info_relation, oauth_relation],
    )
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert isinstance(out.unit_status, BlockedStatus)
    assert "Invalid configuration" in out.unit_status.message
    assert "ingestion_mode" in out.unit_status.message


def test_failing_workload_health_check_status(
    ctx: testing.Context,
    mocker,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status is BlockedStatus when workload health check is failing."""
    mocker.patch(
        "authorization_service_operator_shared.services.WorkloadService.is_failing",
        return_value=True,
    )
    state = create_state(relations=[authz_info_relation, oauth_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == BlockedStatus(
        "Failed to start the service, please check the container logs"
    )


def test_waiting_for_workload_to_start_status(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status is WaitingStatus when prerequisites are met but service is not running."""
    state = create_state(relations=[authz_info_relation, oauth_relation])
    out = ctx.run(ctx.on.collect_unit_status(), state)

    assert out.unit_status == WaitingStatus("Waiting for workload to start")


def test_active_status_without_kafka(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test unit status is ActiveStatus() in standalone mode when kafka relation is absent."""
    state = create_state(
        relations=[authz_info_relation, oauth_relation],
    )
    out_plan = ctx.run(ctx.on.config_changed(), state)
    out_status = ctx.run(ctx.on.collect_unit_status(), out_plan)

    assert out_status.unit_status == ActiveStatus()


def test_pebble_ready_plans_layer_opens_ports_and_updates_version(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test pebble_ready event opens ports, plans layer, and sets workload version."""
    state = create_state(
        relations=[authz_info_relation, oauth_relation],
    )
    container = state.get_container(CONTAINER_NAME)
    out = ctx.run(ctx.on.pebble_ready(container), state)

    planned_container = out.get_container(CONTAINER_NAME)
    assert PEBBLE_SERVICE_NAME in planned_container.plan.services
    assert planned_container.plan.services[PEBBLE_SERVICE_NAME].command == "/usr/bin/app listen"
    assert out.workload_version == "0.2.1"
    assert testing.TCPPort(HTTP_PORT) in out.opened_ports
    assert testing.TCPPort(GRPC_PORT) in out.opened_ports


def test_pebble_layer_environment(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test Pebble layer environment variables and health check are correctly injected."""
    state = create_state(
        config={"log_level": "debug"},
        relations=[authz_info_relation, oauth_relation],
    )
    out = ctx.run(ctx.on.config_changed(), state)

    container = out.get_container(CONTAINER_NAME)
    service = container.plan.services[PEBBLE_SERVICE_NAME]
    env = service.environment

    assert env["LISTENER_MODE"] == "standalone"
    assert env["LISTENER_FEDERATED_SERVICES_STRATEGY"] == "fs"
    assert "FEDERATED_SERVICES" not in env
    assert "KAFKA_FEDERATED_SERVICES" not in env
    assert "KAFKA_ENABLED" not in env
    assert env["EXTAUTHZ_JWK_SET_URL"] == "https://hydra.internal/.well-known/jwks.json"
    assert "STS_ADDRESS" not in env
    assert "STS_USE_TLS" not in env
    assert env["POSTGRES_HOST"] == "pg.internal"
    assert env["POSTGRES_PORT"] == "5432"
    assert env["POSTGRES_DB"] == "authorization_service"
    assert env["POSTGRES_USER"] == "authz_user"
    assert env["POSTGRES_PASSWORD"] == "authz_pass"
    assert env["LOG_LEVEL"] == "debug"
    assert env["METRICS_ENABLED"] == "true"
    assert env["METRICS_PORT"] == "9100"
    assert env["METRICS_PATH"] == "/metrics"
    assert env["TELEMETRY_ENABLED"] == "false"
    assert env["OTEL_SERVICE_NAME"] == "authorization-service-listener"

    check = container.plan.checks["ready"]
    assert check.http["url"] == f"http://localhost:{HTTP_PORT}/healthz"


@pytest.mark.parametrize("leader", [True, False])
def test_tracing_relation_enables_telemetry(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    tracing_relation: testing.Relation,
    leader: bool,
) -> None:
    """Test joining the tracing relation enables telemetry and sets OTLP endpoint."""
    state = create_state(
        leader=leader,
        relations=[authz_info_relation, oauth_relation, tracing_relation],
    )
    out = ctx.run(ctx.on.relation_changed(tracing_relation), state)

    if leader:
        rel_out = out.get_relation(tracing_relation.id)
        assert json.loads(rel_out.local_app_data["receivers"]) == ["otlp_grpc"]

    container = out.get_container(CONTAINER_NAME)
    env = container.plan.services[PEBBLE_SERVICE_NAME].environment
    assert env["TELEMETRY_ENABLED"] == "true"
    assert env["OTEL_EXPORTER_OTLP_ENDPOINT"] == "tempo:4317"
    assert env["OTEL_SERVICE_NAME"] == "authorization-service-listener"

    broken_out = ctx.run(ctx.on.relation_broken(out.get_relation(tracing_relation.id)), out)
    broken_env = (
        broken_out.get_container(CONTAINER_NAME).plan.services[PEBBLE_SERVICE_NAME].environment
    )
    assert broken_env["TELEMETRY_ENABLED"] == "false"
    assert broken_env["OTEL_SERVICE_NAME"] == "authorization-service-listener"
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" not in broken_env


def test_tracing_relation_missing_protocol_on_non_leader(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test non-leader unit handles tracing relation without requested protocol gracefully."""
    empty_tracing_relation = testing.Relation(
        endpoint="tracing",
        interface="tracing",
        remote_app_name="tempo-coordinator-k8s",
        remote_app_data={"receivers": "[]"},
    )
    state = create_state(
        leader=False,
        relations=[authz_info_relation, oauth_relation, empty_tracing_relation],
    )
    out = ctx.run(ctx.on.relation_changed(empty_tracing_relation), state)

    container = out.get_container(CONTAINER_NAME)
    env = container.plan.services[PEBBLE_SERVICE_NAME].environment
    assert env["TELEMETRY_ENABLED"] == "false"
    assert env["OTEL_SERVICE_NAME"] == "authorization-service-listener"
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" not in env


def test_metrics_endpoint_relation_publishes_scrape_jobs_and_alerts(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test that metrics-endpoint relation publishes scrape jobs and alert rules."""
    metrics_relation = testing.Relation(
        endpoint="metrics-endpoint",
        interface="prometheus_scrape",
        remote_app_name="prometheus-k8s",
    )
    state = create_state(
        leader=True,
        relations=[authz_info_relation, oauth_relation, metrics_relation],
    )
    out = ctx.run(ctx.on.relation_joined(metrics_relation), state)

    rel_out = out.get_relation(metrics_relation.id)
    scrape_jobs = json.loads(rel_out.local_app_data["scrape_jobs"])
    assert scrape_jobs == [
        {"metrics_path": "/metrics", "static_configs": [{"targets": ["*:9100"]}]}
    ]
    alert_rules = json.loads(rel_out.local_app_data["alert_rules"])
    alert_names = {
        rule["alert"] for group in alert_rules.get("groups", []) for rule in group.get("rules", [])
    }
    assert "AuthorizationServiceListenerUnavailable-multiple" in alert_names
    assert "AuthorizationServiceListenerUnavailable-all" in alert_names


def test_logging_relation_configures_log_forwarding(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test that logging relation configures Pebble log forwarding and alert rules."""
    logging_relation = testing.Relation(
        endpoint="logging",
        interface="loki_push_api",
        remote_app_name="loki-k8s",
        remote_units_data={
            0: {"endpoint": '{"url": "http://loki:3100/loki/api/v1/push"}'},
        },
    )
    state = create_state(
        leader=True,
        relations=[authz_info_relation, oauth_relation, logging_relation],
    )
    out = ctx.run(ctx.on.relation_changed(logging_relation), state)

    container = out.get_container(CONTAINER_NAME)
    assert "listener-log-forwarding" in container.layers
    assert (
        container.layers["listener-log-forwarding"].log_targets["loki-k8s/0"].location
        == "http://loki:3100/loki/api/v1/push"
    )
    rel_out = out.get_relation(logging_relation.id)
    alert_rules = json.loads(rel_out.local_app_data["alert_rules"])
    alert_names = {
        rule["alert"] for group in alert_rules.get("groups", []) for rule in group.get("rules", [])
    }
    assert "HighFrequencyHighSeverityLog" in alert_names


def test_grafana_dashboard_relation_wiring(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test that grafana-dashboard relation wiring initializes dashboards databag."""
    grafana_relation = testing.Relation(
        endpoint="grafana-dashboard",
        interface="grafana_dashboard",
        remote_app_name="grafana-k8s",
    )
    state = create_state(
        leader=True,
        relations=[authz_info_relation, oauth_relation, grafana_relation],
    )
    out = ctx.run(ctx.on.relation_created(grafana_relation), state)

    rel_out = out.get_relation(grafana_relation.id)
    assert "dashboards" in rel_out.local_app_data
    dashboards = json.loads(rel_out.local_app_data["dashboards"])
    assert "templates" in dashboards


def test_resource_reqs_from_config(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test _resource_reqs_from_config returns adjusted resource requirements."""
    state = create_state(
        config={"cpu": "500m", "memory": "512Mi"},
        relations=[authz_info_relation, oauth_relation],
    )
    with ctx(ctx.on.config_changed(), state) as manager:
        reqs = manager.charm._resource_reqs_from_config()
        assert reqs.limits == {"cpu": "0.5", "memory": "536870912"}
        assert reqs.requests == {"cpu": "100m", "memory": "200Mi"}


def test_oauth_relation_broken_stops_service(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test that breaking the oauth relation stops the Pebble service and blocks the unit."""
    state = create_state(
        relations=[authz_info_relation, oauth_relation],
    )
    planned_state = ctx.run(ctx.on.config_changed(), state)
    assert (
        planned_state.get_container(CONTAINER_NAME).service_statuses[PEBBLE_SERVICE_NAME]
        == pebble.ServiceStatus.ACTIVE
    )

    broken_state = ctx.run(ctx.on.relation_broken(oauth_relation), planned_state)
    assert (
        broken_state.get_container(CONTAINER_NAME).service_statuses[PEBBLE_SERVICE_NAME]
        == pebble.ServiceStatus.INACTIVE
    )
    assert broken_state.unit_status == BlockedStatus("Missing required relation: oauth")


def test_info_relation_broken_stops_service(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test that breaking the authorization-service-info relation stops the Pebble service."""
    state = create_state(
        relations=[authz_info_relation, oauth_relation],
    )
    planned_state = ctx.run(ctx.on.config_changed(), state)
    assert (
        planned_state.get_container(CONTAINER_NAME).service_statuses[PEBBLE_SERVICE_NAME]
        == pebble.ServiceStatus.ACTIVE
    )

    broken_state = ctx.run(ctx.on.relation_broken(authz_info_relation), planned_state)
    assert (
        broken_state.get_container(CONTAINER_NAME).service_statuses[PEBBLE_SERVICE_NAME]
        == pebble.ServiceStatus.INACTIVE
    )


def test_pebble_layer_with_kafka_relation(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    kafka_relation: testing.Relation,
) -> None:
    """Test Pebble layer environment variables when optional kafka relation is present."""
    state = create_state(
        relations=[authz_info_relation, oauth_relation, kafka_relation],
    )
    out = ctx.run(ctx.on.config_changed(), state)

    container = out.get_container(CONTAINER_NAME)
    env = container.plan.services[PEBBLE_SERVICE_NAME].environment

    assert env["KAFKA_ENABLED"] == "true"
    assert env["KAFKA_BROKERS"] == "kafka.internal:9092"
    assert env["KAFKA_CONSUMER_GROUP"] == "authorization-service"
    assert env["KAFKA_TLS_ENABLED"] == "false"

    rel = out.get_relation(kafka_relation.id)
    assert rel.local_app_data["version"] == "v1"
    requests = json.loads(rel.local_app_data["requests"])
    assert len(requests) == 1
    assert requests[0]["resource"] == "permissions.authorization_service"
    assert requests[0]["extra-user-roles"] == "producer,consumer"
    assert requests[0]["consumer-group-prefix"] == "authorization-service"


def test_pebble_layer_with_kafka_tls_enabled(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    kafka_relation: testing.Relation,
) -> None:
    """Test Pebble layer environment when Kafka TLS is enabled."""
    secrets = [
        testing.Secret(
            id="secret:123",
            tracked_content={"db-password": "authz_pass"},
            latest_content={"db-password": "authz_pass"},
        ),
        testing.Secret(
            id="secret:kafka-user",
            tracked_content={"username": "relation-user", "password": "relation-password"},
            latest_content={"username": "relation-user", "password": "relation-password"},
            owner="remote",
        ),
        testing.Secret(
            id="secret:kafka-tls",
            tracked_content={"tls": "true", "tls-ca": "cert-data"},
            latest_content={"tls": "true", "tls-ca": "cert-data"},
            owner="remote",
        ),
        testing.Secret(
            id="secret:oauth-client",
            tracked_content={"secret": "oauth-client-secret"},
            latest_content={"secret": "oauth-client-secret"},
            owner="remote",
        ),
    ]
    state = create_state(
        relations=[authz_info_relation, oauth_relation, kafka_relation],
        secrets=secrets,
    )
    out = ctx.run(ctx.on.config_changed(), state)
    container = out.get_container(CONTAINER_NAME)
    env = container.plan.services[PEBBLE_SERVICE_NAME].environment

    assert env["KAFKA_TLS_ENABLED"] == "true"
    assert env["KAFKA_TLS_CA"] == "cert-data"


def test_kafka_relation_created_requests_roles_and_consumer_group(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test that new Kafka relation requests producer,consumer roles and consumer group prefix."""
    rel = testing.Relation(
        endpoint=KAFKA_INTEGRATION_NAME,
        interface="kafka_client",
        remote_app_name="kafka-k8s",
    )
    state = create_state(
        relations=[authz_info_relation, oauth_relation, rel],
    )
    out = ctx.run(ctx.on.relation_created(rel), state)
    out_rel = out.get_relation(rel.id)
    assert out_rel.local_app_data["version"] == "v1"
    requests = json.loads(out_rel.local_app_data["requests"])
    assert len(requests) == 1
    assert requests[0]["resource"] == "permissions.authorization_service"
    assert requests[0]["extra-user-roles"] == "producer,consumer"
    assert requests[0]["consumer-group-prefix"] == "authorization-service"


def test_kafka_relation_broken_removes_kafka_env_vars_and_stays_active(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    kafka_relation: testing.Relation,
) -> None:
    """Test that breaking the optional kafka relation removes Kafka env vars and stays active."""
    state = create_state(
        relations=[authz_info_relation, oauth_relation, kafka_relation],
    )
    planned_state = ctx.run(ctx.on.config_changed(), state)
    assert (
        planned_state.get_container(CONTAINER_NAME).service_statuses[PEBBLE_SERVICE_NAME]
        == pebble.ServiceStatus.ACTIVE
    )

    broken_state = ctx.run(ctx.on.relation_broken(kafka_relation), planned_state)
    container = broken_state.get_container(CONTAINER_NAME)
    assert container.service_statuses[PEBBLE_SERVICE_NAME] == pebble.ServiceStatus.ACTIVE
    env = container.plan.services[PEBBLE_SERVICE_NAME].environment
    assert "KAFKA_BROKERS" not in env
    assert "KAFKA_ENABLED" not in env

    status_state = ctx.run(ctx.on.collect_unit_status(), broken_state)
    assert status_state.unit_status == ActiveStatus()


@pytest.fixture
def plan_spy(mocker: MockerFixture) -> MagicMock:
    """Spy on PebbleService.plan to inspect force_restart calls."""
    return mocker.spy(PebbleService, "plan")


@pytest.mark.parametrize("jwt_flag", ["false", "False"])
def test_blocked_oauth_jwt_access_token_disabled(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    jwt_flag: str,
) -> None:
    """Test unit blocks when oauth provider explicitly publishes jwt_access_token=false."""
    non_jwt_oauth = testing.Relation(
        endpoint=OAUTH_INTEGRATION_NAME,
        interface="oauth",
        remote_app_name="hydra",
        remote_app_data={**oauth_relation.remote_app_data, "jwt_access_token": jwt_flag},
    )
    state = create_state(relations=[authz_info_relation, non_jwt_oauth])
    out = ctx.run(ctx.on.config_changed(), state)

    assert out.unit_status == BlockedStatus("OAuth provider must issue JWT access tokens")
    assert PEBBLE_SERVICE_NAME not in out.get_container(CONTAINER_NAME).plan.services


def test_receive_ca_cert_pushes_file_and_restarts_service(
    ctx: testing.Context,
    plan_spy: MagicMock,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test receive-ca-cert pushes CA file to container and force-restarts Pebble."""
    cert = "-----BEGIN CERTIFICATE-----\nTESTCA\n-----END CERTIFICATE-----"

    ca_relation = testing.Relation(
        endpoint=CERTIFICATE_TRANSFER_INTEGRATION_NAME,
        interface="certificate_transfer",
        remote_app_name="self-signed-certificates",
        remote_app_data={"certificates": json.dumps([cert])},
    )
    state = create_state(relations=[authz_info_relation, oauth_relation, ca_relation])
    out = ctx.run(ctx.on.relation_changed(ca_relation), state)

    assert plan_spy.call_args.kwargs["force_restart"] is True
    container = out.get_container(CONTAINER_NAME)
    fs = container.get_filesystem(ctx)
    assert (fs / str(CHARM_CERTIFICATES_FILE).lstrip("/")).read_text() == cert


@pytest.mark.parametrize(
    "raw_ca",
    [
        "-----BEGIN CERTIFICATE-----\nV0TESTCA\n-----END CERTIFICATE-----",
        json.dumps("-----BEGIN CERTIFICATE-----\nV0TESTCA\n-----END CERTIFICATE-----"),
    ],
)
def test_receive_ca_cert_v0_single_unit_pushes_file(
    ctx: testing.Context,
    plan_spy: MagicMock,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    raw_ca: str,
) -> None:
    """Test single-unit v0 certificate_transfer provider CA is preserved and pushed."""
    expected_cert = "-----BEGIN CERTIFICATE-----\nV0TESTCA\n-----END CERTIFICATE-----"

    ca_relation = testing.Relation(
        endpoint=CERTIFICATE_TRANSFER_INTEGRATION_NAME,
        interface="certificate_transfer",
        remote_app_name="self-signed-certificates",
        remote_app_data={},
        remote_units_data={0: {"ca": raw_ca}},
    )
    state = create_state(relations=[authz_info_relation, oauth_relation, ca_relation])
    out = ctx.run(ctx.on.relation_changed(ca_relation), state)

    assert plan_spy.call_args.kwargs["force_restart"] is True
    container = out.get_container(CONTAINER_NAME)
    fs = container.get_filesystem(ctx)
    assert (fs / str(CHARM_CERTIFICATES_FILE).lstrip("/")).read_text() == expected_cert


def test_no_ca_relation_does_not_force_restart(
    ctx: testing.Context,
    plan_spy: MagicMock,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test Pebble plan is called with force_restart=False when no CA relation exists."""
    state = create_state(relations=[authz_info_relation, oauth_relation])
    ctx.run(ctx.on.config_changed(), state)

    assert plan_spy.call_args.kwargs["force_restart"] is False


def test_receive_ca_cert_unchanged_does_not_force_restart(
    ctx: testing.Context,
    plan_spy: MagicMock,
    tmp_path: Path,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test Pebble plan is called with force_restart=False when container CA file is unchanged."""
    cert = "-----BEGIN CERTIFICATE-----\nTESTCA\n-----END CERTIFICATE-----"
    mounted_ca = tmp_path / "charm-receive-ca.pem"
    mounted_ca.write_text(cert)

    ca_relation = testing.Relation(
        endpoint=CERTIFICATE_TRANSFER_INTEGRATION_NAME,
        interface="certificate_transfer",
        remote_app_name="self-signed-certificates",
        remote_app_data={"certificates": json.dumps([cert])},
    )
    state = create_state(
        relations=[authz_info_relation, oauth_relation, ca_relation],
        mounts={
            "ca-cert": testing.Mount(location=str(CHARM_CERTIFICATES_FILE), source=mounted_ca)
        },
    )
    ctx.run(ctx.on.update_status(), state)

    assert plan_spy.call_args.kwargs["force_restart"] is False


def test_receive_ca_cert_failure_blocks_and_skips_plan(
    ctx: testing.Context,
    mocker: MockerFixture,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test container push failure reports BlockedStatus and skips Pebble planning."""
    mocker.patch("ops.Container.push", side_effect=OSError("disk full"))
    ca_relation = testing.Relation(
        endpoint=CERTIFICATE_TRANSFER_INTEGRATION_NAME,
        interface="certificate_transfer",
        remote_app_name="self-signed-certificates",
        remote_app_data={"certificates": json.dumps(["CERT-1"])},
    )
    state = create_state(relations=[authz_info_relation, oauth_relation, ca_relation])
    out = ctx.run(ctx.on.relation_changed(ca_relation), state)

    assert out.unit_status == BlockedStatus("Failed to update CA certificates, see logs")
    assert PEBBLE_SERVICE_NAME not in out.get_container(CONTAINER_NAME).plan.services


def test_receive_ca_cert_repushes_after_container_restart(
    ctx: testing.Context,
    plan_spy: MagicMock,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test CA file is re-pushed when workload container resets while relation persists."""
    cert = "-----BEGIN CERTIFICATE-----\nTESTCA\n-----END CERTIFICATE-----"

    ca_relation = testing.Relation(
        endpoint=CERTIFICATE_TRANSFER_INTEGRATION_NAME,
        interface="certificate_transfer",
        remote_app_name="self-signed-certificates",
        remote_app_data={"certificates": json.dumps([cert])},
    )
    state = create_state(relations=[authz_info_relation, oauth_relation, ca_relation])
    out = ctx.run(ctx.on.pebble_ready(state.get_container(CONTAINER_NAME)), state)

    assert plan_spy.call_args.kwargs["force_restart"] is True
    container = out.get_container(CONTAINER_NAME)
    fs = container.get_filesystem(ctx)
    assert (fs / str(CHARM_CERTIFICATES_FILE).lstrip("/")).read_text() == cert


@pytest.mark.parametrize(
    ("remote_app_data", "remote_units_data"),
    [
        ({"certificates": json.dumps(["OLD-CERT"])}, {}),
        ({}, {0: {"ca": "OLD-CERT"}}),
    ],
)
def test_receive_ca_cert_removed_deletes_file_and_restarts_service(
    ctx: testing.Context,
    plan_spy: MagicMock,
    tmp_path: Path,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    remote_app_data: dict[str, str],
    remote_units_data: dict[int, dict[str, str]],
) -> None:
    """Test breaking receive-ca-cert (v1 and v0) removes container CA file and restarts Pebble."""
    mounted_ca = tmp_path / "charm-receive-ca.pem"
    mounted_ca.write_text("OLD-CERT")

    ca_relation = testing.Relation(
        endpoint=CERTIFICATE_TRANSFER_INTEGRATION_NAME,
        interface="certificate_transfer",
        remote_app_name="self-signed-certificates",
        remote_app_data=remote_app_data,
        remote_units_data=remote_units_data,
    )
    state = create_state(
        relations=[authz_info_relation, oauth_relation, ca_relation],
        mounts={
            "ca-cert": testing.Mount(location=str(CHARM_CERTIFICATES_FILE), source=mounted_ca)
        },
    )
    out = ctx.run(ctx.on.relation_broken(ca_relation), state)

    assert plan_spy.call_args.kwargs["force_restart"] is True
    container = out.get_container(CONTAINER_NAME)
    fs = container.get_filesystem(ctx)
    assert not (fs / str(CHARM_CERTIFICATES_FILE).lstrip("/")).exists()


def test_listener_info_published_when_ready(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    listener_info_relation: testing.Relation,
) -> None:
    """Test leader publishes cluster-local grpc_url when all prerequisites are ready."""
    state = create_state(relations=[authz_info_relation, oauth_relation, listener_info_relation])
    out = ctx.run(ctx.on.relation_created(listener_info_relation), state)

    rel = out.get_relation(listener_info_relation.id)
    assert rel.local_app_data == {"grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"}


def test_listener_info_not_published_when_prerequisites_unready(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    listener_info_relation: testing.Relation,
) -> None:
    """Test listener-info databag stays empty when oauth prerequisite is missing."""
    state = create_state(relations=[authz_info_relation, listener_info_relation])
    out = ctx.run(ctx.on.relation_created(listener_info_relation), state)

    rel = out.get_relation(listener_info_relation.id)
    assert rel.local_app_data == {}


def test_listener_info_published_when_prerequisites_become_ready_later(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    listener_info_relation: testing.Relation,
) -> None:
    """Test grpc_url is published once prerequisites become ready on an existing relation."""
    empty_oauth = testing.Relation(
        endpoint=OAUTH_INTEGRATION_NAME,
        interface="oauth",
        remote_app_name="hydra",
        remote_app_data={},
    )
    initial_state = create_state(
        relations=[authz_info_relation, empty_oauth, listener_info_relation]
    )
    out_unready = ctx.run(ctx.on.relation_created(listener_info_relation), initial_state)
    assert out_unready.get_relation(listener_info_relation.id).local_app_data == {}

    ready_oauth = testing.Relation(
        id=empty_oauth.id,
        endpoint=OAUTH_INTEGRATION_NAME,
        interface="oauth",
        remote_app_name="hydra",
        remote_app_data=oauth_relation.remote_app_data,
    )
    ready_state = create_state(
        relations=[
            authz_info_relation,
            ready_oauth,
            out_unready.get_relation(listener_info_relation.id),
        ]
    )
    out_ready = ctx.run(ctx.on.relation_changed(ready_oauth), ready_state)

    rel = out_ready.get_relation(listener_info_relation.id)
    assert rel.local_app_data == {"grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"}


def test_listener_info_published_on_leader_elected(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    listener_info_relation: testing.Relation,
) -> None:
    """Test newly elected leader publishes grpc_url on existing relation."""
    state = create_state(relations=[authz_info_relation, oauth_relation, listener_info_relation])
    out = ctx.run(ctx.on.leader_elected(), state)

    rel = out.get_relation(listener_info_relation.id)
    assert rel.local_app_data == {"grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"}


def test_listener_info_cleared_on_oauth_relation_broken(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
    listener_info_relation: testing.Relation,
) -> None:
    """Test breaking oauth relation clears published grpc_url and stops workload."""
    state = create_state(
        relations=[authz_info_relation, oauth_relation, listener_info_relation],
    )
    planned_state = ctx.run(ctx.on.config_changed(), state)
    assert planned_state.get_relation(listener_info_relation.id).local_app_data == {
        "grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"
    }
    assert (
        planned_state.get_container(CONTAINER_NAME).service_statuses[PEBBLE_SERVICE_NAME]
        == pebble.ServiceStatus.ACTIVE
    )

    out = ctx.run(
        ctx.on.relation_broken(planned_state.get_relation(oauth_relation.id)),
        planned_state,
    )

    assert out.get_relation(listener_info_relation.id).local_app_data == {}
    assert (
        out.get_container(CONTAINER_NAME).service_statuses[PEBBLE_SERVICE_NAME]
        == pebble.ServiceStatus.INACTIVE
    )


def test_listener_info_cleared_on_info_relation_broken(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test breaking authorization-service-info clears published grpc_url."""
    listener_info_rel = testing.Relation(
        endpoint=AUTHORIZATION_SERVICE_LISTENER_INFO_INTEGRATION_NAME,
        interface="authorization_service_listener_info",
        remote_app_name="tenant-service",
        local_app_data={"grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"},
    )
    state = create_state(relations=[authz_info_relation, oauth_relation, listener_info_rel])
    out = ctx.run(ctx.on.relation_broken(authz_info_relation), state)

    rel = out.get_relation(listener_info_rel.id)
    assert rel.local_app_data == {}


def test_listener_info_not_cleared_by_non_leader_on_relation_broken(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test non-leader unit does not clear listener-info databag when prerequisite breaks."""
    listener_info_rel = testing.Relation(
        endpoint=AUTHORIZATION_SERVICE_LISTENER_INFO_INTEGRATION_NAME,
        interface="authorization_service_listener_info",
        remote_app_name="tenant-service",
        local_app_data={"grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"},
    )
    state = create_state(
        leader=False,
        relations=[authz_info_relation, oauth_relation, listener_info_rel],
    )
    out = ctx.run(ctx.on.relation_broken(oauth_relation), state)

    rel = out.get_relation(listener_info_rel.id)
    assert rel.local_app_data == {"grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"}


def test_listener_info_preserved_on_holistic_early_return(
    ctx: testing.Context,
    authz_info_relation: testing.Relation,
    oauth_relation: testing.Relation,
) -> None:
    """Test previously published grpc_url survives a transient early return in holistic handler."""
    listener_info_rel = testing.Relation(
        endpoint=AUTHORIZATION_SERVICE_LISTENER_INFO_INTEGRATION_NAME,
        interface="authorization_service_listener_info",
        remote_app_name="tenant-service",
        local_app_data={"grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"},
    )
    state = create_state(
        can_connect=False,
        relations=[authz_info_relation, oauth_relation, listener_info_rel],
    )
    out = ctx.run(ctx.on.update_status(), state)

    rel = out.get_relation(listener_info_rel.id)
    assert rel.local_app_data == {"grpc_url": f"{APP_NAME}.{MODEL_NAME}.svc:{GRPC_PORT}"}
