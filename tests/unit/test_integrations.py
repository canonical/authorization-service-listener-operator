# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Unit tests for OAuth integration helper."""

import json
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import ops
import pytest
from charmlibs.interfaces.oauth import DataValidationError
from pytest_mock import MockerFixture

from integrations import OAuthIntegration, OAuthJwksData, TLSCertificates


def test_oauth_jwks_data_ready() -> None:
    """Test OAuthJwksData exposes EXTAUTHZ_JWK_SET_URL when ready."""
    data = OAuthJwksData(jwks_url="https://hydra.internal/.well-known/jwks.json")
    assert data.is_ready is True
    assert data.to_env_vars() == {
        "EXTAUTHZ_JWK_SET_URL": "https://hydra.internal/.well-known/jwks.json"
    }


def test_oauth_jwks_data_empty() -> None:
    """Test OAuthJwksData returns empty dict when jwks_url is empty."""
    data = OAuthJwksData()
    assert data.is_ready is False
    assert data.to_env_vars() == {}


def test_oauth_integration_not_ready_without_relation(mocker: MockerFixture) -> None:
    """Test OAuthIntegration returns not ready when no oauth relation exists."""
    charm = MagicMock()
    charm.model.get_relation.return_value = None
    mock_requirer = MagicMock()
    mock_requirer.is_client_created.return_value = True
    mock_requirer.get_provider_info.return_value = SimpleNamespace(
        jwks_endpoint="https://hydra.internal/.well-known/jwks.json"
    )
    mocker.patch("integrations.OAuthRequirer", return_value=mock_requirer)

    integration = OAuthIntegration(charm)
    assert integration.is_ready() is False
    mock_requirer.get_provider_info.assert_not_called()


def test_oauth_integration_not_ready_without_client(mocker: MockerFixture) -> None:
    """Test OAuthIntegration returns not ready when client is not yet created."""
    charm = MagicMock()
    charm.model.get_relation.return_value = MagicMock()
    mock_requirer = MagicMock()
    mock_requirer.is_client_created.return_value = False
    mocker.patch("integrations.OAuthRequirer", return_value=mock_requirer)

    integration = OAuthIntegration(charm)
    assert integration.is_ready() is False
    assert integration.to_env_vars() == {}


@pytest.mark.parametrize("provider_info", [None, SimpleNamespace(jwks_endpoint="")])
def test_oauth_integration_not_ready_without_jwks_endpoint(
    mocker: MockerFixture, provider_info: SimpleNamespace | None
) -> None:
    """Test OAuthIntegration returns not ready when provider info or jwks_endpoint is empty."""
    charm = MagicMock()
    charm.model.get_relation.return_value = MagicMock()
    mock_requirer = MagicMock()
    mock_requirer.is_client_created.return_value = True
    mock_requirer.get_provider_info.return_value = provider_info
    mocker.patch("integrations.OAuthRequirer", return_value=mock_requirer)

    integration = OAuthIntegration(charm)
    assert integration.is_ready() is False
    assert integration.to_env_vars() == {}


@pytest.mark.parametrize(
    "exc",
    [
        DataValidationError("invalid schema"),
        ops.SecretNotFoundError("secret not found"),
        ops.ModelError("model error"),
        KeyError("secret"),
    ],
)
def test_oauth_integration_handles_provider_errors(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture, exc: Exception
) -> None:
    """Test OAuthIntegration catches DataValidationError, ModelError, and KeyError at warning."""
    charm = MagicMock()
    charm.model.get_relation.return_value = MagicMock()
    mock_requirer = MagicMock()
    mock_requirer.is_client_created.return_value = True
    mock_requirer.get_provider_info.side_effect = exc
    mocker.patch("integrations.OAuthRequirer", return_value=mock_requirer)

    integration = OAuthIntegration(charm)
    with caplog.at_level(logging.WARNING):
        assert integration.is_ready() is False
        assert integration.to_env_vars() == {}
    assert any(
        record.levelno == logging.WARNING
        and "OAuth provider info is not ready yet" in record.message
        for record in caplog.records
    )


@pytest.mark.parametrize(
    ("app_data", "expected_disabled"),
    [
        ({}, False),
        ({"jwt_access_token": "true"}, False),
        ({"jwt_access_token": "True"}, False),
        ({"jwt_access_token": "false"}, True),
        ({"jwt_access_token": "False"}, True),
        ({"jwt_access_token": '"false"'}, True),
        ({"jwt_access_token": "0"}, True),
    ],
)
def test_oauth_integration_jwt_access_token_disabled(
    mocker: MockerFixture, app_data: dict[str, str], expected_disabled: bool
) -> None:
    """Test is_jwt_access_token_disabled only flags an explicit false in raw relation data."""
    relation = MagicMock()
    relation.app = MagicMock()
    relation.data = {relation.app: app_data}
    charm = MagicMock()
    charm.model.get_relation.return_value = relation
    mock_requirer = MagicMock()
    mock_requirer.is_client_created.return_value = True
    mock_requirer.get_provider_info.return_value = SimpleNamespace(
        jwks_endpoint="https://hydra.internal/.well-known/jwks.json"
    )
    mocker.patch("integrations.OAuthRequirer", return_value=mock_requirer)

    integration = OAuthIntegration(charm)
    assert integration.is_jwt_access_token_disabled() is expected_disabled
    assert integration.is_ready() is (not expected_disabled)


def test_oauth_integration_jwt_access_token_disabled_handles_model_error(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    """Test is_jwt_access_token_disabled logs a warning and returns False on ModelError."""
    relation = MagicMock()
    relation.app = MagicMock()
    relation.data.get.side_effect = ops.ModelError("permission denied")
    charm = MagicMock()
    charm.model.get_relation.return_value = relation
    mocker.patch("integrations.OAuthRequirer", return_value=MagicMock())

    integration = OAuthIntegration(charm)
    with caplog.at_level(logging.WARNING):
        assert integration.is_jwt_access_token_disabled() is False
    assert any(
        record.levelno == logging.WARNING
        and "Failed to read oauth relation data" in record.message
        for record in caplog.records
    )


def test_oauth_integration_jwt_access_token_disabled_without_relation(
    mocker: MockerFixture,
) -> None:
    """Test is_jwt_access_token_disabled returns False when no oauth relation exists."""
    charm = MagicMock()
    charm.model.get_relation.return_value = None
    mocker.patch("integrations.OAuthRequirer", return_value=MagicMock())

    integration = OAuthIntegration(charm)
    assert integration.is_jwt_access_token_disabled() is False


def test_oauth_integration_ready_returns_jwks_env(mocker: MockerFixture) -> None:
    """Test OAuthIntegration maps jwks_endpoint to EXTAUTHZ_JWK_SET_URL when ready."""
    charm = MagicMock()
    charm.model.get_relation.return_value = MagicMock()
    mock_requirer = MagicMock()
    mock_requirer.is_client_created.return_value = True
    mock_requirer.get_provider_info.return_value = SimpleNamespace(
        jwks_endpoint="https://hydra.internal/.well-known/jwks.json"
    )
    mocker.patch("integrations.OAuthRequirer", return_value=mock_requirer)

    integration = OAuthIntegration(charm)
    assert integration.is_ready() is True
    assert integration.to_env_vars() == {
        "EXTAUTHZ_JWK_SET_URL": "https://hydra.internal/.well-known/jwks.json"
    }


def test_tls_certificates_load_combines_v1_and_v0() -> None:
    """Test TLSCertificates.load merges v1 and v0 across relations, ignoring local/inactive/stale."""
    own_unit = MagicMock(spec=ops.Unit)
    own_unit.name = "authorization-service-listener/0"
    unit_with_raw_ca = MagicMock(spec=ops.Unit)
    unit_with_raw_ca.name = "ca-v0/0"
    unit_with_json_ca = MagicMock(spec=ops.Unit)
    unit_with_json_ca.name = "ca-v0/1"
    unit_without_ca = MagicMock(spec=ops.Unit)
    unit_without_ca.name = "ca-v0/2"
    stale_v0_unit = MagicMock(spec=ops.Unit)
    stale_v0_unit.name = "ca-v1/0"
    remote_app = MagicMock(spec=ops.Application)

    v1_relation = MagicMock(id=1, active=True)
    v1_relation.data = {stale_v0_unit: {"ca": "STALE-V0-CA"}}

    v0_relation = MagicMock(id=2, active=True)
    v0_relation.data = {
        remote_app: {},
        own_unit: {"ca": "OWN-UNIT-CA"},
        unit_with_raw_ca: {"ca": "CERT-B\n"},
        unit_with_json_ca: {"ca": "  " + json.dumps("CERT-D\nLINE2")},
        unit_without_ca: {},
    }

    inactive_relation = MagicMock(id=3, active=False)
    inactive_relation.data = {MagicMock(spec=ops.Unit): {"ca": "INACTIVE-CA"}}

    requirer = MagicMock()
    requirer.charm.unit = own_unit
    requirer.get_all_certificates.side_effect = lambda rel_id: (
        {"CERT-C", "CERT-A", "CERT-B"} if rel_id == 1 else set()
    )
    requirer.charm.model.relations.get.return_value = [v1_relation, v0_relation, inactive_relation]

    result = TLSCertificates.load(requirer)
    assert result.ca_bundle == "CERT-A\nCERT-B\nCERT-C\nCERT-D\nLINE2"


def test_tls_certificates_load_ignores_malformed_json_v0_ca(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test TLSCertificates.load logs a warning and skips malformed JSON-encoded v0 ca data."""
    bad_unit = MagicMock(spec=ops.Unit)
    bad_unit.name = "ca-provider/0"
    v1_relation = MagicMock(id=1, active=True)
    v0_relation = MagicMock(id=2, active=True)
    v0_relation.data = {bad_unit: {"ca": '"unterminated-json'}}

    requirer = MagicMock()
    requirer.get_all_certificates.side_effect = lambda rel_id: {"CERT-A"} if rel_id == 1 else set()
    requirer.charm.model.relations.get.return_value = [v1_relation, v0_relation]

    with caplog.at_level(logging.WARNING):
        result = TLSCertificates.load(requirer)

    assert result.ca_bundle == "CERT-A"
    assert any(
        record.levelno == logging.WARNING and "Ignoring malformed JSON CA" in record.message
        for record in caplog.records
    )


def test_tls_certificates_load_empty() -> None:
    """Test TLSCertificates.load returns empty bundle when no certificates exist."""
    requirer = MagicMock()
    requirer.get_all_certificates.return_value = set()
    requirer.charm.model.relations.get.return_value = []

    result = TLSCertificates.load(requirer)
    assert result.ca_bundle == ""
