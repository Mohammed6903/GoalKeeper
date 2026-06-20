"""Shared fixtures. `store` is parametrized over both backends so every persistence test
runs identically against SQLite (tmp file) and MongoDB (mongomock)."""

from __future__ import annotations

import mongomock
import pytest

from goalkeeper.store.db import SQLiteStore
from goalkeeper.store.mongo import MongoStore


@pytest.fixture(params=["sqlite", "mongo"])
def store(request, tmp_path):
    if request.param == "sqlite":
        return SQLiteStore(tmp_path / "gk.db")
    return MongoStore(client=mongomock.MongoClient(), dbname="test")
