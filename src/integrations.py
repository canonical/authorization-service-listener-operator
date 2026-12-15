# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Integration helpers for Authorization Service Listener Operator."""

import json
import logging
from dataclasses import dataclass
from functools import cached_property

import ops
from charmlibs.interfaces.oauth import ClientConfig, DataValidationError, OAuthRequirer
from charms.certificate_transfer_interface.v1.certificate_transfer import (
    CertificateTransferRequires,
)

from constants import (
    CERTIFICATE_TRANSFER_INTEGRATION_NAME,
    OAUTH_GRANT_TYPES,
    OAUTH_INTEGRATION_NAME,
    OAUTH_SCOPES,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class OAuthJwksData:
    """OAuth provider JWKS configuration for the listener workload."""

    jwks_url: str = ""

    @property
    def is_ready(self) -> bool:
        """True when a non-empty JWKS endpoint URL is available."""
        return bool(self.jwks_url)

    def to_env_vars(self) -> dict[str, str]:
        """Convert OAuth JWKS settings to workload environment variables."""
        if not self.is_ready:
            return {}
        return {"EXTAUTHZ_JWK_SET_URL": self.jwks_url}


class OAuthIntegration:
    """Coordinates the OAuth relation and maps provider JWKS info to workload env vars."""

    def __init__(
        self,
        charm: ops.CharmBase,
        relation_name: str = OAUTH_INTEGRATION_NAME,
    ) -> None:
        self._charm = charm
        self._relation_name = relation_name
        self.requirer = OAuthRequirer(
            charm,
            client_config=ClientConfig(
                redirect_uri=None,
                grant_types=OAUTH_GRANT_TYPES,
                scope=OAUTH_SCOPES,
            ),
            relation_name=relation_name,
        )

    @cached_property
    def data(self) -> OAuthJwksData:
        """OAuth provider JWKS URL loaded once per hook when client and provider info are ready."""
        if not self.requirer.is_client_created():
            return OAuthJwksData()

        try:
            provider_info = self.requirer.get_provider_info()
        except (DataValidationError, ops.ModelError, KeyError) as exc:
            # KeyError guards against a readable secret missing the expected "secret" key.
            logger.warning("OAuth provider info is not ready yet: %s", exc)
            return OAuthJwksData()

        if not provider_info or not provider_info.jwks_endpoint:
            return OAuthJwksData()

        return OAuthJwksData(jwks_url=provider_info.jwks_endpoint)

    @cached_property
    def _jwt_access_token_disabled(self) -> bool:
        """True when the OAuth provider explicitly publishes jwt_access_token=false."""
        relation = self._charm.model.get_relation(self._relation_name)
        if not relation or not relation.app:
            return False
        try:
            raw_value = relation.data.get(relation.app, {}).get("jwt_access_token")
        except ops.ModelError as exc:
            logger.warning("Failed to read oauth relation data: %s", exc)
            return False
        if raw_value is None:
            return False
        normalized = str(raw_value).strip().strip('"').strip().lower()
        return normalized in {"false", "0", "no", "f", "n", "off"}

    def is_jwt_access_token_disabled(self) -> bool:
        """Return True when the OAuth provider explicitly publishes jwt_access_token=false."""
        return self._jwt_access_token_disabled

    def is_ready(self) -> bool:
        """Return True when the OAuth relation is present and provides a JWKS URL."""
        relation = self._charm.model.get_relation(self._relation_name)
        if not relation or self.is_jwt_access_token_disabled():
            return False
        return self.data.is_ready

    def to_env_vars(self) -> dict[str, str]:
        """Return workload environment variables for OAuth JWKS verification."""
        return self.data.to_env_vars()


def _decode_v0_ca(raw_ca: str, unit_name: str) -> str | None:
    """Decode a raw or JSON-quoted v0 certificate_transfer `ca` value."""
    stripped = raw_ca.strip()
    if stripped.startswith('"'):
        try:
            stripped = json.loads(stripped).strip()
        except json.JSONDecodeError:
            logger.warning("Ignoring malformed JSON CA from %s", unit_name)
            return None
    return stripped or None


@dataclass(frozen=True, slots=True)
class TLSCertificates:
    """Data source for trusted CA certificates received via certificate_transfer."""

    ca_bundle: str

    @classmethod
    def load(cls, requirer: CertificateTransferRequires) -> "TLSCertificates":
        """Fetch CA certificates from all active receive-ca-cert integrations (v1 with v0 fallback)."""
        certs: set[str] = set()
        for relation in requirer.charm.model.relations.get(
            CERTIFICATE_TRANSFER_INTEGRATION_NAME, []
        ):
            if not relation.active:
                continue

            v1_certs = {
                cert.strip() for cert in requirer.get_all_certificates(relation.id) if cert.strip()
            }
            if v1_certs:
                certs.update(v1_certs)
                continue

            # Fall back to v0 unit data via relation.data rather than relation.units:
            # CertificateTransferRequires._get_relation_data() pops a unit from
            # relation.units when the app databag has no v1 certificates, and
            # already runs inside _on_relation_changed before certificate_set_updated.
            for entity, data in relation.data.items():
                if not isinstance(entity, ops.Unit) or entity == requirer.charm.unit:
                    continue
                if raw_ca := data.get("ca"):
                    if decoded := _decode_v0_ca(raw_ca, entity.name):
                        certs.add(decoded)

        return cls(ca_bundle="\n".join(sorted(certs)))
