"""Additive Phase 5 migration; never rewrites a dataset record."""


STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS preprocessing_runs (
        id TEXT PRIMARY KEY CHECK(length(id)=36),
        dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE RESTRICT,
        run_name TEXT NOT NULL CHECK(length(trim(run_name)) BETWEEN 1 AND 200),
        created_at TEXT NOT NULL,
        input_sha256 TEXT NOT NULL CHECK(length(input_sha256)=64),
        output_sha256 TEXT NOT NULL CHECK(length(output_sha256)=64),
        input_rows INTEGER NOT NULL CHECK(input_rows>=0),
        output_rows INTEGER NOT NULL CHECK(output_rows>=0),
        input_columns INTEGER NOT NULL CHECK(input_columns>0),
        output_columns INTEGER NOT NULL CHECK(output_columns>0),
        operations_json TEXT NOT NULL, configuration_json TEXT NOT NULL,
        quality_report_json TEXT NOT NULL, metadata_json TEXT NOT NULL,
        storage_path TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL CHECK(status='success'),
        schema_version INTEGER NOT NULL CHECK(schema_version=1))""",
    "CREATE INDEX IF NOT EXISTS preprocessing_runs_dataset ON preprocessing_runs(dataset_id,created_at)",
    """CREATE TRIGGER IF NOT EXISTS immutable_processing_update BEFORE UPDATE ON preprocessing_runs
        BEGIN SELECT RAISE(ABORT,'Historical processing runs are immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS immutable_processing_delete BEFORE DELETE ON preprocessing_runs
        BEGIN SELECT RAISE(ABORT,'Historical processing runs are immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS protect_processed_dataset_delete BEFORE DELETE ON datasets
        WHEN EXISTS(SELECT 1 FROM preprocessing_runs WHERE dataset_id=OLD.id)
        BEGIN SELECT RAISE(ABORT,'Dataset has immutable processing history'); END""",
    """CREATE TRIGGER IF NOT EXISTS protect_processed_dataset_status BEFORE UPDATE OF status ON datasets
        WHEN NEW.status != 'ready' AND EXISTS(SELECT 1 FROM preprocessing_runs WHERE dataset_id=OLD.id)
        BEGIN SELECT RAISE(ABORT,'Dataset has immutable processing history'); END""",
    "INSERT OR IGNORE INTO schema_migrations(version) VALUES(5)",
)


def migrate_preprocessing(connection):
    connection.execute("SAVEPOINT phase5_migration")
    try:
        for statement in STATEMENTS:
            connection.execute(statement)
        connection.execute("RELEASE SAVEPOINT phase5_migration")
    except BaseException:
        connection.execute("ROLLBACK TO SAVEPOINT phase5_migration")
        connection.execute("RELEASE SAVEPOINT phase5_migration")
        raise
