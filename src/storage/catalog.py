"""Coordinate validated metadata and managed files without Streamlit imports."""

import io
import json
from pathlib import Path
import sqlite3
from uuid import uuid4, uuid5, NAMESPACE_URL

import pandas as pd
from pandas.testing import assert_frame_equal

from src.data.dataset_validation import validate_mapping
from src.data.nhanes_loader import load_prepared_adults, sha256_file, utc_now
from src.data.schema import detect_columns
from .files import DatasetStorageService, StorageError, atomic_bytes, csv_bytes, digest_bytes, json_text, read_snapshot, validate_id
from .repository import DatasetRepository


BUILTIN_NAME = "NHANES 2021–2023 Adult Blood Pressure Dataset"
BUILTIN_ID = str(uuid5(NAMESPACE_URL, "blood-pressure-data-mining/nhanes-2021-2023-adults"))


class DatasetCatalogService:
    def __init__(self, data_root: Path, nhanes_path: Path):
        self.repository = DatasetRepository(data_root / "app.db")
        self.storage = DatasetStorageService(data_root / "storage/datasets")
        self.nhanes_path = nhanes_path.resolve()

    def require(self, identifier: str) -> dict:
        record = self.repository.get(validate_id(identifier))
        if record is None:
            raise StorageError("مجموعه‌داده دیگر در کتابخانه موجود نیست.")
        self.storage.directory(identifier, record["storage_path"])
        return record

    def duplicates(self, name: str, checksum: str) -> dict:
        records = self.repository.list()
        return {
            "name": [row["id"] for row in records if row["name"].strip().casefold() == name.strip().casefold()],
            "content": [row["id"] for row in records if row["sha256"] == checksum],
        }

    @staticmethod
    def validate_name(name: str, description: str) -> tuple[str, str]:
        name = name.strip()
        if not 1 <= len(name) <= 200 or len(description) > 5000:
            raise StorageError("نام باید ۱ تا ۲۰۰ نویسه و توضیحات حداکثر ۵۰۰۰ نویسه باشد.")
        return name, description

    @staticmethod
    def source_bytes(current: dict) -> tuple[bytes, str, str]:
        content = current.get("original_bytes")
        if content is not None:
            suffix = Path(current.get("original_filename", "")).suffix.lower()
            if suffix not in {".csv", ".xlsx"} or not isinstance(content, bytes) or not content:
                raise StorageError("قالب یا محتوای فایل اصلی معتبر نیست.")
            return content, suffix[1:], "original_bytes"
        # Fallback is explicit metadata, not a claim to recover the original file.
        return current["original"].to_csv(index=False, lineterminator="\n").encode("utf-8"), "csv", "tabular_csv_fallback"

    def save(self, current: dict, name: str, description: str = "") -> dict:
        name, description = self.validate_name(name, description)
        mapping = current.get("confirmed_mapping")
        if mapping is None or current.get("canonical") is None or mapping != current.get("mapping"):
            raise StorageError("ابتدا نگاشت معتبر را تأیید و پیش‌نمایش استاندارد را آماده کنید.")
        result = validate_mapping(current["original"], mapping)
        if not result.valid:
            raise StorageError("ذخیرهٔ نگاشت ناقص یا نامعتبر مجاز نیست.")
        try:
            assert_frame_equal(result.canonical, current["canonical"])
        except AssertionError as exc:
            raise StorageError("پیش‌نمایش استاندارد تغییر کرده است؛ نگاشت را دوباره تأیید کنید.") from exc
        if current.get("source_type") == "builtin_nhanes":
            raise StorageError("دادهٔ داخلی از صفحهٔ کتابخانه و با نام رسمی در دسترس است.")
        original, original_format, acquisition = self.source_bytes(current)
        original_filename = (current.get("original_filename") or current["name"]).replace("\\", "/").rsplit("/", 1)[-1]
        identifier = str(uuid4())
        metadata = {
            "source": current.get("source", "uploaded"), "acquisition": acquisition,
            "import_options": current.get("import_options", {}),
            "original_columns": list(current["original"].columns),
            "original_dtypes": {column: str(dtype) for column, dtype in current["original"].dtypes.items()},
            "input_filename": original_filename,
        }
        if acquisition == "tabular_csv_fallback":
            original_filename = "imported_table.csv"
        files = {f"original/source.{original_format}": original}
        return self._publish(identifier, name, description, "uploaded", original_format,
                             original_filename,
                             current["original"], result.canonical, mapping, metadata, files)

    def ensure_builtin(self) -> dict | None:
        existing = self.repository.get(BUILTIN_ID)
        if existing is not None:
            return existing  # Never silently replace a registered research source.
        if not self.nhanes_path.is_file():
            return None
        source_content = self.nhanes_path.read_bytes()
        original = load_prepared_adults(io.BytesIO(source_content))
        mapping = {key: info["selection"] for key, info in detect_columns(list(original)).items()}
        result = validate_mapping(original, mapping)
        if not result.valid:
            raise StorageError("نگاشت دادهٔ داخلی NHANES معتبر نیست؛ فایل آماده را بررسی کنید.")
        metadata = {
            "source": "CDC NHANES August 2021–August 2023", "acquisition": "builtin_reference",
            "original_columns": list(original.columns),
            "original_dtypes": {column: str(dtype) for column, dtype in original.dtypes.items()},
            "source_reference": "data/processed/nhanes_adults.csv",
        }
        try:
            return self._publish(BUILTIN_ID, BUILTIN_NAME, "دادهٔ عمومی بزرگسالان از CDC؛ برآورد جمعیتی به وزن‌دهی و روش‌های متناسب با طراحی پیمایش نیاز دارد.",
                                 "builtin_nhanes", "csv", self.nhanes_path.name, original, result.canonical, mapping, metadata, {}, builtin_content=source_content)
        except sqlite3.IntegrityError:
            # Another connection can register the same protected built-in first.
            existing = self.repository.get(BUILTIN_ID)
            if existing is None:
                raise
            return existing

    def _publish(self, identifier, name, description, source_type, original_format, original_filename, original, canonical, mapping, metadata, files, *, builtin_content=None) -> dict:
        directory = self.storage.directory(identifier)
        # The staging directory is a UUID too, but never appears in the DB catalog.
        staging_id = str(uuid4())
        staging = self.storage.directory(staging_id)
        staging.mkdir()
        published = False
        try:
            # Keep the token shorter than NumPy/Pandas numeric CSV string buffers.
            missing_token = f"~{uuid4().hex[:16]}~"
            for frame in (original, canonical):
                if frame.astype(str).eq(missing_token).any(axis=None):
                    raise StorageError("نشانگر مقدار گمشده با داده‌ها تداخل دارد؛ ذخیره را دوباره اجرا کنید.")
            metadata = {**metadata, "missing_token": missing_token,
                        "canonical_dtypes": {column: str(dtype) for column, dtype in canonical.dtypes.items()},
                        "canonical_row_count": len(canonical)}
            if source_type == "uploaded":
                files["original/table.csv"] = csv_bytes(original, missing_token)
                source_content = files[f"original/source.{original_format}"]
                source_sha, source_size = digest_bytes(source_content), len(source_content)
            else:
                source_sha, source_size = digest_bytes(builtin_content), len(builtin_content)
            files["canonical.csv"] = csv_bytes(canonical, missing_token)
            metadata["file_hashes"] = {relative: digest_bytes(content) for relative, content in files.items()}
            now = utc_now()
            record = {
                "id": identifier, "name": name, "description": description,
                "source_type": source_type, "original_filename": original_filename,
                "original_format": original_format, "created_at": now, "updated_at": now,
                "row_count": len(original), "column_count": len(original.columns),
                "file_size_bytes": source_size, "sha256": source_sha,
                "canonical_columns_json": json_text(list(canonical.columns)),
                "column_mapping_json": json_text(mapping), "metadata_json": json_text(metadata),
                "storage_path": identifier, "is_builtin": int(source_type == "builtin_nhanes"),
                "schema_version": 1, "status": "ready",
            }
            for relative, content in files.items():
                atomic_bytes(staging / relative, content)
            atomic_bytes(staging / "metadata.json", json_text(record).encode("utf-8"))
            with self.repository.transaction() as connection:
                self.repository.insert(connection, record)
                if directory.exists():
                    raise StorageError("پوشهٔ مقصد از قبل وجود دارد؛ ذخیره بدون بازنویسی متوقف شد.")
                staging.rename(directory)
                published = True
            return record
        except BaseException:
            # A committed row owns its files even if commit outcome was ambiguous.
            if published and self.repository.get(identifier) is None:
                self.storage.remove_directory(identifier)
            raise
        finally:
            if staging.exists():
                self.storage.remove_directory(staging_id)

    def verify(self, identifier: str, *, checksums: bool = True) -> dict:
        record = self.require(identifier)
        if record["status"] != "ready":
            raise StorageError("حذف این مجموعه‌داده کامل نشده است؛ حذف را دوباره اجرا کنید.")
        try:
            metadata = json.loads(record["metadata_json"])
            manifest_path = self.storage.managed_file(identifier, "metadata.json")
            disk_record = json.loads(manifest_path.read_text(encoding="utf-8"))
            if disk_record != record:
                raise StorageError("فرادادهٔ فایل و پایگاه داده هم‌خوانی ندارند.")
            hashes = metadata["file_hashes"]
            required = {"canonical.csv"}
            if not record["is_builtin"]:
                required |= {"original/table.csv", f"original/source.{record['original_format']}"}
            if set(hashes) != required:
                raise StorageError("فهرست فایل‌های مجموعه‌داده ناقص است.")
            for relative, expected in hashes.items():
                path = self.storage.managed_file(identifier, relative)
                if not path.is_file() or (checksums and sha256_file(path) != expected):
                    raise StorageError("فایل ذخیره‌شده گمشده یا دارای عدم تطابق SHA-256 است.")
            if record["is_builtin"]:
                if not self.nhanes_path.is_file() or (checksums and sha256_file(self.nhanes_path) != record["sha256"]):
                    raise StorageError("فایل مرجع NHANES گمشده یا پس از ثبت تغییر کرده است؛ راهنمای بازیابی را بررسی کنید.")
            elif hashes[f"original/source.{record['original_format']}"] != record["sha256"]:
                raise StorageError("SHA-256 اصلی در فراداده معتبر نیست.")
            return record
        except (OSError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, StorageError):
                raise
            raise StorageError("فایل یا فرادادهٔ مجموعه‌داده قابل خواندن نیست؛ نسخهٔ پشتیبان را بررسی کنید.") from exc

    def status(self, identifier: str) -> str:
        try:
            self.verify(identifier, checksums=False)
            return "موجود؛ بررسی سریع"
        except StorageError:
            return "نیازمند بررسی / حذف ناقص"

    @staticmethod
    def _verified_bytes(path, checksum):
        content = path.read_bytes()
        if digest_bytes(content) != checksum:
            raise StorageError("SHA-256 محتوای خوانده‌شده با مرجع ثبت‌شده تطابق ندارد.")
        return content

    def load(self, identifier: str, *, original: bool = False) -> pd.DataFrame:
        record = self.verify(identifier)
        metadata = json.loads(record["metadata_json"])
        if original and record["is_builtin"]:
            return load_prepared_adults(io.BytesIO(self._verified_bytes(self.nhanes_path, record["sha256"])))
        relative = "original/table.csv" if original else "canonical.csv"
        frame = read_snapshot(self._verified_bytes(self.storage.managed_file(identifier, relative), metadata["file_hashes"][relative]),
                              metadata["original_dtypes" if original else "canonical_dtypes"], metadata["missing_token"])
        expected_columns = metadata["original_columns"] if original else json.loads(record["canonical_columns_json"])
        if list(frame) != expected_columns or len(frame) != record["row_count"]:
            raise StorageError("ابعاد فایل ذخیره‌شده با فراداده هم‌خوانی ندارد.")
        return frame

    def export(self, identifier: str, *, original: bool = False) -> tuple[bytes, str]:
        record = self.verify(identifier)
        if original:
            path = self.nhanes_path if record["is_builtin"] else self.storage.managed_file(identifier, f"original/source.{record['original_format']}")
            return self._verified_bytes(path, record["sha256"]), record["original_filename"]
        # Public CSV exports use empty missing cells, not the internal lossless token.
        return self.load(identifier).to_csv(index=False, lineterminator="\n").encode("utf-8-sig"), "canonical.csv"

    def update(self, identifier: str, *, name: str, description: str) -> dict:
        name, description = self.validate_name(name, description)
        record = self.verify(identifier)
        if record["is_builtin"]:
            raise StorageError("ویرایش مجموعه‌دادهٔ داخلی مجاز نیست.")
        path = self.storage.managed_file(identifier, "metadata.json")
        old_bytes = path.read_bytes()
        try:
            with self.repository.transaction() as connection:
                connection.execute("UPDATE datasets SET name=?,description=?,updated_at=? WHERE id=? AND is_builtin=0 AND status='ready'", (name, description, utc_now(), identifier))
                updated = dict(connection.execute("SELECT * FROM datasets WHERE id=?", (identifier,)).fetchone())
                atomic_bytes(path, json_text(updated).encode("utf-8"))
            return updated
        except BaseException:
            # Restore the committed DB state after normal transaction rollback.
            actual = self.repository.get(identifier)
            if actual is not None:
                atomic_bytes(path, json_text(actual).encode("utf-8"))
            else:
                atomic_bytes(path, old_bytes)
            raise

    def delete(self, identifier: str, *, confirmed: bool = False) -> None:
        if not confirmed:
            raise StorageError("برای حذف، تأیید صریح لازم است.")
        record = self.require(identifier)
        if record["is_builtin"]:
            raise StorageError("حذف مجموعه‌دادهٔ داخلی NHANES مجاز نیست.")
        with self.repository.connection() as connection:
            has_runs = connection.execute("SELECT 1 FROM preprocessing_runs WHERE dataset_id=? LIMIT 1", (identifier,)).fetchone()
        if has_runs:
            raise StorageError("این دیتاست تاریخچهٔ پردازش تغییرناپذیر دارد؛ حذف منبع و نسخه‌های پیشین مجاز نیست.")
        # A durable tombstone makes interrupted/partial removal visible and retryable.
        with self.repository.transaction() as connection:
            connection.execute("UPDATE datasets SET status='deleting' WHERE id=? AND is_builtin=0", (identifier,))
            connection.execute("DELETE FROM app_settings WHERE key='active_dataset_id' AND value=?", (identifier,))
        try:
            self.storage.remove_directory(identifier, record["storage_path"])
        except OSError as exc:
            raise StorageError("حذف فایل‌ها کامل نشد؛ فایل‌های باز و مجوز پوشه را بررسی و حذف را دوباره اجرا کنید.") from exc
        with self.repository.transaction() as connection:
            connection.execute("DELETE FROM datasets WHERE id=? AND is_builtin=0 AND status='deleting'", (identifier,))

    def consistency(self) -> dict:
        records = self.repository.list()
        failures = []
        for record in records:
            try:
                self.verify(record["id"])
            except StorageError:
                failures.append(record["id"])
        return {"checked": len(records), "invalid_ids": failures,
                "unregistered_directories": self.storage.interrupted_directories({record["id"] for record in records})}
