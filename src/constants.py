# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Constants for the Authorization Service Listener Operator."""

from pathlib import Path

CONTAINER_NAME = "listener"
OTEL_SERVICE_NAME = "authorization-service-listener"

AUTHORIZATION_SERVICE_INFO_INTEGRATION_NAME = "authorization-service-info"
AUTHORIZATION_SERVICE_LISTENER_INFO_INTEGRATION_NAME = "authorization-service-listener-info"
KAFKA_INTEGRATION_NAME = "kafka"
OAUTH_INTEGRATION_NAME = "oauth"
CERTIFICATE_TRANSFER_INTEGRATION_NAME = "receive-ca-cert"
METRICS_INTEGRATION_NAME = "metrics-endpoint"
GRAFANA_INTEGRATION_NAME = "grafana-dashboard"
LOGGING_INTEGRATION_NAME = "logging"
TRACING_INTEGRATION_NAME = "tracing"

CERTIFICATES_PATH = Path("/etc/ssl/certs/")
CHARM_CERTIFICATES_FILE = CERTIFICATES_PATH / "charm-receive-ca.pem"

OAUTH_GRANT_TYPES = ["client_credentials"]
OAUTH_SCOPES = "openid"

STANDALONE_INGESTION_MODE = "standalone"
VALID_INGESTION_MODES = frozenset({STANDALONE_INGESTION_MODE})
