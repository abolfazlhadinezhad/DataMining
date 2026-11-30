"""Parameterized SQLite catalog; transactions never retain an open connection."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from uuid import uuid4

from .migrations import migrate_preprocessing
from .files import StorageError


class SelectionConflict(StorageError):
    """A stale session must not overwrite a newer durable preference."""


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY CHECK(length(id)=36),
    name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 200),
    description TEXT NOT NULL DEFAULT '' CHECK(length(description)<=5000),
    source_type TEXT NOT NULL CHECK(source_type IN ('builtin_nhanes','uploaded')),
    original_filename TEXT NOT NULL,
    original_format TEXT NOT NULL CHECK(original_format IN ('csv','xlsx')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK(row_count>0),
    column_count INTEGER NOT NULL CHECK(column_count>0),
    file_size_bytes INTEGER NOT NULL CHECK(file_size_bytes>0),
    sha256 TEXT NOT NULL CHECK(length(sha256)=64),
    canonical_columns_json TEXT NOT NULL,
    column_mapping_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    storage_path TEXT NOT NULL UNIQUE,
    is_builtin INTEGER NOT NULL CHECK(is_builtin IN (0,1)),
    schema_version INTEGER NOT NULL DEFAULT 1 CHECK(schema_version=1),
    status TEXT NOT NULL DEFAULT 'ready' CHECK(status IN ('ready','deleting')),
    CHECK((source_type='builtin_nhanes' AND is_builtin=1) OR
          (source_type='uploaded' AND is_builtin=0))
);
CREATE UNIQUE INDEX IF NOT EXISTS datasets_single_builtin
    ON datasets(source_type) WHERE is_builtin=1;
CREATE INDEX IF NOT EXISTS datasets_created ON datasets(created_at);
CREATE INDEX IF NOT EXISTS datasets_sha256 ON datasets(sha256);
CREATE INDEX IF NOT EXISTS datasets_name ON datasets(name COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS protect_builtin_delete BEFORE DELETE ON datasets
WHEN OLD.is_builtin=1 BEGIN SELECT RAISE(ABORT,'Built-in dataset is protected'); END;
CREATE TRIGGER IF NOT EXISTS protect_builtin_update BEFORE UPDATE ON datasets
WHEN OLD.is_builtin=1 BEGIN SELECT RAISE(ABORT,'Built-in dataset is protected'); END;
"""


class DatasetRepository:
    def __init__(self, database: Path):
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as connection:
            connection.executescript(SCHEMA_SQL)
            migrate_preprocessing(connection)

    @contextmanager
    def connection(self):
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection

    def insert(self, connection, record: dict) -> None:
        # Field names come only from this fixed internal list, never UI input.
        fields = ("id", "name", "description", "source_type", "original_filename", "original_format", "created_at", "updated_at", "row_count", "column_count", "file_size_bytes", "sha256", "canonical_columns_json", "column_mapping_json", "metadata_json", "storage_path", "is_builtin", "schema_version", "status")
        connection.execute(f"INSERT INTO datasets ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})", [record[field] for field in fields])

    def get(self, identifier: str) -> dict | None:
        with self.connection() as connection:
            row = connection.execute("SELECT * FROM datasets WHERE id=?", (identifier,)).fetchone()
        return dict(row) if row else None

    def list(self, *, search: str = "", source: str | None = None, sort: str = "newest") -> list[dict]:
        orders = {"newest": "created_at DESC,id", "oldest": "created_at ASC,id", "participants": "row_count DESC,id", "name": "name COLLATE NOCASE,id"}
        if sort not in orders or source not in {None, "uploaded", "builtin_nhanes"}:
            raise ValueError("Invalid catalog filter or sorting option")
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM datasets WHERE instr(lower(name),lower(?))>0 AND (? IS NULL OR source_type=?) ORDER BY " + orders[sort],
                (search, source, source),
            ).fetchall()
        return [dict(row) for row in rows]

    def overview(self) -> dict:
        with self.connection() as connection:
            row = connection.execute("SELECT count(*) AS total,coalesce(sum(is_builtin=0),0) AS uploaded,coalesce(sum(is_builtin=1),0) AS builtin,coalesce(sum(row_count),0) AS participants FROM datasets WHERE status='ready'").fetchone()
        return dict(row)

    def active_id(self) -> str | None:
        with self.connection() as connection:
            row = connection.execute("SELECT value FROM app_settings WHERE key='active_dataset_id'").fetchone()
        return row[0] if row else None

    def set_active(self, identifier: str | None) -> None:
        self.set_active_selection(identifier, None)

    def active_run_id(self) -> str | None:
        with self.connection() as connection:
            row = connection.execute("SELECT value FROM app_settings WHERE key='active_processing_run_id'").fetchone()
        return row[0] if row else None

    def set_active_run(self, dataset_id, run_id) -> None:
        current = self.active_selection()
        if current["dataset_id"] != dataset_id:
            raise ValueError("نسخهٔ پردازش به دیتاست فعال تعلق ندارد.")
        self.set_active_selection(dataset_id, run_id, expected_revision=current["revision"])

    def active_selection(self):
        with self.connection() as connection:
            settings = dict(connection.execute("SELECT key,value FROM app_settings WHERE key IN ('active_dataset_id','active_processing_run_id','active_selection_revision')").fetchall())
        return {"dataset_id": settings.get("active_dataset_id"), "run_id": settings.get("active_processing_run_id"), "revision": settings.get("active_selection_revision", "")}

    def set_active_selection(self, dataset_id, run_id, *, expected_revision=None):
        """Atomically validate and replace a selection, optionally using CAS."""
        with self.transaction() as connection:
            revision = connection.execute("SELECT value FROM app_settings WHERE key='active_selection_revision'").fetchone()
            if expected_revision is not None and expected_revision != (revision[0] if revision else ""):
                raise SelectionConflict("انتخاب ذخیره‌شده در نشست دیگری تغییر کرده است؛ انتخاب این نشست فقط محلی باقی ماند و انتخاب نشست دیگر بازنویسی نشد.")
            if dataset_id is not None:
                parent = connection.execute("SELECT status FROM datasets WHERE id=?", (dataset_id,)).fetchone()
                if not parent or parent[0] != "ready":
                    raise ValueError("Dataset is unavailable")
            if run_id is not None:
                run = connection.execute("SELECT dataset_id,status FROM preprocessing_runs WHERE id=?", (run_id,)).fetchone()
                if not run or run[0] != dataset_id or run[1] != "success":
                    raise ValueError("نسخهٔ پردازش به دیتاست فعال تعلق ندارد.")
            new_revision = str(uuid4())
            for key, value in (("active_dataset_id", dataset_id), ("active_processing_run_id", run_id), ("active_selection_revision", new_revision)):
                if value is None:
                    connection.execute("DELETE FROM app_settings WHERE key=?", (key,))
                else:
                    connection.execute("INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
            return new_revision
