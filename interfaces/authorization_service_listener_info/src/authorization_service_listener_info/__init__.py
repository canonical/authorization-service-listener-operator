# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Interface library for sharing authorization-service-listener's gRPC endpoint and caller IDs.

Downstream services (such as tenant-service) call authorization-service-listener over gRPC
(``PermissionIngestionService/IngestPermissionUpdate``). This relation lets the listener
advertise its ``grpc_url`` without exposing sensitive internal database credentials from
``authorization-service-info``, and lets requirers advertise their Hydra OAuth2 ``client_id``.
"""

import logging

from ops.charm import CharmBase, RelationBrokenEvent, RelationChangedEvent, RelationCreatedEvent
from ops.framework import EventBase, EventSource, Object, ObjectEvents
from pydantic import BaseModel, ConfigDict, Field, ValidationError

RELATION_NAME = "authorization-service-listener-info"
INTERFACE_NAME = "authorization_service_listener_info"

logger = logging.getLogger(__name__)


class ProviderData(BaseModel):
    """Data published by authorization-service-listener into the relation databag."""

    model_config = ConfigDict(str_strip_whitespace=True)

    grpc_url: str = Field(min_length=1)


class RequirerData(BaseModel):
    """Data published by a requirer charm into the relation databag."""

    model_config = ConfigDict(str_strip_whitespace=True)

    client_id: str = Field(min_length=1)


class AuthorizationServiceListenerInfoReadyEvent(EventBase):
    """Event emitted when the relation is created (provider) or provider data is updated (requirer)."""


class AuthorizationServiceListenerInfoRemovedEvent(EventBase):
    """Event emitted when the relation is removed or provider data is no longer available."""


class AuthorizationServiceListenerInfoProviderEvents(ObjectEvents):
    """Events for AuthorizationServiceListenerInfoProvider."""

    ready = EventSource(AuthorizationServiceListenerInfoReadyEvent)


class AuthorizationServiceListenerInfoRequirerEvents(ObjectEvents):
    """Events for AuthorizationServiceListenerInfoRequirer."""

    authorization_service_listener_info_changed = EventSource(
        AuthorizationServiceListenerInfoReadyEvent
    )
    authorization_service_listener_info_removed = EventSource(
        AuthorizationServiceListenerInfoRemovedEvent
    )


class AuthorizationServiceListenerInfoProvider(Object):
    """Provider side of the authorization-service-listener-info relation."""

    on = AuthorizationServiceListenerInfoProviderEvents()

    def __init__(self, charm: CharmBase, relation_name: str = RELATION_NAME) -> None:
        super().__init__(charm, relation_name)
        self._charm = charm
        self._relation_name = relation_name

        self.framework.observe(
            self._charm.on[relation_name].relation_created,
            self._on_relation_created,
        )

    def _on_relation_created(self, _event: RelationCreatedEvent) -> None:
        self.on.ready.emit()

    def update_relations_app_data(self, grpc_url: str) -> None:
        """Write grpc_url into all active relation databags."""
        if not self._charm.unit.is_leader():
            return

        data = ProviderData(grpc_url=grpc_url)
        for relation in self._charm.model.relations.get(self._relation_name, []):
            relation.data[self._charm.app].update(data.model_dump())

    def clear_relations_app_data(self) -> None:
        """Clear published data from all active relation databags."""
        if not self._charm.unit.is_leader():
            return

        for relation in self._charm.model.relations.get(self._relation_name, []):
            relation.data[self._charm.app].clear()


class AuthorizationServiceListenerInfoRequirer(Object):
    """Requirer side of the authorization-service-listener-info relation."""

    on = AuthorizationServiceListenerInfoRequirerEvents()

    def __init__(self, charm: CharmBase, relation_name: str = RELATION_NAME) -> None:
        super().__init__(charm, relation_name)
        self._charm = charm
        self._relation_name = relation_name

        self.framework.observe(
            self._charm.on[relation_name].relation_changed,
            self._on_relation_changed,
        )
        self.framework.observe(
            self._charm.on[relation_name].relation_broken,
            self._on_relation_broken,
        )

    def _on_relation_changed(self, _event: RelationChangedEvent) -> None:
        if self.is_ready():
            self.on.authorization_service_listener_info_changed.emit()
        else:
            self.on.authorization_service_listener_info_removed.emit()

    def _on_relation_broken(self, _event: RelationBrokenEvent) -> None:
        self.on.authorization_service_listener_info_removed.emit()

    def update_relation_app_data(self, client_id: str) -> None:
        """Write client_id into active relation databag(s)."""
        if not self._charm.unit.is_leader():
            return

        data = RequirerData(client_id=client_id)
        for relation in self._charm.model.relations.get(self._relation_name, []):
            relation.data[self._charm.app].update(data.model_dump())

    def clear_relation_app_data(self) -> None:
        """Clear published client_id from active relation databag(s)."""
        if not self._charm.unit.is_leader():
            return

        for relation in self._charm.model.relations.get(self._relation_name, []):
            relation.data[self._charm.app].clear()

    def is_ready(self) -> bool:
        """Return True if the relation exists and contains valid provider data."""
        return self.get_provider_data() is not None

    def get_provider_data(self) -> ProviderData | None:
        """Return parsed ProviderData, or None if unavailable or invalid."""
        relations = self._charm.model.relations.get(self._relation_name, [])
        if not relations:
            return None
        if len(relations) > 1:
            logger.warning(
                "Multiple %s relations found (%d); using the first relation",
                self._relation_name,
                len(relations),
            )
        relation = relations[0]
        if not relation.app:
            return None
        raw = dict(relation.data.get(relation.app, {}))
        if not raw:
            return None
        try:
            return ProviderData(**raw)
        except ValidationError as exc:
            logger.warning(
                "Invalid data in %s relation databag: %s",
                self._relation_name,
                exc.errors(),
            )
            return None

    def get_grpc_url(self) -> str | None:
        """Return authorization-service-listener's gRPC URL, or None if unavailable."""
        data = self.get_provider_data()
        return data.grpc_url if data else None
