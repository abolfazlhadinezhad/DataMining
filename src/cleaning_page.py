"""Persian cleaning workflow; transformations and persistence stay in services."""

import json
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .data.cleaning.missing_values import protected_columns
from .data.cleaning.pipeline import CleaningError, quality_report, validate_configuration
from .data.dataset_validation import numeric_series
from .data.schema import SCHEMA, describe_selection
from .data.validation import unit_metadata
from .data.column_roles import column_roles
from .library_page import SOURCE_LABELS, STORAGE_EXCEPTIONS, show_storage_error
from .storage import get_catalog
from .storage.active import ActiveDatasetService
from .storage.files import StorageError, digest_bytes, json_text
from .storage.processing import ProcessingRunService

try:
    from .ui.typography import style_plotly_figure
except ImportError:
    # Allows Phase 5 to run against Phase 4 while the independent typography
    # migration remains uncommitted. The installed migration supplies the helper.
    def style_plotly_figure(figure):
        return figure.update_layout(font={"family": "IRANSansX, Tahoma, sans-serif"})


OP_LABELS = {"missing": "مقادیر گمشده", "duplicates": "ردیف‌های تکراری", "invalid": "مقادیر نامعتبر", "outliers": "غربالگری دادهٔ پرت"}
STRATEGIES = {"keep": "حفظ بدون تغییر", "drop_rows": "حذف ردیف دارای گمشدگی در ستون‌های منتخب",
              "drop_columns": "حذف ستون منتخب با گمشدگی بیش از آستانه", "mean": "جای‌گذاری میانگین عددی",
              "median": "جای‌گذاری میانهٔ عددی", "mode": "جای‌گذاری نمای دسته‌ای", "constant": "جای‌گذاری مقدار ثابت صریح"}
RULE_LABELS = {"non_numeric": "عدد نامعتبر", "infinite": "بی‌نهایت", "negative": "منفی در متغیر غیرمنفی", "zero": "صفر در متغیر مثبت"}


@st.cache_data(show_spinner=False, max_entries=8, ttl=600)
def cached_original(identifier, source_signature, _catalog):
    return _catalog.load(identifier, original=True)


@st.cache_data(show_spinner=False, max_entries=12, ttl=600)
def cached_quality(identifier, source_signature, mapping_json, config_json, source_type, _frame):
    return quality_report(_frame, json.loads(mapping_json), json.loads(config_json), source_type)


def chart(figure, key):
    st.plotly_chart(style_plotly_figure(figure), width="stretch", key=key)


def metrics(report):
    overview = report["profile"]["overview"]
    for column, (label, value) in zip(st.columns(4), [("ردیف", overview["rows"]), ("ستون", overview["columns"]), ("سلول گمشده", overview["missing_cells"]), ("ردیف تکراری اضافی", overview["duplicate_rows"])]):
        column.metric(label, f"{value:,}")
    st.write(f"گمشدگی کل: {overview['missing_percent']:.2f}٪ · ستون عددی: {overview['numeric_columns']} · ستون دسته‌ای: {overview['categorical_columns']} · رکورد دارای شناسهٔ تکراری: {report['duplicates']['duplicate_id_records']}")
    st.caption("تعداد ردیف‌ها لزوماً برابر تعداد افراد یکتا نیست. ستون ثابت: یک مقدار متمایز غیرگمشده؛ ستون خالی جداگانه گزارش می‌شود.")


def comparison(report):
    before, after = report["before"], report["after"]
    rows = []
    for label, source, key in [("ردیف", "overview", "rows"), ("ستون", "overview", "columns"),
                               ("سلول گمشده", "overview", "missing_cells"), ("تکرار اضافی", "overview", "duplicate_rows"),
                               ("سلول نامعتبر فنی", "validation", "invalid_cells"), ("ردیف نیازمند بازبینی", "validation", "suspicious_rows"),
                               ("ردیف پرچم‌خوردهٔ IQR", "outliers", "flagged_rows")]:
        b = before["profile"][source][key] if source == "overview" else before[source][key]
        a = after["profile"][source][key] if source == "overview" else after[source][key]
        rows.append({"شاخص": label, "پیش از اجرا": b, "پس از اجرا": a, "تغییر": a - b})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    types = [{"ستون": c, "نوع پیشین": before["dtypes"].get(c, "—"), "نوع پسین": after["dtypes"].get(c, "حذف‌شده")} for c in before["dtypes"]]
    with st.expander("نوع ستون‌ها و جزئیات عملیات"):
        st.dataframe(pd.DataFrame(types), hide_index=True, width="stretch")
        st.json(report["operations"], expanded=False)
    initial_changes = sum(len(s["changed_original_positions"]) for s in report.get("initial_derived_reconciliation", {}).get("features", {}).values())
    if initial_changes:
        st.warning(f"پیش از عملیات، {initial_changes} سلول مشتق‌شدهٔ ناسازگار یا نامعتبر روی کپی کاری باز‌محاسبه یا ناموجود شد؛ دادهٔ اصلی تغییر نکرد.")
    derived = report["after"].get("derived_consistency")
    if derived and not derived["analytical_ready"]:
        st.warning("بعضی متغیرهای مشتق‌شده به دلیل نبود وابستگی یا واحد معتبر در دسترس نیستند؛ فعال‌سازی تحلیلی آن‌ها مسدود است.")
    if derived:
        with st.expander("وضعیت سازگاری هفت متغیر مشتق‌شده"):
            st.json(derived)
    if not initial_changes and not any(op["changed"] for op in report["operations"]):
        st.info("عملیات انتخاب‌شده تغییری در داده‌ها ایجاد نکرده است.")
    st.caption("تغییر تعداد گمشدگی یا پرچم‌ها به‌تنهایی نشانهٔ بهبود کیفیت پژوهش نیست. حدود IQR در هر سمت از همان داده محاسبه می‌شوند و ممکن است تغییر کنند.")


def render_quality(frame, report, key):
    metrics(report)
    tabs = st.tabs(["پروفایل ستون‌ها", "تحلیل گمشدگی", "تکرارها", "اعتبارسنجی", "دادهٔ پرت"])
    profile = report["profile"]
    with tabs[0]:
        st.dataframe(pd.DataFrame(profile["columns"]), hide_index=True, width="stretch")
        st.caption("distinct_values تعداد مقادیر متمایز غیرگمشده است؛ unique_values تعداد مقادیری است که دقیقاً یک بار دیده می‌شوند. آمار عددی فقط از مقادیر متناهی محاسبه می‌شود.")
        for label, value in [("ستون‌های خالی", profile["overview"]["empty_columns"]), ("ستون‌های ثابت", profile["overview"]["constant_columns"]),
                             ("ستون‌های احتمالاً تکراری", profile["potentially_duplicated_columns"]), ("الگوهای گمشدگی یکسان؛ نیازمند تفسیر پژوهشگر", profile["shared_missingness_patterns"])]:
            st.write(label, value or "موردی شناسایی نشد")
    with tabs[1]:
        table = pd.DataFrame([{k: c[k] for k in ("column", "missing", "missing_percent")} for c in profile["columns"]])
        st.dataframe(table, hide_index=True, width="stretch")
        if profile["overview"]["high_missingness_columns"]:
            st.warning("گمشدگی بیش از آستانهٔ انتخاب‌شده: " + "، ".join(profile["overview"]["high_missingness_columns"]))
        plot = table.sort_values("missing_percent").tail(60)
        chart(go.Figure(go.Bar(x=plot.missing_percent, y=plot.column, orientation="h", marker_color="#0F766E")).update_layout(xaxis_title="درصد گمشدگی", yaxis_title="ستون", height=max(340, len(plot) * 20)), key + "_missing")
        st.caption("نمودار حداکثر ۶۰ ستون با بیشترین گمشدگی را نشان می‌دهد؛ جدول شامل همهٔ ستون‌هاست.")
        st.dataframe(pd.DataFrame(profile["missingness_distribution"]), hide_index=True, width="stretch")
        if st.checkbox("نمایش ماتریس گمشدگی (حداکثر ۲۰۰ ردیف و ۶۰ ستون اول)", key=key + "_matrix") and len(frame):
            sample = frame.iloc[:200, :60].isna().astype(int)
            chart(go.Figure(go.Heatmap(z=sample.to_numpy(), x=list(sample), y=list(range(len(sample))), zmin=0, zmax=1,
                colorscale=[[0, "#E2E8F0"], [1, "#0F766E"]], colorbar={"tickvals": [0, 1], "ticktext": ["موجود", "گمشده"]})).update_layout(xaxis_title="ستون", yaxis_title="موقعیت ردیف از صفر", height=360), key + "_heatmap")
    with tabs[2]:
        duplicates = report["duplicates"]
        st.write(f"ردیف تکراری اضافی: {duplicates['exact_extra_rows']} · شناسهٔ تکراری متمایز: {duplicates['duplicate_id_count']} · رکورد درگیر: {duplicates['duplicate_id_records']}")
        st.warning("شناسهٔ تکراری می‌تواند مراجعه یا اندازه‌گیری مجدد معتبر باشد. حذف پیش‌فرض انجام نمی‌شود.")
        subset = st.multiselect("ستون‌های مقایسهٔ تکرار؛ خالی یعنی همهٔ ستون‌ها", list(frame), key=key + "_duplicate_subset")
        if subset:
            mask = frame.duplicated(subset=subset, keep=False)
            st.write(f"رکوردهای درگیر در ستون‌های منتخب: {int(mask.sum())}")
            st.dataframe(frame.loc[mask].head(200), width="stretch")
        else:
            st.dataframe(frame.iloc[duplicates["exact_positions"]].head(200), width="stretch")
        if duplicates["participant_column"]:
            affected = frame.iloc[duplicates["participant_positions"]]
            st.write("شناسه‌های درگیر", affected[duplicates["participant_column"]].drop_duplicates().head(200).tolist())
            st.dataframe(affected.head(200), width="stretch")
        st.caption("پیش‌نمایش رکوردها به ۲۰۰ ردیف محدود است؛ شمارش‌ها بر پایهٔ تمام داده‌ها هستند.")
    with tabs[3]:
        validation = report["validation"]
        st.write(f"سلول نامعتبر فنی: {validation['invalid_cells']} · ردیف نیازمند بازبینی: {validation['suspicious_rows']}")
        if validation["missing_required_fields"]:
            st.warning("فیلدهای ضروری ناموجود: " + "، ".join(validation["missing_required_fields"]))
        if validation["unconfirmed_units"]:
            st.warning("واحدهای تأییدنشده: " + "، ".join(validation["unconfirmed_units"]) + "؛ تبدیل واحد انجام نمی‌شود.")
        if validation.get("unperformed_checks"):
            st.warning("برخی بررسی‌های فشار خون یا بازهٔ فنی به دلیل واحد نامشخص یا ناسازگار انجام نشد؛ نبود پرچم به معنی تأیید سازگاری نیست.")
            st.json(validation["unperformed_checks"], expanded=False)
        st.write("ستون‌های دارای نوع غیرمنتظره", validation["unexpected_types"])
        st.json(validation["units"], expanded=False)
        st.dataframe(pd.DataFrame([{k: i[k] for k in ("code", "column", "severity", "count", "rationale")} for i in validation["issues"]]), hide_index=True, width="stretch")
        if validation["issues"]:
            issue = st.selectbox("بررسی رکوردهای یک قاعده", list(range(len(validation["issues"]))), format_func=lambda i: validation["issues"][i]["column"] + " · " + validation["issues"][i]["code"], key=key + "_issue")
            st.dataframe(frame.iloc[validation["issues"][issue]["positions"]].head(200), width="stretch")
        st.info("خطای قالب عددی، گمشدگی و ترکیب غیرمعمول جداگانه گزارش می‌شوند. هیچ برچسب تشخیصی یا فشار خون بالا ساخته نمی‌شود.")
    with tabs[4]:
        outliers = report["outliers"]
        st.warning("دادهٔ پرت الزاماً اشتباه نیست. این غربالگری آماری است و کاربرد تشخیصی پزشکی ندارد.")
        st.write(f"ردیف پرچم‌خورده: {outliers['flagged_rows']} ({outliers['flagged_percent']:.2f}٪) · سلول پرچم‌خورده: {outliers['flagged_cells']}")
        st.dataframe(pd.DataFrame(outliers["bounds"]), hide_index=True, width="stretch")
        st.dataframe(pd.DataFrame(outliers["flags"]).head(200), hide_index=True, width="stretch")
        choices = [r["column"] for r in outliers["bounds"]]
        if choices:
            column = st.selectbox("ستون نمودار جعبه‌ای", choices, key=key + "_box_col")
            values, _ = numeric_series(frame[column])
            bounds = next(b for b in outliers["bounds"] if b["column"] == column)
            if bounds["lower"] is not None:
                inside = values.between(bounds["lower"], bounds["upper"])
                plot = go.Figure(go.Box(name=column, q1=[bounds["q1"]], median=[values.median()], q3=[bounds["q3"]],
                    lowerfence=[values[inside].min()], upperfence=[values[inside].max()], marker_color="#0F766E"))
                flagged = values[(values < bounds["lower"]) | (values > bounds["upper"])]
                if len(flagged):
                    plot.add_trace(go.Scatter(x=[column] * len(flagged), y=flagged, mode="markers", name="مقادیر پرچم‌خورده", marker_color="#C2410C"))
                chart(plot.update_layout(yaxis_title=column, height=350, showlegend=False), key + "_box")
                st.caption("شاخک‌ها و نقاط نمودار از ضریب انتخابی IQR استفاده می‌کنند؛ حدود آماری در جدول گزارش شده‌اند.")


def configuration_controls(frame, mapping, source_type, prefix, threshold, multiplier):
    roles = column_roles(frame, mapping)
    numeric = [c for c in frame if pd.api.types.is_numeric_dtype(frame[c]) and not pd.api.types.is_bool_dtype(frame[c]) and roles[c]["role"] in {"continuous", "unclassified_numeric"}]
    categorical = [c for c in frame if roles[c]["role"] == "categorical"]
    config = {"schema_version": 1, "operations": [], "missing_threshold": threshold, "iqr_multiplier": multiplier}
    with st.expander("نقش علمی ستون‌ها؛ مستقل از نوع ذخیره‌سازی"):
        st.dataframe(pd.DataFrame([{"ستون": c, "نقش": m["role"], "مبنای تعیین نقش": m["basis"]} for c, m in roles.items()]), hide_index=True, width="stretch")
        st.caption("شناسه، کد دسته‌ای، وزن و طراحی پیمایش اندازه‌گیری پیوسته نیستند. ستون عددی ناشناخته به‌صورت پیش‌فرض وارد IQR نمی‌شود؛ انتخاب صریح یا اعلام نقش در JSON لازم است.")
    with st.expander("بررسی و تأیید واحدهای اندازه‌گیری"):
        units = unit_metadata(mapping, source_type)
        for field, item in units.items():
            if source_type == "builtin_nhanes":
                st.caption(f"{SCHEMA[field].label}: {item['unit']} · مستند CDC")
            else:
                item["unit"] = st.text_input("واحد «" + SCHEMA[field].label + "»", key=prefix + "_unit_" + field)
                item["confirmed"] = st.checkbox("واحد «" + SCHEMA[field].label + "» را بررسی و تأیید کردم.", key=prefix + "_unit_confirm_" + field)
                item["source"] = "Explicit researcher confirmation" if item["confirmed"] else "User review required"
        config["units"] = units
    st.warning("جای‌گذاری می‌تواند توزیع و تفسیر دادهٔ پزشکی را تغییر دهد. ستون‌های پرسش‌نامه و گمشدگی ساختاری محافظت می‌شوند؛ پاسخ نامشخص، امتناع و گمشده به «خیر» تبدیل نمی‌شود.")
    extra_protected = st.multiselect("ستون‌های دیگر با گمشدگی ساختاری؛ جلوگیری از جای‌گذاری", list(frame), key=prefix + "_protected")
    config["protected_columns"] = extra_protected
    protected = protected_columns(frame, mapping, extra_protected)
    protected |= {c for c, m in roles.items() if m["role"] in {"identifier", "survey_design", "survey_weight", "count"}}
    order = st.multiselect("عملیات و ترتیب اجرا؛ ترتیب انتخاب حفظ می‌شود", list(OP_LABELS), format_func=OP_LABELS.get, key=prefix + "_order")
    for kind in order:
        with st.container(border=True):
            st.subheader(OP_LABELS[kind])
            op = {"type": kind}
            if kind == "missing":
                strategy = st.selectbox("راهبرد گمشدگی", list(STRATEGIES), format_func=STRATEGIES.get, key=prefix + "_missing_strategy")
                op["strategy"] = strategy
                choices = numeric if strategy in {"mean", "median"} else categorical if strategy == "mode" else list(frame)
                if strategy in {"mean", "median", "mode", "constant"}:
                    choices = [c for c in choices if c not in protected]
                    op["confirm_medical_risk"] = st.checkbox("خطر پژوهشی این جای‌گذاری را بررسی و تأیید می‌کنم.", key=prefix + "_impute_confirm")
                if strategy != "keep":
                    op["columns"] = st.multiselect("ستون‌های عملیات گمشدگی", choices, key=prefix + "_missing_columns_" + strategy)
                    if strategy == "drop_rows" and protected_columns(frame, mapping, extra_protected).intersection(op["columns"]):
                        st.warning("حذف ردیف بر پایهٔ گمشدگی ساختاری می‌تواند سوگیری انتخاب ایجاد کند؛ الگوی پرش پرسش‌نامه را بازبینی کنید. گمشده به معنی خیر نیست.")
                        op["confirmed"] = st.checkbox("خطر سوگیری انتخاب را بررسی کردم و حذف این ردیف‌ها را تأیید می‌کنم.", key=prefix + "_structural_drop_confirm")
                if strategy == "drop_columns":
                    op["threshold"] = st.number_input("حذف فقط در صورت درصد گمشدگی بیشتر از", 0.0, 100.0, threshold, key=prefix + "_drop_threshold")
                if strategy == "constant":
                    st.caption('مقدار را با قالب JSON وارد کنید؛ عدد: 0، متن: "نامشخص". گمشدگی ساختاری جای‌گذاری نمی‌شود.')
                    op["value"] = json.loads(st.text_input("مقدار ثابت صریح", '"نامشخص"', key=prefix + "_constant"))
            elif kind == "duplicates":
                op["kind"] = st.selectbox("نوع تکرار برای حذف", ["exact", "participant"], format_func=lambda v: "تکرار دقیق در ستون‌های منتخب" if v == "exact" else "شناسهٔ شرکت‌کنندهٔ تکراری", key=prefix + "_duplicate_kind")
                if op["kind"] == "exact":
                    op["columns"] = st.multiselect("ستون‌های حذف تکرار؛ خالی یعنی همه", list(frame), key=prefix + "_duplicate_columns")
                else:
                    st.warning("حذف شناسهٔ تکراری می‌تواند مراجعات معتبر را حذف کند؛ رکوردها را ابتدا بازبینی کنید.")
                op["keep"] = st.selectbox("رکورد باقی‌مانده", ["first", "last"], format_func=lambda v: "اولین" if v == "first" else "آخرین", key=prefix + "_keep")
                op["confirmed"] = st.checkbox("حذف رکوردهای تکراری مطابق این تنظیم را تأیید می‌کنم.", key=prefix + "_duplicate_confirm")
            elif kind == "invalid":
                op["action"] = st.selectbox("عملیات مقادیر نامعتبر", ["flag", "set_missing"], format_func=lambda v: "فقط پرچم‌گذاری" if v == "flag" else "تبدیل سلول منتخب به گمشده", key=prefix + "_invalid_action")
                if op["action"] == "set_missing":
                    op["columns"] = st.multiselect("ستون‌های تغییر مقدار نامعتبر", list(frame), key=prefix + "_invalid_columns")
                    op["codes"] = st.multiselect("قواعد فنی منتخب", list(RULE_LABELS), format_func=RULE_LABELS.get, key=prefix + "_invalid_rules")
                    op["confirmed"] = st.checkbox("تبدیل سلول‌های پرچم‌خوردهٔ منتخب به گمشده را تأیید می‌کنم.", key=prefix + "_invalid_confirm")
            else:
                op["columns"] = st.multiselect("ستون‌های عددی غربالگری", numeric, key=prefix + "_outlier_columns")
                op["multiplier"] = multiplier
                op["action"] = st.selectbox("عملیات دادهٔ پرت", ["flag", "remove"], format_func=lambda v: "فقط پرچم‌گذاری و حفظ مقادیر" if v == "flag" else "حذف ردیف پرچم‌خورده", key=prefix + "_outlier_action")
                if op["action"] == "remove":
                    op["confirmed"] = st.checkbox("حذف ردیف‌های پرچم‌خورده را پس از بازبینی علمی تأیید می‌کنم.", key=prefix + "_outlier_confirm")
            config["operations"].append(op)
    if st.checkbox("ویرایش پیشرفتهٔ پیکربندی JSON و ترتیب عملیات", key=prefix + "_advanced"):
        st.caption("برای نقش‌ها، واحد هر ستون و جفت خوانش‌ها از column_roles، column_units و measurement_pairs در JSON استفاده کنید. numeric_columns، outlier_columns و technical_ranges نیز پشتیبانی می‌شوند. واحد نامشخص یا متفاوت مقایسه نمی‌شود؛ تبدیل واحد انجام نمی‌شود.")
        config = json.loads(st.text_area("پیکربندی کامل", json_text(config), height=280, key=prefix + "_config_json"))
    return validate_configuration(config)


def history(runs, identifier, active, prefix):
    st.header("تاریخچهٔ پردازش")
    with st.expander("بررسی فقط‌خواندنی یکپارچگی اجراها و پوشه‌های ثبت‌نشده"):
        if st.button("بررسی پوشه‌های پردازش", key=prefix + "_processing_consistency"):
            result = runs.consistency(identifier)
            st.json(result)
            st.info(result["guidance"])
    records = runs.list(identifier)
    if not records:
        st.info("هنوز اجرای ذخیره‌شده‌ای برای این دیتاست وجود ندارد.")
        return
    st.dataframe(pd.DataFrame([{"نام اجرا": r["run_name"], "زمان ثبت": r["created_at"], "ردیف ورودی": r["input_rows"], "ستون ورودی": r["input_columns"],
        "ردیف خروجی": r["output_rows"], "ستون خروجی": r["output_columns"], "عملیات": "، ".join(OP_LABELS[o["operation"]["type"]] for o in json.loads(r["operations_json"])),
        "وضعیت": "موفق", "SHA-256 خروجی": r["output_sha256"]} for r in records]), hide_index=True, width="stretch")
    by_id = {r["id"]: r for r in records}
    selected = st.selectbox("انتخاب اجرای پیشین", [None, *by_id], format_func=lambda v: "انتخاب کنید" if v is None else by_id[v]["run_name"] + " · " + v[:8], key=prefix + "_history")
    if not selected:
        return
    record = runs.verify(selected)
    st.code(record["output_sha256"], language=None)
    st.dataframe(runs.load(selected).head(200), width="stretch")
    comparison(json.loads(record["quality_report_json"]))
    with st.expander("جزئیات پیکربندی و فرادادهٔ اجرا"):
        st.json(json.loads(record["configuration_json"]))
        st.json(json.loads(record["metadata_json"]), expanded=False)
    if st.button("فعال‌سازی این نسخه برای تحلیل", key=prefix + "_activate_run"):
        active.activate_processing(selected, st.session_state)
        st.success("نسخهٔ پردازش فعال شد؛ شناسهٔ دیتاست اصلی حفظ شد.")
    stem = re.sub(r"[^\w-]+", "_", record["run_name"]).strip("_")[:60] or "processing"
    for filename, label in [("cleaned.csv", "دریافت CSV پردازش‌شده"), ("configuration.json", "دریافت پیکربندی JSON"), ("quality_report.json", "دریافت گزارش کیفیت JSON")]:
        st.download_button(label, runs.export(selected, filename), file_name=f"{stem}_{selected[:8]}_{filename}", mime="text/csv" if filename.endswith("csv") else "application/json", key=prefix + "_export_" + filename)
    st.caption("نسخه‌های تاریخچه قابل ویرایش یا بازنویسی نیستند. CSV عمومی سلول گمشده را خالی می‌گذارد؛ snapshot داخلی، نوع ستون و نشانگر گمشدگی را نگه می‌دارد.")


def render_cleaning_page():
    st.html('<style>[data-testid="stMainBlockContainer"] {direction: rtl;}</style>')
    st.title("پاک‌سازی و آماده‌سازی داده‌ها")
    st.caption("فاز ۵ از ۲۰ · بررسی کیفیت، پیش‌نمایش و نسخه‌های پژوهشی قابل بازتولید")
    st.warning("صرفاً برای پژوهش؛ غربالگری کیفیت، تشخیص پزشکی نیست. آمار NHANES در این صفحه بدون وزن‌دهی است و نمایندهٔ جمعیت ملی نیست.")
    try:
        catalog = get_catalog()
        catalog.ensure_builtin()
        active = ActiveDatasetService(catalog)
        active.load_active(st.session_state)
        records = [r for r in catalog.repository.list() if r["status"] == "ready"]
        by_id = {r["id"]: r for r in records}
        options = [None, *by_id]
        current = st.session_state.get("active_dataset_id")
        selected = st.selectbox("انتخاب دیتاست از کتابخانه", options, index=options.index(current) if current in options else 0,
            format_func=lambda v: "انتخاب کنید" if v is None else by_id[v]["name"] + " · " + v[:8], key="clean_dataset")
        if not selected:
            st.info("برای شروع، یک دیتاست ذخیره‌شده از کتابخانه انتخاب کنید. ورود فایل از صفحهٔ ورود و دریافت داده‌ها انجام می‌شود.")
            st.page_link("pages/2_Dataset_Library.py", label="بازکردن کتابخانه دیتاست‌ها")
            return
        if current != selected:
            active.activate(selected, st.session_state)
        record = catalog.verify(selected)
        try:
            active.load_working(st.session_state)
        except StorageError as exc:
            st.error(str(exc))
            st.warning("نسخهٔ تحلیلی دیگری خودکار جایگزین نشد. برای بازگشت، دکمهٔ انتخاب نسخهٔ اصلی را صریح بزنید.")
        if st.session_state.get("active_selection_warning"):
            st.warning(st.session_state["active_selection_warning"])
        prefix = "clean_" + selected
        st.header("دیتاست فعال و منبع پردازش")
        st.write(record["name"])
        st.caption(f"{SOURCE_LABELS[record['source_type']]} · {record['row_count']:,} ردیف · {record['column_count']:,} ستون اصلی · فایل: {record['original_filename']}")
        st.caption("نسخهٔ تحلیلی فعال: " + (st.session_state.get("active_processing_run_id") or "نسخهٔ اصلی"))
        st.info("هر خط لوله از نسخهٔ اصلی با همهٔ ستون‌ها شروع می‌شود؛ نسخهٔ فعال پردازش‌شده ورودی ضمنی اجرای بعدی نیست. هیچ فایل اصلی یا اجرای قبلی بازنویسی نمی‌شود.")
        if st.button("بازگشت به نسخهٔ اصلی برای تحلیل", key=prefix + "_original"):
            active.use_original(st.session_state)
            st.rerun()
        mapping = json.loads(record["column_mapping_json"])
        with st.expander("ستون‌های اصلی، نگاشت‌ها و اثرانگشت منبع"):
            metadata = json.loads(record["metadata_json"])
            st.write(metadata["original_columns"])
            st.dataframe(pd.DataFrame([{"فیلد استاندارد": c, "ستون مبدأ": describe_selection(tuple(s) if isinstance(s, list) else s)} for c, s in mapping.items()]), hide_index=True, width="stretch")
            st.code(record["sha256"], language=None)
        signature = digest_bytes((record["sha256"] + record["metadata_json"] + record["column_mapping_json"]).encode())
        frame = cached_original(selected, signature, catalog)
        threshold = st.number_input("آستانهٔ هشدار درصد گمشدگی", 0.0, 100.0, 50.0, key=prefix + "_threshold")
        multiplier = st.number_input("ضریب IQR برای غربالگری آماری", min_value=0.1, value=1.5, step=0.1, key=prefix + "_multiplier")
        st.header("بررسی کیفیت داده‌ها")
        profile_clicked = st.button("اجرای پروفایل کیفیت", key="clean_profile")
        quality_area = st.container()
        st.header("پیکربندی خط لولهٔ پاک‌سازی")
        if record["is_builtin"]:
            st.info("هفت متغیر عددی مشتق‌شده با فرمول دقیق فاز ۲ روی کپی کاری باز‌محاسبه می‌شوند. حذف وابستگی، متغیر مربوط را ناموجود می‌کند و فعال‌سازی تحلیلی ناسازگار مسدود می‌شود.")
        try:
            config = configuration_controls(frame, mapping, record["source_type"], prefix, threshold, multiplier)
        except (ValueError, TypeError) as exc:
            st.error(str(exc))
            history(ProcessingRunService(catalog), selected, active, prefix)
            return
        config_token = digest_bytes((signature + json_text(config)).encode())
        if profile_clicked:
            st.session_state[prefix + "_profile_token"] = config_token
        with quality_area:
            if st.session_state.get(prefix + "_profile_token") == config_token:
                report = cached_quality(selected, signature, record["column_mapping_json"], json_text(config), record["source_type"], frame)
                render_quality(frame, report, prefix)
            else:
                st.info("برای محاسبهٔ پروفایل و پرچم‌ها دکمهٔ اجرا را بزنید. تغییر پیکربندی، گزارش قبلی را نامعتبر می‌کند.")
        for suffix in ("_preview", "_executed"):
            value = st.session_state.get(prefix + suffix)
            if value and value["token"] != config_token:
                st.session_state.pop(prefix + suffix, None)
        runs = ProcessingRunService(catalog)
        if st.button("پیش‌نمایش تغییرات پیشنهادی", key="clean_preview"):
            with st.spinner("در حال اجرای پیش‌نمایش روی کپی مستقل…"):
                result, checksum = runs.preview(selected, config)
                st.session_state[prefix + "_preview"] = {"token": config_token, "result": result, "checksum": checksum}
        preview = st.session_state.get(prefix + "_preview")
        if preview:
            st.subheader("مقایسهٔ پیش و پس از عملیات پیشنهادی")
            st.caption("دیتاست منبع: " + record["name"])
            comparison(preview["result"].report)
            summary = [{"مرحله": op["step"], "عملیات": OP_LABELS[op["operation"]["type"]], "تغییر داده": "بله" if op["changed"] else "خیر", "سلول درگیر": op.get("affected_cells", 0),
                        "سلول مشتق باز‌محاسبه‌شده": op.get("derived_affected_cells", 0),
                        "ردیف درگیر": len(op.get("removed_positions", op.get("affected_positions", [])))} for op in preview["result"].report["operations"]]
            st.dataframe(pd.DataFrame(summary), hide_index=True, width="stretch")
            st.dataframe(preview["result"].frame.head(100), width="stretch")
            confirmed = st.checkbox("پیش‌نمایش و تعداد سلول‌ها و ردیف‌های درگیر را بررسی کردم و اجرای این پیکربندی را تأیید می‌کنم.", key=prefix + "_execute_confirm_" + config_token)
            if st.button("اجرای خط لوله", disabled=not confirmed, key="clean_execute"):
                result, checksum = runs.preview(selected, config)
                if checksum != preview["checksum"]:
                    raise CleaningError("منبع یا خروجی تغییر کرده است؛ پیش‌نمایش را دوباره اجرا کنید.")
                st.session_state[prefix + "_executed"] = {"token": config_token, "result": result, "checksum": checksum}
        executed = st.session_state.get(prefix + "_executed")
        if executed:
            st.subheader("نتیجهٔ اجرا؛ هنوز در تاریخچه ذخیره نشده است")
            st.dataframe(executed["result"].frame.head(200), width="stretch")
            st.caption("پس از بررسی، نسخه را با نام مستقل ذخیره کنید. ذخیره، نسخهٔ تحلیلی فعال را خودکار تغییر نمی‌دهد.")
            name = st.text_input("نام نسخهٔ پردازش", "پاک‌سازی پژوهشی", max_chars=200, key=prefix + "_run_name")
            if st.button("ذخیرهٔ اجرای پردازش به‌عنوان نسخهٔ مستقل", key="clean_save"):
                saved = runs.save(selected, name, config, confirmed=True, expected_output_sha256=executed["checksum"])
                st.session_state[prefix + "_saved_notice"] = "اجرای مستقل ذخیره شد: " + saved["run_name"]
                st.session_state.pop(prefix + "_executed", None)
                st.session_state.pop(prefix + "_preview", None)
                st.rerun()
        if notice := st.session_state.pop(prefix + "_saved_notice", None):
            st.success(notice)
        history(runs, selected, active, prefix)
    except STORAGE_EXCEPTIONS:
        show_storage_error()
