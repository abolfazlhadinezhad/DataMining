"""Atomic writes, typed CSV snapshots, and bounded managed-path operations."""

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
from uuid import UUID

import pandas as pd


class StorageError(ValueError):
    """Storage error safe to display without exposing participant records."""


def validate_id(identifier: str) -> str:
    try:
        if str(UUID(identifier)) != identifier:
            raise ValueError
    except (ValueError, TypeError, AttributeError) as exc:
        raise StorageError("شناسهٔ مجموعه‌داده معتبر نیست.") from exc
    return identifier


def digest_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def csv_bytes(frame: pd.DataFrame, missing_token: str) -> bytes:
    return frame.to_csv(index=False, lineterminator="\n", na_rep=missing_token).encode("utf-8")


def read_snapshot(content: bytes, dtypes: dict, missing_token: str) -> pd.DataFrame:
    # Preserve literal NA strings, long/zero-padded IDs, and missing values.
    frame = pd.read_csv(io.BytesIO(content), dtype=object, keep_default_na=False, na_values=[missing_token])
    if set(frame) != set(dtypes):
        raise StorageError("ساختار فایل ذخیره‌شده با فراداده هم‌خوانی ندارد.")
    try:
        for column, dtype in dtypes.items():
            if dtype.startswith("datetime64"):
                frame[column] = pd.to_datetime(frame[column])
            elif dtype.startswith("timedelta64"):
                frame[column] = pd.to_timedelta(frame[column])
            elif dtype in {"bool", "boolean"}:
                nonmissing = frame[column].dropna()
                if not nonmissing.isin(["True", "False"]).all():
                    raise ValueError("Invalid boolean representation")
                frame[column] = frame[column].map({"True": True, "False": False}).astype(dtype)
            elif dtype not in {"object", "str", "string"}:
                frame[column] = frame[column].astype(dtype)
    except (ValueError, TypeError, OverflowError) as exc:
        raise StorageError("نوع ستون‌های ذخیره‌شده قابل بازیابی نیست؛ یکپارچگی فایل‌ها را بررسی کنید.") from exc
    return frame


class DatasetStorageService:
    def __init__(self, root: Path):
        self.root = root.absolute()
        for ancestor in (self.root, *self.root.parents):
            self._reject_link(ancestor)
        self.root.mkdir(parents=True, exist_ok=True)
        self._reject_link(self.root)
        self.root = self.root.resolve()

    @staticmethod
    def _reject_link(path: Path) -> None:
        if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)):
            raise StorageError("مسیر پیوندی یا خارج از فضای مدیریت‌شده مجاز نیست.")

    def directory(self, identifier: str, stored_path: str | None = None) -> Path:
        validate_id(identifier)
        if stored_path is not None and stored_path != identifier:
            raise StorageError("مسیر ذخیره‌سازی ثبت‌شده معتبر نیست.")
        path = self.root / identifier
        self._reject_link(path)
        if path.resolve().parent != self.root:
            raise StorageError("مسیر خارج از پوشهٔ کتابخانه است.")
        return path

    def managed_file(self, identifier: str, relative: str) -> Path:
        directory = self.directory(identifier)
        allowed = {"canonical.csv", "metadata.json", "original/source.csv", "original/source.xlsx", "original/table.csv"}
        if relative not in allowed:
            raise StorageError("مسیر فایل مدیریت‌شده معتبر نیست.")
        path = directory
        for part in Path(relative).parts:
            path = path / part
            self._reject_link(path)
        if not path.resolve().is_relative_to(directory):
            raise StorageError("مسیر فایل خارج از پوشهٔ مجموعه‌داده است.")
        return path

    def remove_directory(self, identifier: str, stored_path: str | None = None) -> None:
        path = self.directory(identifier, stored_path)
        if not path.exists():
            return
        # Reject links/junctions anywhere in the tree before recursive deletion.
        for current, directories, files in os.walk(path, followlinks=False):
            for name in [*directories, *files]:
                self._reject_link(Path(current) / name)
        shutil.rmtree(path)

    def interrupted_directories(self, identifiers: set[str]) -> list[str]:
        return [path.name for path in self.root.iterdir() if path.name not in identifiers]
