# authorization-service-listener-info

Interface library for the `authorization_service_listener_info` Juju relation.

- **Provider (`authorization-service-listener`)**: publishes `grpc_url` (scheme-free `host:port`).
- **Requirer (e.g. `tenant-service`, `limit: 1`)**: publishes its Hydra OAuth2 `client_id` and reacts to `authorization_service_listener_info_changed` / `authorization_service_listener_info_removed`.

Add to a requirer charm's `pyproject.toml`:

```toml
dependencies = [
    "authorization-service-listener-info @ git+https://github.com/canonical/authorization-service-listener-operator@<commit>#subdirectory=interfaces/authorization_service_listener_info",
]
```
