# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Unit tests for the authorization_service_listener_info interface library."""

import ops
import pytest
from authorization_service_listener_info import (
    AuthorizationServiceListenerInfoProvider,
    AuthorizationServiceListenerInfoRequirer,
)
from ops import testing
from pydantic import ValidationError


class _ProviderCharm(ops.CharmBase):
    META = {
        "name": "provider-charm",
        "provides": {
            "authorization-service-listener-info": {
                "interface": "authorization_service_listener_info",
            }
        },
    }

    def __init__(self, framework: ops.Framework) -> None:
        super().__init__(framework)
        self.provider = AuthorizationServiceListenerInfoProvider(self)
        self.events: list[str] = []
        self.framework.observe(self.provider.on.ready, self._on_ready)

    def _on_ready(self, _: ops.EventBase) -> None:
        self.events.append("ready")


class _RequirerCharm(ops.CharmBase):
    META = {
        "name": "requirer-charm",
        "requires": {
            "authorization-service-listener-info": {
                "interface": "authorization_service_listener_info",
                "limit": 1,
            }
        },
    }

    def __init__(self, framework: ops.Framework) -> None:
        super().__init__(framework)
        self.requirer = AuthorizationServiceListenerInfoRequirer(self)
        self.events: list[str] = []
        self.framework.observe(
            self.requirer.on.authorization_service_listener_info_changed,
            self._on_changed,
        )
        self.framework.observe(
            self.requirer.on.authorization_service_listener_info_removed,
            self._on_removed,
        )

    def _on_changed(self, _: ops.EventBase) -> None:
        self.events.append("changed")

    def _on_removed(self, _: ops.EventBase) -> None:
        self.events.append("removed")


def test_provider_emits_ready_on_relation_created() -> None:
    ctx = testing.Context(_ProviderCharm, meta=_ProviderCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="tenant-service",
    )
    with ctx(ctx.on.relation_created(rel), testing.State(leader=True, relations=[rel])) as mgr:
        mgr.run()
        assert mgr.charm.events == ["ready"]


def test_provider_writes_grpc_url_to_all_relations() -> None:
    ctx = testing.Context(_ProviderCharm, meta=_ProviderCharm.META)
    rel1 = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="tenant-service",
    )
    rel2 = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="hook-service",
    )
    with ctx(ctx.on.config_changed(), testing.State(leader=True, relations=[rel1, rel2])) as mgr:
        mgr.charm.provider.update_relations_app_data(
            grpc_url="authorization-service-listener.testing.svc:9091"
        )
        out = mgr.run()

    expected = {"grpc_url": "authorization-service-listener.testing.svc:9091"}
    assert out.get_relation(rel1.id).local_app_data == expected
    assert out.get_relation(rel2.id).local_app_data == expected


def test_provider_non_leader_does_not_write_or_clear() -> None:
    ctx = testing.Context(_ProviderCharm, meta=_ProviderCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="tenant-service",
        local_app_data={"grpc_url": "authorization-service-listener.testing.svc:9091"},
    )
    with ctx(ctx.on.config_changed(), testing.State(leader=False, relations=[rel])) as mgr:
        mgr.charm.provider.update_relations_app_data(grpc_url="other.testing.svc:9091")
        mgr.charm.provider.clear_relations_app_data()
        out = mgr.run()

    assert out.get_relation(rel.id).local_app_data == {
        "grpc_url": "authorization-service-listener.testing.svc:9091"
    }


def test_provider_leader_clears_relations_app_data() -> None:
    ctx = testing.Context(_ProviderCharm, meta=_ProviderCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="tenant-service",
        local_app_data={"grpc_url": "authorization-service-listener.testing.svc:9091"},
    )
    with ctx(ctx.on.config_changed(), testing.State(leader=True, relations=[rel])) as mgr:
        mgr.charm.provider.clear_relations_app_data()
        out = mgr.run()

    assert out.get_relation(rel.id).local_app_data == {}


def test_provider_validation_errors() -> None:
    ctx = testing.Context(_ProviderCharm, meta=_ProviderCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="tenant-service",
    )
    with ctx(ctx.on.config_changed(), testing.State(leader=True, relations=[rel])) as mgr:
        with pytest.raises(ValidationError):
            mgr.charm.provider.update_relations_app_data(grpc_url="   ")


def test_requirer_reads_grpc_url_and_emits_changed() -> None:
    ctx = testing.Context(_RequirerCharm, meta=_RequirerCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="authorization-service-listener",
        remote_app_data={"grpc_url": "authorization-service-listener.testing.svc:9091"},
    )
    with ctx(ctx.on.relation_changed(rel), testing.State(leader=True, relations=[rel])) as mgr:
        assert mgr.charm.requirer.is_ready() is True
        assert (
            mgr.charm.requirer.get_grpc_url() == "authorization-service-listener.testing.svc:9091"
        )
        mgr.run()
        assert mgr.charm.events == ["changed"]


def test_requirer_writes_and_clears_client_id() -> None:
    ctx = testing.Context(_RequirerCharm, meta=_RequirerCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="authorization-service-listener",
    )
    with ctx(ctx.on.config_changed(), testing.State(leader=True, relations=[rel])) as mgr:
        mgr.charm.requirer.update_relation_app_data(client_id="tenant-client-id")
        out_written = mgr.run()
    assert out_written.get_relation(rel.id).local_app_data == {"client_id": "tenant-client-id"}

    with ctx(ctx.on.config_changed(), out_written) as mgr:
        mgr.charm.requirer.clear_relation_app_data()
        out_cleared = mgr.run()
    assert out_cleared.get_relation(rel.id).local_app_data == {}


def test_requirer_emits_removed_on_relation_broken() -> None:
    ctx = testing.Context(_RequirerCharm, meta=_RequirerCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="authorization-service-listener",
    )
    with ctx(ctx.on.relation_broken(rel), testing.State(leader=True, relations=[rel])) as mgr:
        mgr.run()
        assert mgr.charm.events == ["removed"]


def test_requirer_emits_removed_when_provider_clears_data() -> None:
    ctx = testing.Context(_RequirerCharm, meta=_RequirerCharm.META)
    cleared_rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="authorization-service-listener",
        remote_app_data={},
    )
    with ctx(
        ctx.on.relation_changed(cleared_rel),
        testing.State(leader=True, relations=[cleared_rel]),
    ) as manager:
        assert manager.charm.requirer.is_ready() is False
        assert manager.charm.requirer.get_grpc_url() is None
        manager.run()
        assert manager.charm.events == ["removed"]


def test_requirer_returns_none_when_relation_missing() -> None:
    ctx = testing.Context(_RequirerCharm, meta=_RequirerCharm.META)
    with ctx(ctx.on.config_changed(), testing.State(leader=True)) as manager:
        assert manager.charm.requirer.is_ready() is False
        assert manager.charm.requirer.get_grpc_url() is None
        manager.run()


def test_requirer_rejects_invalid_provider_data() -> None:
    ctx = testing.Context(_RequirerCharm, meta=_RequirerCharm.META)
    invalid_rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="authorization-service-listener",
        remote_app_data={"grpc_url": "   "},
    )
    with ctx(
        ctx.on.relation_changed(invalid_rel),
        testing.State(leader=True, relations=[invalid_rel]),
    ) as manager:
        assert manager.charm.requirer.is_ready() is False
        assert manager.charm.requirer.get_grpc_url() is None
        manager.run()
        assert manager.charm.events == ["removed"]


def test_requirer_non_leader_does_not_write_or_clear() -> None:
    ctx = testing.Context(_RequirerCharm, meta=_RequirerCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="authorization-service-listener",
        local_app_data={"client_id": "keep-me"},
    )
    with ctx(ctx.on.config_changed(), testing.State(leader=False, relations=[rel])) as manager:
        manager.charm.requirer.update_relation_app_data(client_id="ignored")
        manager.charm.requirer.clear_relation_app_data()
        out = manager.run()

    assert out.get_relation(rel.id).local_app_data == {"client_id": "keep-me"}


def test_requirer_rejects_invalid_client_id() -> None:
    ctx = testing.Context(_RequirerCharm, meta=_RequirerCharm.META)
    rel = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="authorization-service-listener",
    )
    with ctx(ctx.on.config_changed(), testing.State(leader=True, relations=[rel])) as manager:
        with pytest.raises(ValidationError):
            manager.charm.requirer.update_relation_app_data(client_id="   ")


def test_requirer_multiple_relations_does_not_crash() -> None:
    meta = {
        "name": "requirer-charm",
        "requires": {
            "authorization-service-listener-info": {
                "interface": "authorization_service_listener_info",
            }
        },
    }
    ctx = testing.Context(_RequirerCharm, meta=meta)
    rel1 = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="listener-1",
        remote_app_data={"grpc_url": "listener-1.testing.svc:9091"},
    )
    rel2 = testing.Relation(
        endpoint="authorization-service-listener-info",
        interface="authorization_service_listener_info",
        remote_app_name="listener-2",
        remote_app_data={"grpc_url": "listener-2.testing.svc:9091"},
    )
    with ctx(
        ctx.on.relation_changed(rel1),
        testing.State(leader=True, relations=[rel1, rel2]),
    ) as manager:
        assert manager.charm.requirer.get_grpc_url() == "listener-1.testing.svc:9091"
        manager.run()
        assert manager.charm.events == ["changed"]
