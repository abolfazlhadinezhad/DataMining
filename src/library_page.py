"""Persian library controls; persistent operations live in storage services."""

import json
import sqlite3
import sys

import pandas as pd
import streamlit as st

from .data.dataset_validation import quality_summary
from .data.schema import describe_selection
from .storage import get_catalog
from .storage.active import ActiveDatasetService
from .storage.files import StorageError, digest_bytes


PRIVACY_NOTICE = (
    "فایل‌های ذخیره‌شده روی دستگاه میزبان برنامه نگهداری می‌شوند. این نسخه احراز هویت، "
    "کنترل دسترسی چندکاربره و رمزگذاری در حالت ذخیره ندارد؛ افراد دارای دسترسی کافی به برنامه یا پوشه‌ها "
    "ممکن است فایل‌ها را ببینند. دادهٔ واقعیِ قابل شناسایی بیمار را بدون کنترل‌های امنیتی بیشتر در استقرار "
    "عمومی استفاده نکنید. برنامه دادهٔ پزشکی را به API خارجی ارسال نمی‌کند."
)
SOURCE_LABELS = {"uploaded": "فایل کاربر", "builtin_nhanes": "CDC NHANES · داخلی"}
STORAGE_EXCEPTIONS = (StorageError, sqlite3.Error, OSError, ValueError, KeyError, TypeError)


def show_storage_error() -> None:
    error = sys.exc_info()[1]
    if isinstance(error, StorageError):
        st.error(str(error))
        return
    st.error("عملیات ذخیره‌سازی کامل نشد؛ وجود فایل‌ها، یکپارچگی کتابخانه و مجوز نوشتن را بررسی کنید. جزئیات بازیابی در راهنمای کتابخانه آمده است.")


def render_save_option(current: dict) -> None:
    st.subheader("ذخیره در کتابخانه دیتاست‌ها")
    st.warning(PRIVACY_NOTICE)
    if current.get("source_type") == "builtin_nhanes":
        st.info("دادهٔ داخلی NHANES با نام رسمی در کتابخانه در دسترس است؛ فایل مرجع کپی یا بازنویسی نمی‌شود.")
        st.page_link("pages/2_Dataset_Library.py", label="بازکردن کتابخانه دیتاست‌ها")
        return
    if current.get("original_bytes") is None:
        st.info("بایت‌های فایل اصلی در دسترس نیست؛ جدول اصلی به‌صورت CSV و با ثبت این محدودیت ذخیره خواهد شد.")
    if current.get("saved_library_id"):
        try:
            saved = get_catalog().repository.get(current["saved_library_id"])
            if saved is not None and saved["status"] == "ready":
                st.success("این نگاشت در کتابخانه ذخیره شده است؛ برای مدیریت یا فعال‌سازی به کتابخانه بروید.")
                st.page_link("pages/2_Dataset_Library.py", label="بازکردن کتابخانه دیتاست‌ها")
                return
            current.pop("saved_library_id", None)
        except STORAGE_EXCEPTIONS:
            show_storage_error()
            return
    with st.form("library_save_form"):
        name = st.text_input("نام دیتاست", value=current["name"], max_chars=200)
        description = st.text_area("توضیحات اختیاری", max_chars=5000)
        allow_duplicate = st.checkbox("در صورت هشدار، ثبت یک نسخهٔ جداگانه با نام یا محتوای تکراری را تأیید می‌کنم.")
        submitted = st.form_submit_button("ذخیره در کتابخانه دیتاست‌ها")
    if submitted:
        try:
            catalog = get_catalog()
            content, _, _ = catalog.source_bytes(current)
            duplicates = catalog.duplicates(name, digest_bytes(content))
            if duplicates["name"] or duplicates["content"]:
                st.warning("نام یا محتوای این فایل قبلاً ثبت شده است. ذخیرهٔ دوباره یک UUID جداگانه می‌سازد و نسخهٔ قبلی را بازنویسی نمی‌کند.")
                if not allow_duplicate:
                    st.info("برای ثبت نسخهٔ تکراری، گزینهٔ تأیید را انتخاب و دوباره ذخیره کنید.")
                    return
            with st.spinner("در حال ذخیرهٔ فایل‌ها و ثبت فراداده…"):
                record = catalog.save(current, name, description)
            current["saved_library_id"] = record["id"]
            st.success("دیتاست به‌صورت دائمی در کتابخانه ذخیره شد.")
            st.page_link("pages/2_Dataset_Library.py", label="بازکردن کتابخانه دیتاست‌ها")
        except STORAGE_EXCEPTIONS:
            show_storage_error()


def render_details(catalog, identifier: str) -> None:
    record = catalog.require(identifier)
    st.header("جزئیات دیتاست")
    st.write("**نام:**", record["name"])
    st.caption(f"{SOURCE_LABELS[record['source_type']]} · {record['row_count']:,} ردیف · {record['column_count']:,} ستون اصلی")
    st.write(record["description"] or "توضیحی ثبت نشده است.")
    st.caption(f"زمان ثبت: \u2066{record['created_at']}\u2069 · آخرین ویرایش: \u2066{record['updated_at']}\u2069")
    st.code(record["id"], language=None)
    metadata = json.loads(record["metadata_json"])
    st.caption(f"قالب اصلی: {record['original_format'].upper()} · حجم فایل اصلی: {record['file_size_bytes']:,} بایت · نسخهٔ ساختار: {record['schema_version']}")
    st.caption("منبع: " + metadata["source"])
    if metadata["acquisition"] == "tabular_csv_fallback":
        st.info("فایل اصلی در دسترس نبود؛ نسخهٔ CSV از جدول واردشده نگهداری شده است.")
    if record["is_builtin"]:
        st.info("این دادهٔ داخلی محافظت شده است. آمار بدون وزن‌دهی، نمایندهٔ جمعیت کشور نیست؛ متغیرهای طراحی پیمایش در فایل اصلی حفظ شده‌اند.")
    available = True
    try:
        catalog.verify(identifier)
        st.success("فایل‌ها، فراداده و SHA-256 بررسی شدند.")
    except StorageError as exc:
        available = False
        st.error(str(exc))
    if available:
        mapping = json.loads(record["column_mapping_json"])
        st.subheader("متغیرها و نگاشت‌ها")
        with st.expander("ستون‌های اصلی و استاندارد", expanded=True):
            st.write("ستون‌های اصلی:")
            st.dataframe(pd.DataFrame({"نام ستون اصلی": metadata["original_columns"]}), hide_index=True, width="stretch")
            st.dataframe(pd.DataFrame([
                {"فیلد استاندارد": field, "مبدأ": describe_selection(tuple(source) if isinstance(source, list) else source)}
                for field, source in mapping.items() if source is not None
            ]), hide_index=True, width="stretch")
        if st.button("مشاهدهٔ پیش‌نمایش و مقادیر گمشده", key=f"library_preview_{identifier}"):
            st.session_state["library_preview_id"] = identifier
        if st.session_state.get("library_preview_id") == identifier:
            frame = catalog.load(identifier)
            st.dataframe(frame.head(20), hide_index=True, width="stretch")
            st.dataframe(quality_summary(frame)["profile"], hide_index=True, width="stretch")
        if st.button("انتخاب به‌عنوان دیتاست فعال", key=f"library_activate_{identifier}"):
            ActiveDatasetService(catalog).activate(identifier, st.session_state)
            st.success("دیتاست فعال شد و شناسهٔ آن برای بازیابی پس از راه‌اندازی مجدد ثبت شد.")
        with st.expander("دریافت فایل‌ها"):
            st.caption("فایل اصلی با تمام ستون‌ها و پیش‌نمایش استاندارد جداگانه قابل دریافت‌اند.")
            if st.button("آماده‌سازی فایل‌های دانلود", key=f"library_prepare_export_{identifier}"):
                st.session_state["library_export_id"] = identifier
            if st.session_state.get("library_export_id") == identifier:
                original, filename = catalog.export(identifier, original=True)
                canonical, _ = catalog.export(identifier)
                st.download_button("دریافت فایل اصلی", original, file_name=filename, key=f"library_original_{identifier}", on_click="ignore")
                st.download_button("دریافت CSV استاندارد", canonical, file_name="canonical.csv", mime="text/csv", key=f"library_canonical_{identifier}", on_click="ignore")
    if not record["is_builtin"]:
        if available:
            with st.expander("ویرایش نام و توضیحات"):
                with st.form(f"library_edit_{identifier}"):
                    name = st.text_input("نام جدید", value=record["name"], max_chars=200)
                    description = st.text_area("توضیحات", value=record["description"], max_chars=5000)
                    submit = st.form_submit_button("ثبت ویرایش")
                if submit:
                    duplicates = catalog.duplicates(name, "")
                    if any(other != identifier for other in duplicates["name"]):
                        st.session_state["library_warning"] = "نام مشابه در کتابخانه موجود است؛ شناسه و داده‌های هر نسخه مستقل می‌مانند."
                    catalog.update(identifier, name=name, description=description)
                    st.session_state["library_notice"] = "نام و توضیحات به‌روزرسانی شدند؛ داده‌ها تغییر نکردند."
                    st.rerun()
        with st.expander("حذف دیتاست کاربر"):
            st.warning("حذف، فایل‌های مدیریت‌شده و رکورد کتابخانه را پاک می‌کند و قابل بازگشت نیست.")
            confirmed = st.checkbox("حذف دائمی این دیتاست و فایل‌های آن را تأیید می‌کنم.", key=f"library_delete_confirm_{identifier}")
            if st.button("حذف دائمی دیتاست", key=f"library_delete_{identifier}"):
                if not confirmed:
                    st.error("ابتدا گزینهٔ تأیید حذف را انتخاب کنید.")
                else:
                    catalog.delete(identifier, confirmed=True)
                    if st.session_state.get("active_dataset_id") == identifier:
                        ActiveDatasetService.clear_session(st.session_state)
                    st.session_state["library_notice"] = "دیتاست حذف شد."
                    st.rerun()


def render_library_page() -> None:
    st.title("کتابخانه دیتاست‌ها")
    st.caption("ذخیره، انتخاب و مدیریت مجموعه‌داده‌های پژوهشی روی دستگاه میزبان")
    st.warning(PRIVACY_NOTICE)
    st.caption("صرفاً برای پژوهش در محیط محلی کنترل‌شده؛ این نسخه ادعای امنیت پزشکی تولیدی یا انطباق HIPAA ندارد.")
    try:
        catalog = get_catalog()
        with st.spinner("در حال بررسی فهرست کتابخانه…"):
            builtin = catalog.ensure_builtin()
        if builtin is None:
            st.info("فایل آمادهٔ NHANES موجود نیست؛ برای تهیهٔ آن اسکریپت‌های دانلود و ساخت فاز ۲ را اجرا کنید. دانلود خودکار انجام نمی‌شود.")
            st.code("python scripts/download_nhanes.py\npython scripts/build_nhanes_dataset.py", language="bash")
        active = ActiveDatasetService(catalog)
        previous = st.session_state.get("active_dataset_id") or catalog.repository.active_id()
        active.load_active(st.session_state)
        if previous and not st.session_state.get("active_dataset_id"):
            st.warning("انتخاب فعال قبلی موجود یا سالم نیست؛ انتخاب نامعتبر پاک شد.")
        if st.session_state.get("active_dataset_id"):
            record = catalog.require(st.session_state["active_dataset_id"])
            st.success("دیتاست فعال: " + record["name"])
        if notice := st.session_state.pop("library_notice", None):
            st.success(notice)
        if warning := st.session_state.pop("library_warning", None):
            st.warning(warning)
        summary = catalog.repository.overview()
        st.header("نمای کلی")
        st.write(f"کل دیتاست‌های آماده: {summary['total']:,} · فایل کاربر: {summary['uploaded']:,} · داخلی: {summary['builtin']:,}")
        st.write(f"مجموع ردیف‌های ثبت‌شده: {summary['participants']:,}")
        st.caption("این مجموع، جمع ردیف‌هاست؛ افراد مشترک میان دیتاست‌ها یا نسخه‌های تکراری حذف نمی‌شوند.")
        search = st.text_input("جست‌وجوی نام دیتاست", key="library_search")
        source = st.selectbox("نوع منبع", [None, "uploaded", "builtin_nhanes"], format_func=lambda value: SOURCE_LABELS.get(value, "همهٔ منابع"), key="library_source_filter")
        order = st.selectbox("مرتب‌سازی", ["newest", "oldest", "participants", "name"], format_func=lambda value: {"newest": "جدیدترین ثبت", "oldest": "قدیمی‌ترین ثبت", "participants": "بیشترین تعداد شرکت‌کننده", "name": "نام دیتاست"}[value], key="library_sort")
        records = catalog.repository.list(search=search, source=source, sort=order)
        if records:
            st.dataframe(pd.DataFrame([
                {"نام": row["name"], "منبع": SOURCE_LABELS[row["source_type"]], "شرکت‌کننده / ردیف": row["row_count"], "ستون اصلی": row["column_count"], "ثبت": row["created_at"], "ویرایش": row["updated_at"], "قالب": row["original_format"].upper(), "ذخیره‌سازی": catalog.status(row["id"])} for row in records
            ]), hide_index=True, width="stretch")
            identifiers = [row["id"] for row in records]
            labels = {row["id"]: row["name"] + " · " + row["id"][:8] for row in records}
            # A rename changes formatted labels. Give the widget a new identity
            # while keeping the real UUID separately, so an old browser label can
            # never be passed to the storage service as an identifier.
            version = digest_bytes(json.dumps(labels, sort_keys=True).encode("utf-8"))[:12]
            previous_id = st.session_state.get("library_detail_id")
            options = [None, *identifiers]
            selected = st.selectbox("انتخاب دیتاست برای جزئیات", options, index=options.index(previous_id) if previous_id in options else 0, format_func=lambda value: labels.get(value, "انتخاب کنید"), key=f"library_selected_{version}")
            if selected not in identifiers:
                selected = None
            st.session_state["library_detail_id"] = selected
            if selected:
                render_details(catalog, selected)
        else:
            st.info("دیتاستی با این فیلتر پیدا نشد. پس از تأیید نگاشت در صفحهٔ ورود، گزینهٔ ذخیره را انتخاب کنید.")
        with st.expander("بررسی یکپارچگی ذخیره‌سازی"):
            st.caption("بررسی کامل، وجود فایل‌ها و SHA-256 را می‌سنجد؛ فایل یا پوشهٔ ناشناخته به‌صورت خودکار حذف نمی‌شود.")
            if st.button("اجرای بررسی یکپارچگی", key="library_consistency"):
                with st.spinner("در حال بررسی فایل‌های ثبت‌شده…"):
                    report = catalog.consistency()
                st.write(f"بررسی‌شده: {report['checked']} · نامعتبر یا حذف ناقص: {len(report['invalid_ids'])} · پوشهٔ ثبت‌نشده: {len(report['unregistered_directories'])}")
                if report["invalid_ids"] or report["unregistered_directories"]:
                    st.warning("موارد نیازمند بررسی وجود دارد؛ از راهنمای بازیابی کتابخانه و نسخهٔ پشتیبان استفاده کنید.")
                    st.code("\n".join(report["invalid_ids"] + report["unregistered_directories"]), language=None)
                else:
                    st.success("یکپارچگی همهٔ فایل‌های ثبت‌شده تأیید شد.")
    except STORAGE_EXCEPTIONS:
        show_storage_error()
