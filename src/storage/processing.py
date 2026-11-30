"""Immutable processing runs, verified snapshots, atomic publication and history."""

import json
from pathlib import Path
import shutil
from uuid import uuid4

import pandas as pd
from pandas.testing import assert_frame_equal

from src.data.cleaning.pipeline import ENGINE_VERSION, execute_pipeline
from src.data.derived import managed_features, require_consistent_features
from src.data.nhanes_loader import sha256_file, utc_now
from .files import StorageError, atomic_bytes, csv_bytes, digest_bytes, json_text, read_snapshot, validate_id


RUN_FILES = {"cleaned.csv", "configuration.json", "quality_report.json", "metadata.json"}


def snapshot(frame):
    """Deterministic CSV bytes; explicit NA token cannot equal a literal value."""
    token = "~BPDM_MISSING~"
    strings = frame.astype(str)
    while strings.eq(token).any(axis=None):
        token += "_"
    return csv_bytes(frame, token), token


class ProcessingRunService:
    def __init__(self, catalog):
        self.catalog = catalog
        self.repository = catalog.repository

    def list(self, dataset_id):
        validate_id(dataset_id)
        with self.repository.connection() as connection:
            return [dict(row) for row in connection.execute("SELECT * FROM preprocessing_runs WHERE dataset_id=? ORDER BY created_at DESC,id", (dataset_id,))]

    def require(self, run_id):
        validate_id(run_id)
        with self.repository.connection() as connection:
            row = connection.execute("SELECT * FROM preprocessing_runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise StorageError("نسخهٔ پردازش در تاریخچه موجود نیست.")
        record = dict(row)
        expected = f"{record['dataset_id']}/processing/runs/{run_id}"
        if record["storage_path"] != expected or record["status"] != "success":
            raise StorageError("مسیر یا وضعیت نسخهٔ پردازش معتبر نیست.")
        return record

    def path(self, dataset_id, run_id, filename=None):
        validate_id(run_id)
        parent = self.catalog.storage.directory(dataset_id)
        path = parent
        for part in ("processing", "runs", run_id):
            path = path / part
            self.catalog.storage._reject_link(path)
        if filename:
            if filename not in RUN_FILES:
                raise StorageError("فایل پردازش معتبر نیست.")
            path = path / filename
            self.catalog.storage._reject_link(path)
        if not path.resolve().is_relative_to(parent):
            raise StorageError("مسیر پردازش خارج از فضای مدیریت‌شده است.")
        return path

    def preview(self, dataset_id, configuration):
        record = self.catalog.verify(dataset_id)
        frame = self.catalog.load(dataset_id, original=True)
        result = execute_pipeline(frame, configuration, json.loads(record["column_mapping_json"]), source_type=record["source_type"])
        data, _ = snapshot(result.frame)
        return result, digest_bytes(data)

    def save(self, dataset_id, run_name, configuration, *, confirmed=False, expected_output_sha256=None):
        if confirmed is not True or expected_output_sha256 is None:
            raise StorageError("ذخیره به پیش‌نمایش و تأیید صریح اجرا نیاز دارد.")
        name, _ = self.catalog.validate_name(run_name, "")
        original_record = self.catalog.verify(dataset_id)
        # Re-execute from verified original files; never trust a mutable UI result.
        result, checksum = self.preview(dataset_id, configuration)
        if checksum != expected_output_sha256:
            raise StorageError("نتیجه با پیش‌نمایش تطابق ندارد؛ پیش‌نمایش را دوباره اجرا کنید.")
        input_frame = self.catalog.load(dataset_id, original=True)
        input_bytes, _ = snapshot(input_frame)
        content, token = snapshot(result.frame)
        dtypes = {c: str(t) for c, t in result.frame.dtypes.items()}
        restored = read_snapshot(content, dtypes, token)
        try:
            assert_frame_equal(restored, result.frame, check_exact=False, rtol=1e-15, atol=0)
        except AssertionError as exc:
            raise StorageError("ذخیره بدون تغییر نوع یا مقدار داده ممکن نیست؛ نوع ستون‌ها را بررسی کنید.") from exc
        original_metadata = json.loads(original_record["metadata_json"])
        run_id, staging_id = str(uuid4()), str(uuid4())
        destination = self.path(dataset_id, run_id)
        staging = self.path(dataset_id, staging_id)
        staging.mkdir(parents=True)
        files = {"cleaned.csv": content,
                 "configuration.json": json_text(result.configuration).encode("utf-8"),
                 "quality_report.json": json_text(result.report).encode("utf-8")}
        metadata = {"missing_token": token, "dtypes": dtypes, "output_column_names": list(result.frame),
                    "original_column_names": original_metadata["original_columns"],
                    "column_mapping": json.loads(original_record["column_mapping_json"]),
                    "original_sha256": original_record["sha256"],
                    "working_input_sha256": digest_bytes(input_bytes),
                    "source_file_hashes": original_metadata["file_hashes"],
                    "file_hashes": {k: digest_bytes(v) for k, v in files.items()},
                    "pandas_version": pd.__version__, "engine_schema_version": ENGINE_VERSION,
                    "derived_consistency": result.report["after"]["derived_consistency"],
                    "input_version": "original_full_table"}
        record = {"id": run_id, "dataset_id": dataset_id, "run_name": name, "created_at": utc_now(),
                  "input_sha256": original_record["sha256"], "output_sha256": checksum,
                  "input_rows": original_record["row_count"], "output_rows": len(result.frame),
                  "input_columns": original_record["column_count"], "output_columns": len(result.frame.columns),
                  "operations_json": json_text(result.report["operations"]),
                  "configuration_json": json_text(result.configuration), "quality_report_json": json_text(result.report),
                  "metadata_json": json_text(metadata), "storage_path": f"{dataset_id}/processing/runs/{run_id}",
                  "status": "success", "schema_version": 1}
        files["metadata.json"] = json_text(record).encode("utf-8")
        published = False
        try:
            for filename, data in files.items():
                atomic_bytes(staging / filename, data)
            # Verify originals again immediately before publishing the new version.
            verified = self.catalog.verify(dataset_id)
            if verified["sha256"] != original_record["sha256"] or verified["column_mapping_json"] != original_record["column_mapping_json"]:
                raise StorageError("منبع یا نگاشت تغییر کرده است؛ اجرا را از نو شروع کنید.")
            with self.repository.transaction() as connection:
                parent = connection.execute("SELECT status,sha256 FROM datasets WHERE id=?", (dataset_id,)).fetchone()
                if parent is None or parent["status"] != "ready" or parent["sha256"] != original_record["sha256"]:
                    raise StorageError("منبع در زمان ثبت نسخه دیگر آماده یا معتبر نیست.")
                fields = tuple(record)
                connection.execute(f"INSERT INTO preprocessing_runs ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})", tuple(record.values()))
                if destination.exists():
                    raise StorageError("پوشهٔ نسخه از قبل موجود است؛ بازنویسی مجاز نیست.")
                staging.rename(destination)
                published = True
            return record
        except BaseException:
            with self.repository.connection() as connection:
                committed = connection.execute("SELECT id FROM preprocessing_runs WHERE id=?", (run_id,)).fetchone()
            if published and committed is None:
                self._remove_staging(dataset_id, run_id)
            raise
        finally:
            if staging.exists():
                self._remove_staging(dataset_id, staging_id)

    def _remove_staging(self, dataset_id, run_id):
        path = self.path(dataset_id, run_id)
        if path.exists():
            # Internal cleanup only: never called on a committed run.
            for child in path.rglob("*"):
                self.catalog.storage._reject_link(child)
            shutil.rmtree(path)

    def verify(self, run_id):
        record = self.require(run_id)
        parent = self.catalog.verify(record["dataset_id"])
        try:
            manifest = json.loads(self.path(record["dataset_id"], run_id, "metadata.json").read_text(encoding="utf-8"))
            metadata = json.loads(record["metadata_json"])
            if manifest != record or record["input_sha256"] != parent["sha256"] or metadata["original_sha256"] != parent["sha256"]:
                raise StorageError("فراداده یا منبع نسخهٔ پردازش هم‌خوانی ندارد.")
            if set(metadata["file_hashes"]) != RUN_FILES - {"metadata.json"} or metadata["file_hashes"]["cleaned.csv"] != record["output_sha256"]:
                raise StorageError("فهرست فایل‌های نسخه ناقص است.")
            for filename, checksum in metadata["file_hashes"].items():
                if sha256_file(self.path(record["dataset_id"], run_id, filename)) != checksum:
                    raise StorageError("SHA-256 فایل پردازش تطابق ندارد.")
            for filename, field in (("configuration.json", "configuration_json"), ("quality_report.json", "quality_report_json")):
                if self.path(record["dataset_id"], run_id, filename).read_text(encoding="utf-8") != record[field]:
                    raise StorageError("گزارش ذخیره‌شده با پایگاه داده تطابق ندارد.")
            return record
        except (OSError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, StorageError):
                raise
            raise StorageError("نسخهٔ پردازش گمشده یا آسیب‌دیده است؛ انتخاب نسخهٔ اصلی همچنان ممکن است.") from exc

    def load(self, run_id):
        record = self.verify(run_id)
        metadata = json.loads(record["metadata_json"])
        content = self.path(record["dataset_id"], run_id, "cleaned.csv").read_bytes()
        if digest_bytes(content) != record["output_sha256"]:
            raise StorageError("بایت‌های ورودی خوانده‌شده با SHA-256 نسخهٔ پردازش تطابق ندارند.")
        frame = read_snapshot(content, metadata["dtypes"], metadata["missing_token"])
        if list(frame.shape) != [record["output_rows"], record["output_columns"]] or list(frame) != metadata["output_column_names"]:
            raise StorageError("ابعاد خروجی با فراداده هم‌خوانی ندارد.")
        return frame

    def export(self, run_id, filename="cleaned.csv"):
        record = self.verify(run_id)
        if filename not in {"cleaned.csv", "configuration.json", "quality_report.json"}:
            raise StorageError("این فایل قابل خروجی‌گیری نیست.")
        if filename == "cleaned.csv":
            # Internal snapshots are lossless. Human CSV uses blank missing cells.
            return self.load(run_id).to_csv(index=False, lineterminator="\n").encode("utf-8-sig")
        return self.path(record["dataset_id"], run_id, filename).read_bytes()

    def load_for_analysis(self, dataset_id, run_id, output_sha256, *, required_features=None):
        record = self.verify(run_id)
        if record["dataset_id"] != dataset_id or record["output_sha256"] != output_sha256:
            raise StorageError("UUID یا SHA-256 نسخهٔ پردازش با ورودی تحلیلی صریح تطابق ندارد.")
        parent = self.catalog.require(dataset_id)
        config = json.loads(record["configuration_json"])
        original_columns = json.loads(parent["metadata_json"])["original_columns"]
        features = managed_features(pd.DataFrame(columns=original_columns), parent["source_type"], config.get("derived_features"))
        frame = self.load(run_id)
        try:
            require_consistent_features(frame, source_type=parent["source_type"],
                mapping=json.loads(parent["column_mapping_json"]), units=config.get("units"),
                column_units=config.get("column_units"), features=features, required_features=required_features)
        except ValueError as exc:
            raise StorageError(str(exc)) from exc
        return frame.copy(deep=True)

    def consistency(self, dataset_id):
        """Read-only inventory, including directories left by interrupted publish."""
        self.catalog.require(dataset_id)
        records = self.list(dataset_id)
        registered = {r["id"] for r in records}
        invalid = []
        for record in records:
            try:
                self.verify(record["id"])
            except (StorageError, OSError):
                invalid.append(record["id"])
        root = self.path(dataset_id, "00000000-0000-0000-0000-000000000000").parent
        unregistered = []
        if root.exists():
            for path in root.iterdir():
                if path.name not in registered:
                    unregistered.append(path.name)
        return {"read_only": True, "registered_runs": len(records), "invalid_run_ids": invalid,
                "unregistered_processing_directories": sorted(unregistered),
                "guidance": "ابتدا از SQLite و پوشه‌ها نسخهٔ پشتیبان بگیرید؛ پوشه‌های ثبت‌نشده ممکن است حاصل قطع انتشار باشند. با فهرست preprocessing_runs و هش‌ها بررسی دستی کنید. هیچ پوشه‌ای خودکار فعال، ثبت یا حذف نمی‌شود."}
