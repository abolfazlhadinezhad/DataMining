"""Phase 7 bundles use the existing catalog and immutable UUID folders."""

import io
import json
import shutil
from uuid import uuid4

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal, assert_series_equal
import sklearn

from src.data.column_roles import column_roles
from src.data.features import TARGET, build_features
from src.data.nhanes_loader import utc_now
from src.data.preprocessing import PreprocessingError, feature_columns, prepare_data
from .features import FeatureRunService
from .files import StorageError, atomic_bytes, csv_bytes, digest_bytes, json_text, validate_id


FILES = {"X_train.csv", "X_test.csv", "y_train.csv", "y_test.csv", "assignments.csv", "configuration.json", "report.json"}


class PreparationService:
    def __init__(self, catalog):
        self.catalog = catalog

    def eligible_features(self, dataset_id, feature_set):
        return [r for r in FeatureRunService(self.catalog).list(dataset_id)
                if r["configuration"]["feature_set"] == feature_set
                and r["configuration"]["waist_representation"] == "BMXWAIST"]

    def inputs(self, dataset_id, feature_set, *, feature_run_id=None, custom_confirmed=False):
        record = self.catalog.verify(dataset_id)
        original = self.catalog.load(dataset_id, original=True)
        if record["is_builtin"] and not feature_run_id:
            raise PreprocessingError("ابتدا مجموعهٔ مصوب A یا B را در صفحهٔ فاز ۶ تولید کنید.")
        if not record["is_builtin"] and custom_confirmed is not True:
            raise PreprocessingError("برای دادهٔ سفارشی، کدگذاری و استفاده از دادهٔ اصلی بدون جای‌گذاری یا فیلتر آماری سراسری را تأیید کنید.")
        if feature_run_id:
            service = FeatureRunService(self.catalog)
            matches = [r for r in self.eligible_features(dataset_id, feature_set) if r["id"] == feature_run_id]
            if not matches:
                raise PreprocessingError("نسخهٔ فاز ۶ با مجموعهٔ انتخاب‌شده مطابقت ندارد.")
            manifest = matches[0]
            config = json.loads(service.export(dataset_id, feature_run_id, "configuration.json"))
            if config != manifest["configuration"] or config["imputation"] or config["standardization"] or config["input_version"] != "original_full_table":
                raise PreprocessingError("فقط خروجی اصلی و تبدیل‌نشدهٔ فاز ۶ قابل استفاده است.")
            expected = build_features(original, feature_set, nhanes_schema_confirmed=True)
            X = pd.read_csv(io.BytesIO(service.export(dataset_id, feature_run_id, "X.csv")))
            y = pd.read_csv(io.BytesIO(service.export(dataset_id, feature_run_id, "y.csv")))[TARGET]
            trace = pd.read_csv(io.BytesIO(service.export(dataset_id, feature_run_id, "traceability.csv")),
                                dtype={"SEQN": expected.trace.SEQN.dtype})
            try:
                assert_frame_equal(X, expected.X, check_dtype=False, rtol=1e-14, atol=0)
                assert_series_equal(y, expected.y, check_dtype=False, rtol=1e-14, atol=0)
                assert_frame_equal(trace, expected.trace, check_dtype=False)
            except AssertionError as exc:
                raise StorageError("خروجی فاز ۶ با ردیف‌ها و مقادیر منبع اصلی مطابقت ندارد.") from exc
            positions = trace.source_row_position.to_numpy()
        else:
            columns = feature_columns(feature_set)
            if not set([*columns, TARGET]).issubset(original):
                raise PreprocessingError("دادهٔ سفارشی باید نام ویژگی‌های A یا B و avg_systolic را داشته باشد.")
            mapping = json.loads(record["column_mapping_json"])
            identifier = "SEQN" if "SEQN" in original else mapping.get("participant_id")
            if not isinstance(identifier, str) or identifier not in original:
                raise PreprocessingError("شناسهٔ شرکت‌کننده در جدول یا نگاشت ثبت‌شده موجود نیست.")
            if not pd.api.types.is_numeric_dtype(original[TARGET]):
                raise PreprocessingError("هدف باید عددی باشد.")
            positions = np.flatnonzero(original[TARGET].notna().to_numpy())
            X = original.iloc[positions][columns].reset_index(drop=True).copy()
            y = original[TARGET].iloc[positions].reset_index(drop=True).copy()
            trace = pd.DataFrame({"source_row_position": positions,
                                  "SEQN": original[identifier].iloc[positions].reset_index(drop=True)})
        roles = column_roles(original)
        metadata = [c for c, info in roles.items() if info["role"] in {"survey_weight", "survey_design"}]
        for c in metadata:
            trace[c] = original[c].iloc[positions].reset_index(drop=True)
        provenance = {"dataset_id": dataset_id, "source_name": record["name"], "source_sha256": record["sha256"],
                      "feature_run_id": feature_run_id, "phase6_configuration": config if feature_run_id else None,
                      "source_rows": len(original), "excluded_missing_target_rows": len(original) - len(y),
                      "input_version": "original_full_table", "custom_schema_confirmed": custom_confirmed,
                      "require_survey": bool(record["is_builtin"])}
        return X, y, trace, provenance

    def path(self, dataset_id, run_id=None):
        parent = self.catalog.storage.directory(dataset_id)
        path = parent
        for part in ["preparation", "runs"] + ([validate_id(run_id)] if run_id else []):
            path = path / part
            self.catalog.storage._reject_link(path)
        if not path.resolve().is_relative_to(parent):
            raise StorageError("مسیر آماده‌سازی معتبر نیست.")
        return path

    def generate(self, dataset_id, feature_set="A", *, feature_run_id=None, custom_confirmed=False,
                 test_size=.2, seed=42, standardize=True):
        X, y, trace, source = self.inputs(dataset_id, feature_set, feature_run_id=feature_run_id, custom_confirmed=custom_confirmed)
        result = prepare_data(X, y, trace, feature_set=feature_set, test_size=test_size, seed=seed,
                              standardize=standardize, require_survey=source["require_survey"])
        result.configuration["source"] = source
        run_id = str(uuid4())
        destination = self.path(dataset_id, run_id)
        staging = destination.parent / (".pending-" + str(uuid4()))
        self.catalog.storage._reject_link(staging)
        files = {"X_train.csv": csv_bytes(result.X_train, ""), "X_test.csv": csv_bytes(result.X_test, ""),
                 "y_train.csv": csv_bytes(result.y_train, ""), "y_test.csv": csv_bytes(result.y_test, ""),
                 "assignments.csv": csv_bytes(result.assignments, ""),
                 "configuration.json": json_text(result.configuration).encode("utf-8"),
                 "report.json": json_text(result.report).encode("utf-8")}
        manifest = {"id": run_id, "dataset_id": dataset_id, "created_at": utc_now(), "source": source,
                    "configuration": result.configuration, "split": result.report["split"],
                    "sklearn_version": sklearn.__version__, "pandas_version": pd.__version__,
                    "file_hashes": {name: digest_bytes(data) for name, data in files.items()}}
        published = False
        try:
            staging.mkdir(parents=True, exist_ok=False)
            for name, data in files.items():
                atomic_bytes(staging / name, data)
            atomic_bytes(staging / "metadata.json", json_text(manifest).encode("utf-8"))
            if self.catalog.verify(dataset_id)["sha256"] != source["source_sha256"]:
                raise StorageError("منبع هنگام آماده‌سازی تغییر کرده است.")
            if destination.exists():
                raise StorageError("بازنویسی اجرای موجود مجاز نیست.")
            staging.rename(destination)
            published = True
        finally:
            if not published and staging.exists():
                shutil.rmtree(staging)
        return manifest, result

    def list(self, dataset_id):
        parent = self.path(dataset_id)
        if not parent.exists():
            return []
        records = []
        for path in parent.iterdir():
            self.catalog.storage._reject_link(path)
            if path.name.startswith(".pending-"):
                continue
            validate_id(path.name)
            metadata = path / "metadata.json"
            self.catalog.storage._reject_link(metadata)
            record = json.loads(metadata.read_text(encoding="utf-8"))
            if record["id"] != path.name or record["dataset_id"] != dataset_id:
                raise StorageError("فرادادهٔ آماده‌سازی با مسیر تطابق ندارد.")
            records.append(record)
        return sorted(records, key=lambda r: (r["created_at"], r["id"]), reverse=True)

    def export(self, dataset_id, run_id, filename):
        if filename not in FILES:
            raise StorageError("فایل خروجی معتبر نیست.")
        path = self.path(dataset_id, run_id)
        metadata = path / "metadata.json"
        self.catalog.storage._reject_link(metadata)
        record = json.loads(metadata.read_text(encoding="utf-8"))
        source = self.catalog.verify(dataset_id)
        if record["id"] != run_id or record["dataset_id"] != dataset_id or source["sha256"] != record["source"]["source_sha256"]:
            raise StorageError("مرجع اجرای آماده‌سازی معتبر نیست.")
        for name in FILES:
            file = path / name
            self.catalog.storage._reject_link(file)
            if digest_bytes(file.read_bytes()) != record["file_hashes"].get(name):
                raise StorageError("فایل آماده‌سازی تغییر کرده است؛ دریافت مسدود شد.")
        return (path / filename).read_bytes()
