"""Apply bundled PostgreSQL migrations once, across all bot processes."""
from __future__ import annotations

import hashlib
from pathlib import Path

from bhawk.logging_setup import get_logger

logger = get_logger(__name__)
MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
MIGRATION_LOCK = 0x424841574B4D4947


def migration_body(source: str) -> str:
    """Remove the outer transaction wrapper used by the bundled SQL files."""
    lines = source.splitlines(keepends=True)
    statements = [i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith("--")]
    if statements and lines[statements[0]].strip().upper() == "BEGIN;":
        if lines[statements[-1]].strip().upper() != "COMMIT;":
            raise ValueError("Migration BEGIN must end with COMMIT.")
        lines[statements[0]] = ""
        lines[statements[-1]] = ""
    return "".join(lines)


async def apply_migrations(sql, directory: Path = MIGRATIONS_DIR) -> None:
    """Run pending files in order, recording each in the same transaction."""
    files = sorted(directory.glob("*.sql"))
    if not files:
        raise RuntimeError(f"No PostgreSQL migrations found in {directory}")
    async with sql._require_pool().acquire() as conn:
        for file in files:
            source = file.read_text(encoding="utf-8")
            checksum = hashlib.sha256(source.encode("utf-8")).hexdigest()
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock($1)", MIGRATION_LOCK)
                await conn.execute(
                    "CREATE TABLE IF NOT EXISTS bhawk_schema_migrations ("
                    "version TEXT PRIMARY KEY, checksum TEXT NOT NULL, "
                    "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
                )
                previous = await conn.fetchval(
                    "SELECT checksum FROM bhawk_schema_migrations WHERE version=$1", file.name
                )
                if previous is not None:
                    if previous != checksum:
                        raise RuntimeError(f"Applied migration changed: {file.name}")
                    continue
                await conn.execute(migration_body(source))
                await conn.execute(
                    "INSERT INTO bhawk_schema_migrations (version, checksum) VALUES ($1, $2)",
                    file.name, checksum,
                )
            logger.info("postgres_migration_applied", migration=file.name)
