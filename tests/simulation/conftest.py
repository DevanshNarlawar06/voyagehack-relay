"""A seeded database per test, cloned from one template so that it takes a moment, not seconds."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from relay.db.migrate import upgrade
from relay.seeding.generate import read
from relay.seeding.load import load
from tests.conftest import _admin_engine
from tests.simulation.journey import Journey


@pytest.fixture(scope="session")
def seeded_template(db_url: str) -> Iterator[str]:
    """A migrated database with the synthetic people in it, which nothing connects to."""
    name = f"relay_template_{uuid.uuid4().hex[:8]}"
    admin = _admin_engine()
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(db_url).set(database=name).render_as_string(False)
    try:
        upgrade("head", url=url)
        engine = create_engine(url)
        with sessionmaker(bind=engine).begin() as session:
            load(session, read())
        engine.dispose()
        yield name
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture()
def journey(db_url: str, seeded_template: str, tmp_path: Path) -> Iterator[Journey]:
    """Relay and the simulated systems, both of their own for this test."""
    name = f"relay_journey_{uuid.uuid4().hex[:8]}"
    admin = _admin_engine()
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE "{seeded_template}"'))
    engine = create_engine(make_url(db_url).set(database=name), pool_size=10)
    try:
        yield Journey(engine, tmp_path)
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
