"""The production wiring builds, and it sends policy decisions to the real audit chain."""

from __future__ import annotations

import pytest

from relay.api.deps import ApiServices
from relay.bootstrap import create_app, default_services
from relay.config import get_settings
from relay.core.audit.writer import policy_audit_hook
from relay.db.session import get_engine


def test_default_services_use_the_hash_chain_and_every_connector() -> None:
    services = default_services()
    assert services.policy.audit is policy_audit_hook
    assert {"assets", "access", "payroll", "notify"} <= set(services.connectors)
    assert services.faults is not None
    assert services.engine is None


@pytest.mark.db
def test_create_app_publishes_the_routes(db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # It registers the workflows, so it must never run on a developer's own database.
    monkeypatch.setenv("DATABASE_URL", db_url)
    for cached in (get_settings, get_engine):
        cached.cache_clear()
    app = create_app()
    services: ApiServices = app.state.services
    assert services.config.app.demo_mode is True
    assert "/api/v1/tasks/{task_id}/decide" in app.openapi()["paths"]
    monkeypatch.undo()
    get_settings.cache_clear()
    get_engine.cache_clear()
