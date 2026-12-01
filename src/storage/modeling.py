"""Local immutable model runs linked to verified Phase 7 assignments."""

import io
import json
import pickle
import shutil
from uuid import uuid4

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal, assert_series_equal
import sklearn

from src.data.modeling import MODELS, TREE_MODELS, ModelingError, comparison_notes, train_models, validate_assignments
from src.data.nhanes_loader import utc_now
from src.data.profiling import scalar
from .files import StorageError, atomic_bytes, csv_bytes, digest_bytes, json_text, validate_id
from .preparation import PreparationService


FILES = {"models.pkl", "predictions.csv", "metrics.csv", "assignments.csv", "report.json"}


class ModelRunService:
    def __init__(self, catalog):
        self.catalog = catalog

    def inputs(self, dataset_id, preparation_id):
        service = PreparationService(self.catalog)
        records = [r for r in service.list(dataset_id) if r["id"] == preparation_id]
        if not records:
            raise ModelingError("اجرای ذخیره‌شدهٔ فاز ۷ موجود نیست؛ تقسیم جدید ایجاد نمی‌شود.")
        record = records[0]
        config = json.loads(service.export(dataset_id, preparation_id, "configuration.json"))
        if config != record["configuration"] or config["source"] != record["source"]:
            raise StorageError("پیکربندی فاز ۷ با فرادادهٔ ذخیره‌شده تطابق ندارد.")
        source = config["source"]
        if config["standardize"] is not True:
            raise ModelingError("برای مدل‌های خطی فاز ۸ نسخهٔ استانداردسازی‌شدهٔ فاز ۷ را انتخاب کنید.")
        if source["input_version"] != "original_full_table":
            raise ModelingError("فقط ورودی اصلی و بدون پردازش سراسری پذیرفته می‌شود.")
        X, y, trace, _ = service.inputs(dataset_id, config["feature_set"], feature_run_id=source["feature_run_id"],
                                       custom_confirmed=source["custom_schema_confirmed"])
        assignments = pd.read_csv(io.BytesIO(service.export(dataset_id, preparation_id, "assignments.csv")),
                                  dtype={"SEQN": trace.SEQN.dtype})
        try:
            assert_frame_equal(assignments[list(trace)], trace, check_dtype=False, check_exact=True)
        except (AssertionError, KeyError) as exc:
            raise StorageError("ردیف‌های تخصیص ذخیره‌شده با ورودی اصلی مطابقت ندارند.") from exc
        train, test = validate_assignments(assignments)
        for partition, positions in [("train", train), ("test", test)]:
            saved_y = pd.read_csv(io.BytesIO(service.export(dataset_id, preparation_id, f"y_{partition}.csv"))).iloc[:, 0]
            try:
                assert_series_equal(saved_y, y.iloc[positions].reset_index(drop=True), check_dtype=False, rtol=1e-14, atol=0)
            except AssertionError as exc:
                raise StorageError("هدف یا ترتیب ردیف‌های فاز ۷ با منبع مطابقت ندارد.") from exc
            if len(positions) != record["split"][partition + "_rows"]:
                raise StorageError("تعداد ردیف‌های تخصیص فاز ۷ معتبر نیست.")
        if source["require_survey"] and not {"SDMVSTRA", "SDMVPSU"}.issubset(assignments):
            raise ModelingError("گروه پیمایش NHANES در تخصیص فاز ۷ موجود نیست.")
        reference = {"preparation_id": preparation_id, "feature_set": config["feature_set"],
                     "feature_run_id": source["feature_run_id"], "seed": config["seed"],
                     "source_sha256": source["source_sha256"], "phase7_configuration": config,
                     "phase7_file_hashes": record["file_hashes"],
                     "assignments_sha256": record["file_hashes"]["assignments.csv"]}
        return X, y, assignments, reference

    def path(self, dataset_id, run_id=None):
        parent = self.catalog.storage.directory(dataset_id)
        path = parent
        for part in ["modeling", "runs"] + ([validate_id(run_id)] if run_id else []):
            path = path / part
            self.catalog.storage._reject_link(path)
        if not path.resolve().is_relative_to(parent):
            raise StorageError("مسیر مدل معتبر نیست.")
        return path

    def generate(self, dataset_id, preparation_ids, *, models=MODELS):
        if not preparation_ids or len(preparation_ids) > 2 or len(set(preparation_ids)) != len(preparation_ids):
            raise ModelingError("یک یا دو اجرای فاز ۷ برای مجموعه‌های متفاوت انتخاب کنید.")
        source_record = self.catalog.verify(dataset_id)
        fitted, predictions, metrics, reports, references = {}, [], [], {}, []
        shared = None
        for preparation_id in preparation_ids:
            X, y, assignments, reference = self.inputs(dataset_id, preparation_id)
            if source_record["is_builtin"] and any(model in TREE_MODELS for model in models):
                config = reference["phase7_configuration"]
                train, test = validate_assignments(assignments)
                if (reference["seed"] != 42 or config["test_size"] != .2 or len(train) != 4653 or len(test) != 1204
                        or assignments.group_id.iloc[train].nunique() != 24 or assignments.group_id.iloc[test].nunique() != 6):
                    raise ModelingError("فاز ۹ NHANES به تخصیص موجود فاز ۷ با seed=42، سهم آزمون ۲۰٪ و ۴۶۵۳/۱۲۰۴ نفر نیاز دارد؛ تقسیم جدید ایجاد نشد.")
            name = reference["feature_set"]
            if name in reports:
                raise ModelingError("برای هر مجموعه فقط یک نسخهٔ فاز ۷ انتخاب کنید.")
            if shared is not None:
                try:
                    assert_frame_equal(shared, assignments, check_dtype=False, check_exact=True)
                except AssertionError as exc:
                    raise ModelingError("مقایسهٔ A و B مسدود شد؛ تخصیص افراد یا گروه‌های فاز ۷ یکسان نیست.") from exc
            result = train_models(X, y, assignments, feature_set=name, models=models, seed=reference["seed"])
            shared = assignments
            reports[name] = result.report
            references.append(reference)
            fitted.update({name + "__" + model: pipeline for model, pipeline in result.models.items()})
            predictions.append(result.predictions)
            metrics.append(result.metrics)
            if len(reports) == 1:
                cv_assignments = result.cv_assignments
        predictions, metrics = pd.concat(predictions, ignore_index=True), pd.concat(metrics, ignore_index=True)
        report = {"source_dataset_id": dataset_id, "source_sha256": source_record["sha256"],
                  "references": references, "feature_sets": reports,
                  "metrics": [{key: scalar(value) for key, value in row.items()} for row in metrics.to_dict(orient="records")],
                  "comparison": comparison_notes(metrics), "shared_assignments_verified": True,
                  "model_selection": "No automatic winner from test scores; all tuned parameters from train GroupKFold only"}
        # Round-trip fitted pipelines before publishing the immutable bundle.
        artifact = pickle.dumps(fitted, protocol=pickle.HIGHEST_PROTOCOL)
        restored = pickle.loads(artifact)
        for key, pipeline in restored.items():
            name, model = key.split("__")
            reference = next(r for r in references if r["feature_set"] == name)
            X, _, assignments, _ = self.inputs(dataset_id, reference["preparation_id"])
            mask = assignments.partition.eq("test")
            expected = predictions.loc[predictions.feature_set.eq(name) & predictions.model.eq(model) & predictions.partition.eq("test"), "predicted"]
            np.testing.assert_allclose(pipeline.predict(X.loc[mask]), expected, rtol=1e-14, atol=1e-12)
        files = {"models.pkl": artifact, "predictions.csv": csv_bytes(predictions, ""), "metrics.csv": csv_bytes(metrics, ""),
                 "assignments.csv": csv_bytes(cv_assignments, ""), "report.json": json_text(report).encode("utf-8")}
        run_id = str(uuid4())
        destination = self.path(dataset_id, run_id)
        staging = destination.parent / (".pending-" + str(uuid4()))
        self.catalog.storage._reject_link(staging)
        manifest = {"id": run_id, "dataset_id": dataset_id, "created_at": utc_now(),
                    "source_sha256": source_record["sha256"], "references": references, "models": list(fitted),
                    "sklearn_version": sklearn.__version__, "numpy_version": np.__version__, "pandas_version": pd.__version__,
                    "file_hashes": {name: digest_bytes(data) for name, data in files.items()}}
        published = False
        try:
            staging.mkdir(parents=True, exist_ok=False)
            for name, data in files.items():
                atomic_bytes(staging / name, data)
            atomic_bytes(staging / "metadata.json", json_text(manifest).encode("utf-8"))
            if self.catalog.verify(dataset_id)["sha256"] != source_record["sha256"]:
                raise StorageError("منبع هنگام ذخیرهٔ مدل تغییر کرده است.")
            if destination.exists():
                raise StorageError("بازنویسی اجرای مدل مجاز نیست.")
            staging.rename(destination)
            published = True
        finally:
            if not published and staging.exists():
                shutil.rmtree(staging)
        return manifest, report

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
                raise StorageError("فرادادهٔ مدل با مسیر تطابق ندارد.")
            records.append(record)
        return sorted(records, key=lambda r: (r["created_at"], r["id"]), reverse=True)

    def export(self, dataset_id, run_id, filename):
        if filename not in FILES:
            raise StorageError("فایل مدل معتبر نیست.")
        path = self.path(dataset_id, run_id)
        metadata = path / "metadata.json"
        self.catalog.storage._reject_link(metadata)
        record = json.loads(metadata.read_text(encoding="utf-8"))
        if record["id"] != run_id or record["dataset_id"] != dataset_id or self.catalog.verify(dataset_id)["sha256"] != record["source_sha256"]:
            raise StorageError("مرجع اجرای مدل معتبر نیست.")
        for name in FILES:
            file = path / name
            self.catalog.storage._reject_link(file)
            if digest_bytes(file.read_bytes()) != record["file_hashes"].get(name):
                raise StorageError("یکپارچگی فایل مدل تأیید نشد.")
        return (path / filename).read_bytes()

    def load(self, dataset_id, run_id):
        """Only load trusted local artifacts produced by this service, never uploads."""
        content = self.export(dataset_id, run_id, "models.pkl")
        record = next(r for r in self.list(dataset_id) if r["id"] == run_id)
        if record["sklearn_version"] != sklearn.__version__:
            raise StorageError("نسخهٔ scikit-learn با مدل ذخیره‌شده متفاوت است؛ از محیط ثبت‌شده استفاده کنید.")
        return pickle.loads(content)
