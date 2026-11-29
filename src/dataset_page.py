"""Streamlit dataset management page; original and canonical data stay separate."""

import hashlib

import pandas as pd
import streamlit as st

from .data.dataset_import import DatasetImportError, parse_upload, upload_token, validate_upload, worksheet_names
from .data.dataset_session import clear_dataset, set_dataset, update_mapping
from .data.dataset_validation import quality_summary, validate_mapping
from .data.nhanes_loader import PROJECT_ROOT, NhanesDataError, load_prepared_adults
from .data.schema import SCHEMA, csv_template, describe_selection, reading_group


def render_nhanes_import() -> None:
    with st.container(border=True):
        st.subheader("۱. دریافت دادهٔ آمادهٔ NHANES")
        st.write("دادهٔ پژوهشی بزرگسالان، تهیه‌شده از منابع رسمی CDC در دورهٔ اوت ۲۰۲۱ تا اوت ۲۰۲۳.")
        path = PROJECT_ROOT / "data" / "processed" / "nhanes_adults.csv"
        if path.is_file():
            if st.button("بارگذاری دادهٔ NHANES", key="dataset_load_nhanes"):
                try:
                    token = f"nhanes:{path.stat().st_mtime_ns}:{path.stat().st_size}"
                    current = st.session_state.get("dataset_current")
                    if current is None or current["token"] != token:
                        with st.spinner("در حال خواندن دادهٔ آماده…"):
                            frame = load_prepared_adults(path)
                            set_dataset(st.session_state, frame, name=path.name, source="CDC NHANES · اوت ۲۰۲۱ تا اوت ۲۰۲۳ · بزرگسالان ۲۰ سال و بیشتر", token=token, source_type="builtin_nhanes", original_filename=path.name)
                    st.success("دادهٔ آمادهٔ NHANES بارگذاری شد.")
                except (NhanesDataError, OSError):
                    st.error("فایل آمادهٔ NHANES معتبر یا قابل خواندن نیست؛ آن را با اسکریپت‌های فاز ۲ بازسازی کنید.")
        else:
            st.warning("فایل آمادهٔ NHANES در این دستگاه موجود نیست. از پوشهٔ پروژه و در محیط مجازی، دستورهای زیر را اجرا کنید:")
            st.code("python scripts/download_nhanes.py\npython scripts/build_nhanes_dataset.py", language="bash")
        st.caption("داده‌ای به‌صورت خودکار دانلود نمی‌شود. آمار این نمونه بدون وزن‌دهی، نمایندهٔ جمعیت کشور نیست.")


def render_custom_import() -> None:
    with st.container(border=True):
        st.subheader("۲. ورود مجموعه‌دادهٔ شخصی")
        st.caption("CSV یا XLSX · حداکثر ۲۰ مگابایت · نگهداری در نشست؛ ذخیرهٔ دائمی فقط با انتخاب صریح شما انجام می‌شود.")
        epoch = st.session_state.get("dataset_epoch", 0)
        uploaded = st.file_uploader("انتخاب فایل داده", type=["csv", "xlsx"], key=f"dataset_upload_{epoch}")
        if uploaded is not None:
            try:
                content = uploaded.getvalue()
                suffix = validate_upload(uploaded.name, content)
                digest = hashlib.sha256(content).hexdigest()
                sheet, encoding, delimiter = None, "utf-8-sig", ","
                if suffix == ".xlsx":
                    info = st.session_state.get("dataset_workbook")
                    if info is None or info["digest"] != digest:
                        with st.spinner("در حال بررسی برگه‌های اکسل…"):
                            info = {"digest": digest, "sheets": worksheet_names(uploaded.name, content)}
                        st.session_state["dataset_workbook"] = info
                    choices = st.session_state.setdefault("dataset_sheet_choices", {})
                    previous = choices.get(digest, info["sheets"][0])
                    sheet = st.selectbox("برگهٔ اکسل", info["sheets"], index=info["sheets"].index(previous), key=f"dataset_sheet_{digest}")
                    choices[digest] = sheet
                else:
                    encoding = st.selectbox("کدگذاری CSV", ["utf-8-sig", "utf-16", "cp1256"], key="dataset_encoding", help="UTF-8 انتخاب پیش‌فرض است؛ برای فایل فارسی قدیمی می‌توانید cp1256 را انتخاب کنید.")
                    delimiter = st.selectbox("جداکنندهٔ CSV", [",", ";", "\t"], format_func=lambda value: {",": "ویرگول (,)", ";": "نقطه‌ویرگول (;)", "\t": "تب"}[value], key="dataset_delimiter")
                if st.button("خواندن فایل انتخاب‌شده", key="dataset_read_upload"):
                    token = upload_token(uploaded.name, content, sheet, encoding, delimiter)
                    current = st.session_state.get("dataset_current")
                    if current is None or current["token"] != token:
                        with st.spinner("در حال خواندن و بررسی فایل…"):
                            frame = parse_upload(uploaded.name, content, sheet_name=sheet, encoding=encoding, delimiter=delimiter)
                            name = f"{uploaded.name} · {sheet}" if sheet else uploaded.name
                            set_dataset(st.session_state, frame, name=name, source="فایل کاربر · ذخیرهٔ موقت در نشست", token=token, original_bytes=content, original_filename=uploaded.name, import_options={"sheet_name": sheet, "encoding": encoding, "delimiter": delimiter})
                    st.success("فایل خوانده شد؛ نگاشت ستون‌ها را بازبینی و تأیید کنید.")
            except DatasetImportError as exc:
                st.error(str(exc))
        with st.expander("قالب خالی CSV و راهنمای واحدها"):
            st.write("فقط فشار سیستولیک و دیاستولیک الزامی‌اند (mmHg). سن بر حسب سال، نبض بر حسب ضربه در دقیقه، وزن بر حسب کیلوگرم، قد و دور کمر بر حسب سانتی‌متر و BMI بر حسب kg/m² است.")
            st.caption("شناسه، جنسیت، سابقهٔ خوداظهاری و مصرف دارو اختیاری‌اند. کدگذاری این ستون‌ها را در پژوهش خود مستند کنید؛ پاسخ گمشده به معنی «خیر» نیست.")
            st.download_button("دریافت قالب CSV بدون رکورد", data=csv_template(), file_name="blood_pressure_template.csv", mime="text/csv", key="dataset_template", on_click="ignore")


def render_mapping(current: dict) -> None:
    st.subheader("بازبینی و نگاشت ستون‌ها")
    st.write("پیشنهادهای خودکار فقط بر پایهٔ نام ستون‌اند. معنا، واحد و کدگذاری را بازبینی کنید؛ سپس نگاشت را تأیید کنید.")
    suggestions = current["suggestions"]
    with st.expander("مشاهدهٔ تشخیص خودکار ستون‌ها"):
        statuses = {"detected": "پیشنهاد نیازمند تأیید", "ambiguous": "مبهم؛ انتخاب دستی لازم است", "missing": "یافت نشد"}
        st.dataframe(pd.DataFrame([
            {"فیلد استاندارد": field, "پیشنهاد": describe_selection(info["selection"]), "وضعیت": statuses[info["status"]]} for field, info in suggestions.items()
        ]), hide_index=True, width="stretch")
    columns = list(current["original"].columns)
    chosen = {}
    # Two columns stack automatically on narrow screens.
    for position in range(0, len(SCHEMA), 2):
        panels = st.columns(2)
        for panel, canonical in zip(panels, list(SCHEMA)[position:position + 2]):
            definition = SCHEMA[canonical]
            options = [None, *columns]
            group = reading_group(columns, canonical)
            if len(group) >= 2:
                options.append(group)
            selection = current["mapping"].get(canonical)
            with panel:
                chosen[canonical] = st.selectbox(
                    definition.label + (" *" if definition.required else ""), options,
                    index=options.index(selection) if selection in options else 0,
                    format_func=describe_selection, key=f"dataset_map_{canonical}",
                    help=f"{canonical}" + (f" · واحد مورد انتظار: {definition.unit}" if definition.unit else ""),
                )
    update_mapping(current, chosen)
    result = validate_mapping(current["original"], chosen)
    if result.errors:
        for error in result.errors:
            st.error(error)
    else:
        st.success("حداقل ستون‌های لازم و مقدار عددی قابل استفاده وجود دارد. این تأیید، اعتبار بالینی یا آمادگی برای همهٔ تحلیل‌ها را نشان نمی‌دهد.")
    if result.warnings:
        with st.expander(f"هشدارهای کیفیت و تبدیل عددی ({len(result.warnings)})", expanded=True):
            for warning in result.warnings:
                st.warning(warning)
    st.caption("تبدیل عددی فقط در نسخهٔ استاندارد انجام می‌شود؛ متن نامعتبر یا مقدار نامتناهی به‌وضوح گزارش می‌شود و در آن نسخه گمشده است. دادهٔ اصلی، ردیف‌های مشکوک و مقادیر گمشده حفظ می‌شوند.")
    if st.button("تأیید نگاشت و ساخت پیش‌نمایش استاندارد", key="dataset_confirm_mapping"):
        if result.valid:
            current["canonical"] = result.canonical.copy(deep=True)
            current["confirmed_mapping"] = chosen.copy()
            st.success("پیش‌نمایش استاندارد در نشست فعلی آماده شد.")
        else:
            st.error("ابتدا خطاهای نگاشت و ستون‌های الزامی را اصلاح کنید.")
    if current["canonical"] is not None:
        st.subheader("پیش‌نمایش استاندارد")
        st.dataframe(pd.DataFrame([
            {"نام استاندارد": canonical, "ستون مبدأ": describe_selection(selection)} for canonical, selection in current["confirmed_mapping"].items() if selection is not None
        ]), hide_index=True, width="stretch")
        st.caption("۲۰ ردیف نخست · ستون‌های اختیاریِ نگاشت‌نشده نمایش داده نمی‌شوند. دادهٔ اصلی جداگانه حفظ شده است.")
        st.dataframe(current["canonical"].head(20), hide_index=True, width="stretch")
        from .library_page import render_save_option
        render_save_option(current)


def render_dataset_page() -> None:
    st.title("ورود و دریافت داده‌ها")
    st.caption("ورود داده، بازبینی ساختار و آماده‌سازی نمای استاندارد برای مراحل بعدی پژوهش")
    st.info("صرفاً برای استفادهٔ پژوهشی؛ این بخش تشخیص پزشکی یا پیش‌بینی انجام نمی‌دهد.")
    render_nhanes_import()
    render_custom_import()
    st.header("۳. پیش‌نمایش و کیفیت اولیه")
    current = st.session_state.get("dataset_current")
    if current is None:
        st.info("برای مشاهدهٔ پیش‌نمایش، دادهٔ آمادهٔ NHANES یا فایل خود را بارگذاری کنید.")
        return
    st.write("**مجموعه‌داده:**", current["name"])
    st.caption(current["source"])
    st.button("پاک‌کردن دادهٔ نشست", key="dataset_clear", on_click=clear_dataset, args=(st.session_state,))
    summary = quality_summary(current["original"])
    st.write(f"**ردیف‌ها:** {summary['rows']:,} · **ستون‌ها:** {summary['columns']:,}")
    st.write(f"ستون عددی: {summary['numeric_columns']:,} · ستون غیرعددی/دسته‌ای: {summary['categorical_columns']:,} · ردیف تکراری (پس از نخستین رخداد): {summary['duplicate_rows']:,}")
    with st.expander("دادهٔ اصلی: ۲۰ ردیف نخست و همهٔ ستون‌ها", expanded=True):
        st.dataframe(current["original"].head(20), hide_index=True, width="stretch")
    with st.expander("نام ستون‌ها، نوع داده و مقادیر گمشده", expanded=True):
        st.dataframe(summary["profile"], hide_index=True, width="stretch")
    render_mapping(current)
