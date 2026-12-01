"""Immutable feature bundles beside existing dataset/processing storage.

No database migration: each UUID folder has a verifiable JSON manifest.
"""

import json
import shutil
from uuid import uuid4

import pandas as pd

from src.data.features import build_features
from src.data.nhanes_loader import utc_now
from .files import StorageError, atomic_bytes, csv_bytes, digest_bytes, json_text, validate_id
from .processing import snapshot


class FeatureRunService:
    def __init__(self, catalog):
        self.catalog = catalog

    def path(self, dataset_id, run_id=None):
        parent = self.catalog.storage.directory(dataset_id)
        path = parent
        parts = ["features", "runs"] + ([validate_id(run_id)] if run_id else [])
        for part in parts:
            path = path / part
            self.catalog.storage._reject_link(path)
        if not path.resolve().is_relative_to(parent):
            raise StorageError("مسیر مجموعهٔ ویژگی معتبر نیست.")
        return path

    def generate(self, dataset_id, feature_set, *, use_ratio=False, nhanes_schema_confirmed=False):
        record = self.catalog.verify(dataset_id)
        frame = self.catalog.load(dataset_id, original=True)
        result = build_features(frame, feature_set, use_ratio=use_ratio,
                                nhanes_schema_confirmed=bool(record["is_builtin"]) or nhanes_schema_confirmed)
        run_id = str(uuid4())
        destination = self.path(dataset_id, run_id)
        staging = destination.parent / (".pending-" + str(uuid4()))
        self.catalog.storage._reject_link(staging)
        files = {"dataset.csv": csv_bytes(result.export_frame(), ""),
                 "X.csv": csv_bytes(result.X, ""), "y.csv": csv_bytes(result.y.to_frame(), ""),
                 "traceability.csv": csv_bytes(result.trace, ""),
                 "configuration.json": json_text(result.configuration).encode("utf-8"),
                 "inspection.json": json_text(result.report).encode("utf-8")}
        input_bytes, _ = snapshot(frame)
        manifest = {"id": run_id, "dataset_id": dataset_id, "created_at": utc_now(),
                    "source_name": record["name"], "source_type": record["source_type"],
                    "source_sha256": record["sha256"], "source_files": json.loads(record["metadata_json"])["file_hashes"],
                    "working_input_sha256": digest_bytes(input_bytes), "input_version": "original_full_table",
                    "configuration": result.configuration, "rows": len(result.X), "predictors": list(result.X),
                    "target": result.y.name, "trace_columns": list(result.trace),
                    "export_columns": list(result.export_frame()),
                    "dtypes": {c: str(t) for c, t in result.export_frame().dtypes.items()},
                    "feature_roles": {c["column"]: c["role"] for c in result.report["inspection"]["columns"]},
                    "csv_missing_representation": "empty cell; questionnaire codes 7/9 remain numeric categories",
                    "pandas_version": pd.__version__,
                    "file_hashes": {name: digest_bytes(data) for name, data in files.items()}}
        published = False
        try:
            staging.mkdir(parents=True, exist_ok=False)
            for name, data in files.items():
                atomic_bytes(staging / name, data)
            atomic_bytes(staging / "metadata.json", json_text(manifest).encode("utf-8"))
            verified = self.catalog.verify(dataset_id)
            if verified["sha256"] != record["sha256"]:
                raise StorageError("منبع در زمان تولید تغییر کرده است؛ اجرا متوقف شد.")
            if destination.exists():
                raise StorageError("بازنویسی اجرای موجود مجاز نیست.")
            staging.rename(destination)
            published = True
        finally:
            # Both paths are fixed UUIDs checked inside this dataset's storage.
            if not published and staging.exists():
                shutil.rmtree(staging)
        return manifest, result

    def list(self, dataset_id):
        parent = self.path(dataset_id)
        if not parent.exists():
            return []
        result = []
        for path in parent.iterdir():
            self.catalog.storage._reject_link(path)
            if path.name.startswith(".pending-"):
                validate_id(path.name.removeprefix(".pending-"))
                continue  # Interrupted, unpublished work is never offered as a run.
            validate_id(path.name)
            metadata = path / "metadata.json"
            if metadata.is_file():
                self.catalog.storage._reject_link(metadata)
                record = json.loads(metadata.read_text(encoding="utf-8"))
                if record.get("id") != path.name or record.get("dataset_id") != dataset_id:
                    raise StorageError("فرادادهٔ اجرای ویژگی با مسیر تطابق ندارد.")
                result.append(record)
        return sorted(result, key=lambda r: (r["created_at"], r["id"]), reverse=True)

    def export(self, dataset_id, run_id, filename="dataset.csv"):
        allowed = {"dataset.csv", "X.csv", "y.csv", "traceability.csv", "configuration.json", "inspection.json"}
        if filename not in allowed:
            raise StorageError("فایل خروجی ویژگی معتبر نیست.")
        path = self.path(dataset_id, run_id)
        metadata = path / "metadata.json"
        self.catalog.storage._reject_link(metadata)
        record = json.loads(metadata.read_text(encoding="utf-8"))
        source = self.catalog.verify(dataset_id)
        if record["id"] != run_id or record["dataset_id"] != dataset_id or record["source_sha256"] != source["sha256"]:
            raise StorageError("منبع اجرای ویژگی با دیتاست انتخاب‌شده تطابق ندارد.")
        for name in allowed:
            file = path / name
            self.catalog.storage._reject_link(file)
            if digest_bytes(file.read_bytes()) != record["file_hashes"].get(name):
                raise StorageError("یکپارچگی فایل‌های ویژگی تأیید نشد؛ دریافت مسدود شد.")
        return (path / filename).read_bytes()
