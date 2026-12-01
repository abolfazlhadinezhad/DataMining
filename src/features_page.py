"""Simple Persian RTL workflow for the prespecified Phase 6 feature sets."""

import io
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .data.features import FeatureError, TARGET
from .library_page import STORAGE_EXCEPTIONS
from .storage import get_catalog
from .storage.features import FeatureRunService

try:
    from .ui.typography import style_plotly_figure
except ImportError:
    def style_plotly_figure(figure):
        return figure.update_layout(font={"family": "IRANSansX, Tahoma, sans-serif"})


def show_feature_run(service, dataset_id, run_id):
    report = json.loads(service.export(dataset_id, run_id, "inspection.json"))
    config = json.loads(service.export(dataset_id, run_id, "configuration.json"))
    frame = pd.read_csv(io.BytesIO(service.export(dataset_id, run_id)), dtype={"SEQN": object})
    st.subheader("مقایسهٔ پیش و پس از انتخاب ویژگی")
    st.dataframe(pd.DataFrame([
        {"شاخص": "ردیف", "جدول اصلی": report["source_rows"], "مجموعهٔ ویژگی": report["output_rows"]},
        {"شاخص": "ستون", "جدول اصلی": report["source_columns"], "مجموعهٔ ویژگی": report["predictor_count"] + 2},
    ]), hide_index=True, width="stretch")
    st.caption("تعداد ستون خروجی شامل ویژگی‌ها، یک هدف و یک شناسهٔ ردیابی است. X فقط ویژگی‌های جدول زیر را دارد.")
    if report["leakage"]["passed"]:
        st.success(f"کنترل نشت اطلاعات موفق: {report['predictor_count']} ویژگی بررسی شد؛ هدف، خوانش‌ها، شناسه و متغیرهای پیمایش وارد X نشده‌اند.")
    st.info(f"مجموعهٔ {config['feature_set']}: {report['output_rows']:,} شرکت‌کننده، {report['predictor_count']} ویژگی و هدف avg_systolic. تعداد {report['excluded_target_rows']:,} ردیف فاقد هدف معتبر کنار گذاشته شد. مقادیر گمشدهٔ ویژگی‌ها حفظ شدند.")
    st.subheader("بررسی ویژگی‌ها")
    inspection = report["inspection"]
    rows = [{"ویژگی": c["column"], "نوع داده": c["dtype"],
             "نقش": "دسته‌ای" if c["column"] in {"RIAGENDR", "BPQ020", "BPQ150", "BPQ080"} else "پیوسته",
             "گمشده": c["missing"], "درصد گمشدگی": round(c["missing_percent"], 2),
             "مقادیر متمایز": c["distinct_values"]} for c in inspection["columns"]]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with st.expander("تعریف ویژگی‌ها، نقش علمی و مقادیر یکتا"):
        definitions = [{"ویژگی": c["column"], "معنی": c["label"], "نقش علمی": c["scientific_role"],
                        "واحد": c["unit"], "مقادیر تک‌رخداد": c["unique_values"]} for c in inspection["columns"]]
        st.dataframe(pd.DataFrame(definitions), hide_index=True, width="stretch")
        st.caption("مقادیر متمایز، تعداد مقدارهای متفاوت غیرگمشده است؛ مقادیر تک‌رخداد دقیقاً یک بار دیده شده‌اند.")
    with st.expander("آمار توصیفی متغیرهای پیوسته"):
        stats = [{"ویژگی": c["column"], "واحد": c["unit"], **c["statistics"]} for c in inspection["columns"] if "statistics" in c]
        st.dataframe(pd.DataFrame(stats).rename(columns={"min": "کمینه", "max": "بیشینه", "mean": "میانگین", "median": "میانه", "std": "انحراف معیار", "q1": "چارک اول", "q3": "چارک سوم"}), hide_index=True, width="stretch")
    with st.expander("فراوانی دسته‌ها و معنای پاسخ‌ها"):
        st.dataframe(pd.DataFrame(inspection["categories"]).rename(columns={"column": "ویژگی", "value": "کد", "meaning": "معنی", "count": "تعداد", "percent": "درصد"}), hide_index=True, width="stretch")
        st.caption("کدها اسمی هستند: ۱ بله، ۲ خیر، ۷ امتناع، ۹ نمی‌دانم؛ خانهٔ خالی ناموجود است. این کدها متغیر پیوسته یا ترتیبی نیستند؛ کدگذاری مناسب در خط لولهٔ آموزشی فاز بعد انجام می‌شود.")
        if "questionnaire_skip_logic" in report:
            skip = report["questionnaire_skip_logic"]
            st.write(f"داروی ناموجود در مسیر پرش مستند: {skip['documented_skip_missing']:,}؛ ناموجود در افراد واجد پرسش: {skip['eligible_missing']:,}؛ ناموجود با وضعیت نامشخص: {skip['unknown_eligibility_missing']:,}.")
            st.caption("در BPQ020 پاسخ ۲، ۷ یا ۹ مستقیماً به BPQ080 می‌رود. BPQ030 شرط پاسخ به دارو نیست و وارد X نمی‌شود. هیچ پاسخی از این مسیر استنباط نمی‌شود.")
            if skip["responses_in_skip_path"]:
                st.warning(f"{skip['responses_in_skip_path']} پاسخ دارو با مسیر پرش ناسازگار است؛ کد اصلی حفظ شده و نیازمند بررسی پژوهشگر است.")
    with st.expander("همبستگی اکتشافی متغیرهای پیوسته", expanded=True):
        corr = pd.DataFrame(inspection["correlation"], dtype=float)
        figure = go.Figure(go.Heatmap(z=corr.to_numpy(), x=list(corr), y=list(corr.index),
            zmin=-1, zmax=1, colorscale="RdBu", text=corr.round(2).to_numpy(), texttemplate="%{text}"))
        figure.update_layout(height=340, margin=dict(l=10, r=10, t=15, b=20))
        st.plotly_chart(style_plotly_figure(figure), width="stretch", key="feature_correlation_" + run_id)
        st.caption("ضریب پیرسون بدون وزن‌دهی و با زوج‌های کامل محاسبه شده است؛ این تحلیل توصیفی است و هیچ ویژگی بر اساس آن خودکار حذف نمی‌شود.")
        st.dataframe(pd.DataFrame(inspection["correlation_pair_counts"]), width="stretch")
        st.caption("جدول بالا تعداد مشاهده‌های مشترک هر زوج را نشان می‌دهد. انتخاب با آستانهٔ آموخته‌شده به دادهٔ آموزشی فاز ۷ تعلق دارد.")
    with st.expander("ستون‌های کنارگذاشته‌شده و دلیل"):
        st.dataframe(pd.DataFrame(report["excluded_columns"]).rename(columns={"column": "ستون", "reason": "دلیل"}), hide_index=True, width="stretch")
    st.subheader("پیش‌نمایش دیتاست ویژگی")
    st.dataframe(frame.head(20), hide_index=True, width="stretch")
    st.caption("SEQN فقط برای ردیابی است؛ در فایل X.csv وجود ندارد. پیش‌نمایش حداکثر ۲۰ ردیف را نشان می‌دهد.")
    st.subheader("دریافت خروجی‌ها")
    for filename, label in [("dataset.csv", f"دریافت CSV مجموعهٔ {config['feature_set']}"), ("X.csv", "دریافت ویژگی‌ها؛ فقط X"),
                            ("y.csv", "دریافت هدف؛ فقط y"), ("traceability.csv", "دریافت اطلاعات ردیابی"),
                            ("configuration.json", "دریافت پیکربندی"), ("inspection.json", "دریافت گزارش بررسی")]:
        st.download_button(label, service.export(dataset_id, run_id, filename),
            file_name=f"features_{config['feature_set']}_{run_id}_{filename}",
            mime="text/csv" if filename.endswith(".csv") else "application/json", key=run_id + filename)


def render_features_page():
    st.html('<style>[data-testid="stMainBlockContainer"] {direction: rtl; text-align: right;}</style>')
    st.title("مهندسی و انتخاب ویژگی")
    st.caption("فاز ۶ از ۲۰ · مجموعه‌های علمی قابل بازتولید برای پژوهش فشار خون")
    st.info("هدف پژوهش میانگین سیستولیک است. جای‌گذاری مقادیر گمشده، استانداردسازی و انتخاب آماری به خط لولهٔ آموزش فاز ۷ تعلق دارد.")
    try:
        catalog = get_catalog()
        catalog.ensure_builtin()
        records = {r["id"]: r for r in catalog.repository.list() if r["status"] == "ready"}
        selected = st.selectbox("انتخاب دیتاست از کتابخانه", [None, *records],
            format_func=lambda v: "انتخاب کنید" if v is None else records[v]["name"], key="feature_dataset")
        if not selected:
            st.info("جدول اصلی بزرگسالان NHANES را از کتابخانه انتخاب کنید؛ فایل‌های ورودی در صفحهٔ مدیریت داده ثبت می‌شوند.")
            return
        record = catalog.verify(selected)
        st.write(f"منبع اصلی: {record['row_count']:,} ردیف و {record['column_count']} ستون")
        st.caption("ورودی هر اجرا جدول اصلی ثبت‌شده است؛ شناسهٔ منبع: " + selected)
        with st.expander("اثر انگشت و اطلاعات منبع"):
            st.code(record["sha256"], language=None)
            st.caption("خروجی‌ها در پوشهٔ مستقل هر اجرا ذخیره می‌شوند و نسخه‌های پیشین بازنویسی نمی‌شوند.")
        st.selectbox("انتخاب هدف", [TARGET], key="feature_target")
        confirmed = bool(record["is_builtin"])
        if not confirmed:
            confirmed = st.checkbox("تأیید می‌کنم این جدول از طرح و کدهای اصلی NHANES پیروی می‌کند، قد و دور کمر بر حسب سانتی‌متر هستند و ویژگی‌ها پیش از سنجش هدف در دسترس‌اند.", key="feature_schema_" + selected)
        use_ratio = st.checkbox("استفاده از نسبت دور کمر به قد به‌جای دور کمر (اختیاری)", key="feature_ratio")
        st.caption("نسخهٔ اصلی: سن، جنسیت ثبت‌شده، BMI و دور کمر. نسخهٔ جایگزین، نسبت دور کمر به قد را جایگزین دور کمر می‌کند؛ تعداد ویژگی‌ها ثابت می‌ماند.")
        st.write("مجموعهٔ A: RIDAGEYR، RIAGENDR، BMXBMI، BMXWAIST")
        st.write("مجموعهٔ B: ویژگی‌های A همراه با INDFMPIR، BPQ020، BPQ150، BPQ080")
        st.caption("مجموعهٔ A مبنای اصلی پژوهش است. مجموعهٔ B به سابقهٔ تشخیص و درمان وابسته است و فقط برای سناریویی مناسب است که این اطلاعات هنگام پیش‌بینی موجود باشند.")
        service = FeatureRunService(catalog)
        for name in ("A", "B"):
            if st.button(f"تولید و ذخیرهٔ مجموعهٔ {name}", key="feature_generate_" + name, disabled=not confirmed):
                manifest, _ = service.generate(selected, name, use_ratio=use_ratio, nhanes_schema_confirmed=confirmed)
                st.session_state["feature_history_" + selected] = manifest["id"]
                st.success("مجموعهٔ مستقل ذخیره شد؛ کنترل نشت اطلاعات موفق بود.")
        history = service.list(selected)
        if history:
            by_id = {r["id"]: r for r in history}
            run = st.selectbox("انتخاب مجموعهٔ تولیدشده", list(by_id), key="feature_history_" + selected,
                format_func=lambda v: f"{by_id[v]['configuration']['feature_set']} · " +
                    ("نسبت دور کمر به قد" if by_id[v]["configuration"]["waist_representation"] != "BMXWAIST" else "دور کمر") + " · " + by_id[v]["created_at"] + " · " + v[:8])
            st.caption("گزارش زیر پیکربندی اجرای انتخاب‌شده را نشان می‌دهد؛ تغییر گزینه‌های بالا فقط بر تولید بعدی اثر دارد.")
            show_feature_run(service, selected, run)
        else:
            st.info("پس از تولید A یا B، بررسی ویژگی‌ها، نتیجهٔ کنترل نشت، مقایسه و خروجی CSV نمایش داده می‌شود.")
    except FeatureError as exc:
        st.error(str(exc))
    except STORAGE_EXCEPTIONS as exc:
        st.error("خواندن یا تأیید یکپارچگی مجموعهٔ ویژگی ممکن نشد؛ فایل و منبع را بررسی کنید.")
        if isinstance(exc, ValueError):
            st.caption(str(exc))
