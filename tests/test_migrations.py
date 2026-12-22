import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from bhawk.migrations import apply_migrations, migration_body


class Connection:
    def __init__(self):
        self.versions = {}
        self.scripts = []
        self.fail = False

    @asynccontextmanager
    async def transaction(self):
        before = self.versions.copy()
        try:
            yield
        except Exception:
            self.versions = before
            raise

    async def fetchval(self, query, name):
        return self.versions.get(name)

    async def execute(self, query, *args):
        if query.startswith("INSERT INTO bhawk_schema_migrations"):
            self.versions[args[0]] = args[1]
        elif "CREATE TABLE example" in query:
            if self.fail:
                raise RuntimeError("migration failed")
            self.scripts.append(query)


def test_migrations_run_once_and_detect_changes(tmp_path):
    async def run():
        file = tmp_path / "0001_example.sql"
        file.write_text("-- example\nBEGIN;\nCREATE TABLE example (id int);\nCOMMIT;\n", encoding="utf-8")
        conn = Connection()

        @asynccontextmanager
        async def acquire():
            yield conn

        sql = SimpleNamespace(_require_pool=lambda: SimpleNamespace(acquire=acquire))
        await apply_migrations(sql, tmp_path)
        await apply_migrations(sql, tmp_path)
        assert len(conn.scripts) == 1
        assert "BEGIN;" not in conn.scripts[0] and "COMMIT;" not in conn.scripts[0]
        file.write_text("CREATE TABLE example (id bigint);", encoding="utf-8")
        with pytest.raises(RuntimeError, match="Applied migration changed"):
            await apply_migrations(sql, tmp_path)

    asyncio.run(run())


def test_failed_migration_is_not_recorded(tmp_path):
    async def run():
        (tmp_path / "0001_example.sql").write_text("CREATE TABLE example (id int);", encoding="utf-8")
        conn = Connection()
        conn.fail = True

        @asynccontextmanager
        async def acquire():
            yield conn

        sql = SimpleNamespace(_require_pool=lambda: SimpleNamespace(acquire=acquire))
        with pytest.raises(RuntimeError, match="migration failed"):
            await apply_migrations(sql, tmp_path)
        assert not conn.versions
        conn.fail = False
        await apply_migrations(sql, tmp_path)
        assert len(conn.versions) == 1

    asyncio.run(run())


def test_incomplete_transaction_wrapper_is_rejected():
    with pytest.raises(ValueError):
        migration_body("BEGIN;\nCREATE TABLE example (id int);")
