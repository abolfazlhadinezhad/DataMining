"""Bounded in-memory CSV/XLSX import; no uploaded data are written to disk."""

import csv
import hashlib
import io
from pathlib import Path
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 200
MAX_CELLS = 2_000_000


class DatasetImportError(ValueError):
    """A user-facing Persian import or mapping error."""


def validate_upload(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".xlsx"}:
        raise DatasetImportError("فقط فایل‌های CSV و XLSX پشتیبانی می‌شوند.")
    if not content:
        raise DatasetImportError("فایل انتخاب‌شده خالی است.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise DatasetImportError("حجم فایل نباید بیشتر از ۲۰ مگابایت باشد.")
    return suffix


def validate_headers(headers: list) -> list[str]:
    if not headers or len(headers) > MAX_COLUMNS:
        raise DatasetImportError("جدول باید بین ۱ تا ۲۰۰ ستون داشته باشد.")
    if any(value is None or not str(value).strip() for value in headers):
        raise DatasetImportError("نام ستون خالی است؛ برای همهٔ ستون‌ها نام یکتا وارد کنید.")
    names = [str(value) for value in headers]
    normalized = [name.strip().casefold() for name in names]
    if len(set(normalized)) != len(normalized):
        raise DatasetImportError("نام ستون تکراری است؛ تفاوت حروف بزرگ و کوچک یا فاصلهٔ ابتدا و انتها کافی نیست.")
    return names


def validate_shape(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty or frame.isna().all(axis=None):
        raise DatasetImportError("جدول داده‌ای ندارد؛ فایل باید علاوه بر سرستون، حداقل یک ردیف داده داشته باشد.")
    if len(frame) > MAX_ROWS or len(frame.columns) > MAX_COLUMNS or frame.size > MAX_CELLS:
        raise DatasetImportError("جدول بیش از حد بزرگ است؛ حداکثر ۱۰۰٬۰۰۰ ردیف، ۲۰۰ ستون و ۲٬۰۰۰٬۰۰۰ خانه مجاز است.")
    return frame


def parse_csv(content: bytes, *, encoding: str = "utf-8-sig", delimiter: str = ",") -> pd.DataFrame:
    try:
        text = content.decode(encoding)
    except (UnicodeError, LookupError) as exc:
        raise DatasetImportError("کدگذاری متن خوانا نیست؛ کدگذاری درست را انتخاب کنید یا فایل را با UTF-8 ذخیره کنید.") from exc
    if "\x00" in text:
        raise DatasetImportError("فایل CSV حاوی دادهٔ دودویی است؛ قالب یا کدگذاری فایل را بررسی کنید.")
    if delimiter not in {",", ";", "\t"}:
        raise DatasetImportError("جداکنندهٔ CSV پشتیبانی نمی‌شود.")
    try:
        rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        header = next(rows, None)
        if header is None:
            raise DatasetImportError("فایل CSV خالی است.")
        validate_headers(header)
        count = 0
        for row in rows:
            if not row:  # Ignore truly empty lines, not rows of missing cells.
                continue
            count += 1
            if len(row) != len(header):
                raise DatasetImportError(f"تعداد خانه‌ها در ردیف دادهٔ {count} با سرستون‌ها یکسان نیست؛ جداکننده و نقل‌قول‌ها را بررسی کنید.")
            if count > MAX_ROWS or count * len(header) > MAX_CELLS:
                raise DatasetImportError("تعداد ردیف‌ها یا خانه‌های CSV بیش از حد مجاز است.")
        # Preserve textual identifiers (including leading zeros). Only empty cells
        # are missing; strings such as NA, null, and N/A remain original values.
        frame = pd.read_csv(io.StringIO(text), sep=delimiter, dtype=object, keep_default_na=False, na_values=[""], on_bad_lines="error")
        for column in frame:
            numeric = pd.to_numeric(frame[column], errors="coerce")
            values = frame[column].dropna()
            has_leading_zero = values.astype(str).str.fullmatch(r"[+-]?0\d+").any()
            has_long_integer = values.astype(str).str.fullmatch(r"[+-]?\d{16,}").any()
            if not values.empty and numeric.notna().sum() == len(values) and not has_leading_zero and not has_long_integer:
                frame[column] = numeric
        return validate_shape(frame)
    except (csv.Error, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise DatasetImportError("ساختار CSV معتبر نیست؛ سرستون، جداکننده و نقل‌قول‌ها را بررسی کنید.") from exc


def open_xlsx(content: bytes):
    try:
        with ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if sum(item.file_size for item in entries) > 100 * 1024 * 1024 or len(entries) > 2000:
                raise DatasetImportError("اندازهٔ بازشدهٔ فایل اکسل بیش از حد مجاز است.")
            names = set(archive.namelist())
            if "xl/workbook.xml" not in names or "[Content_Types].xml" not in names or any(name.lower().endswith("vbaproject.bin") for name in names):
                raise DatasetImportError("فایل باید یک دفترکار XLSX معتبر و بدون ماکرو باشد.")
        return load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, InvalidFileException, KeyError, ValueError, OSError, ParseError, TypeError, RuntimeError, EOFError) as exc:
        if isinstance(exc, DatasetImportError):
            raise
        raise DatasetImportError("فایل XLSX قابل خواندن نیست؛ فایل سالم و بدون رمز عبور انتخاب کنید.") from exc


def worksheet_names(filename: str, content: bytes) -> list[str]:
    if validate_upload(filename, content) != ".xlsx":
        raise DatasetImportError("انتخاب برگه فقط برای XLSX امکان‌پذیر است.")
    workbook = open_xlsx(content)
    try:
        names = [sheet.title for sheet in workbook.worksheets]
        if not names:
            raise DatasetImportError("دفترکار هیچ برگهٔ دادهٔ قابل خواندنی ندارد.")
        return names
    finally:
        workbook.close()


def parse_upload(filename: str, content: bytes, *, sheet_name: str | None = None, encoding: str = "utf-8-sig", delimiter: str = ",") -> pd.DataFrame:
    suffix = validate_upload(filename, content)
    if suffix == ".csv":
        return parse_csv(content, encoding=encoding, delimiter=delimiter)
    workbook = open_xlsx(content)
    try:
        if sheet_name not in [sheet.title for sheet in workbook.worksheets]:
            raise DatasetImportError("یک برگهٔ معتبر از فایل اکسل انتخاب کنید.")
        sheet = workbook[sheet_name]
        if sheet.max_column and sheet.max_column > MAX_COLUMNS:
            raise DatasetImportError("تعداد ستون‌های برگه بیشتر از ۲۰۰ است؛ محدودهٔ داده را اصلاح کنید.")
        rows = sheet.iter_rows(values_only=True)
        headers = validate_headers(list(next(rows, ())))
        values = []
        for row in rows:
            values.append(row)
            if len(values) > MAX_ROWS or len(values) * len(headers) > MAX_CELLS:
                raise DatasetImportError("تعداد ردیف‌ها یا خانه‌های برگه بیش از حد مجاز است.")
        # Formula strings remain strings; the application never evaluates them.
        return validate_shape(pd.DataFrame(values, columns=headers))
    except (ValueError, KeyError, TypeError, ParseError, OSError) as exc:
        if isinstance(exc, DatasetImportError):
            raise
        raise DatasetImportError("ساختار برگهٔ اکسل قابل خواندن نیست؛ سرستون و خانه‌ها را بررسی کنید.") from exc
    finally:
        workbook.close()


def upload_token(filename: str, content: bytes, sheet: str | None, encoding: str, delimiter: str) -> str:
    digest = hashlib.sha256(content).hexdigest()
    return repr((filename, digest, sheet, encoding, delimiter))
