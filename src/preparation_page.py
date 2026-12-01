"""Persian Phase 7 page; splitting/fitting and persistence live in services."""

import io
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .data.features import FeatureError
from .data.preprocessing import PreprocessingError
from .library_page import STORAGE_EXCEPTIONS
from .storage import get_catalog
from .storage.preparation import PreparationService

try:
    from .ui.typography import style_plotly_figure
except ImportError:
    def style_plotly_figure(figure):
        return figure.update_layout(font={"family": "IRANSansX, Tahoma, sans-serif"})


def show_preparation(service, dataset_id, run_id):
    config = json.loads(service.export(dataset_id, run_id, "configuration.json"))
    report = json.loads(service.export(dataset_id, run_id, "report.json"))
    split = report["split"]
    st.header("نتیجهٔ تقسیم و پیش‌پردازش")
    st.caption(f"مجموعهٔ {config['feature_set']} · seed: {config['seed']} · سهم درخواستی آزمون: {100 * config['test_size']:.0f}٪ · " +
               ("با استانداردسازی عددی" if config["standardize"] else "بدون استانداردسازی عددی"))
    for column, partition, label in zip(st.columns(2), ["train", "test"], ["آموزش", "آزمون"]):
        column.metric(label, f"{split[partition + '_rows']:,}", f"{split[partition + '_percent']:.2f}٪", delta_color="off")
    st.write(f"گروه‌های آموزش: {split['train_groups']} · گروه‌های آزمون: {split['test_groups']} · افراد آموزش: {split['train_participants']:,} · افراد آزمون: {split['test_participants']:,}")
    method = "ترکیب طبقه و PSU پیمایش" if "SDMVSTRA" in split["method"] else "شناسهٔ شرکت‌کننده" if "GroupShuffleSplit" in split["method"] else "تقسیم تصادفی افراد یکتا"
    st.caption("مبنای تقسیم: " + method + ". در تقسیم گروهی، سهم درخواستی به تعداد گروه‌ها مربوط است؛ درصد واقعی افراد در بالا آمده است.")
    figure = go.Figure(go.Bar(x=["آموزش", "آزمون"], y=[split["train_rows"], split["test_rows"]],
                              text=[split["train_rows"], split["test_rows"]], textposition="auto", marker_color=["#0F766E", "#75A9BD"]))
    figure.update_layout(height=280, yaxis_title="تعداد رکورد", margin=dict(t=10, b=20))
    st.plotly_chart(style_plotly_figure(figure), width="stretch", key="preparation_chart_" + run_id)
    st.success("کنترل نشت موفق: هم‌پوشانی فرد و گروه صفر است؛ برازش فقط روی آموزش انجام شد. هدف، شناسه و اطلاعات پیمایش در X وجود ندارند و هدف تغییر نکرده است.")
    st.subheader("گمشدگی پیش و پس از تبدیل")
    st.dataframe(pd.DataFrame(report["missing_before"]).rename(columns={"feature": "ویژگی", "train_before": "آموزش پیش از تبدیل", "test_before": "آزمون پیش از تبدیل"}), hide_index=True, width="stretch")
    st.write(f"سلول ناموجود پس از تبدیل — آموزش: {report['missing_after']['train']}؛ آزمون: {report['missing_after']['test']}.")
    st.caption("پیوسته‌ها با میانهٔ آموزش جای‌گذاری شدند؛ ناموجودهای دسته‌ای به وضعیت مستقل تبدیل شدند. این تبدیل‌ها به هدف اعمال نمی‌شوند.")
    with st.expander("خلاصهٔ استانداردسازی عددی", expanded=True):
        statistics = pd.DataFrame(report["numerical_statistics"]).rename(columns={
            "feature": "ویژگی", "train_median": "میانه", "imputed_train_mean": "میانگین ورودی",
            "imputed_train_std_ddof0": "انحراف معیار ورودی", "output_train_mean": "میانگین خروجی",
            "output_train_std_ddof0": "انحراف معیار خروجی"})
        st.dataframe(statistics, hide_index=True, width="stretch")
        st.caption("همهٔ آمار این جدول مربوط به آموزش است؛ ورودی یعنی پس از جای‌گذاری و پیش از مقیاس. انحراف معیار با ddof=0 محاسبه شده است. حالت بدون استانداردسازی فقط جای‌گذاری و کدگذاری را اعمال می‌کند؛ دادهٔ اصلی تغییر نمی‌کند.")
    with st.expander("خلاصهٔ کدگذاری دسته‌ای"):
        st.dataframe(pd.DataFrame(report["categorical_encoding"]).rename(columns={"feature": "ویژگی", "category": "وضعیت", "train_count": "تعداد آموزش", "test_count": "تعداد آزمون"}), hide_index=True, width="stretch")
        st.caption("yes: بله؛ no: خیر؛ refused: امتناع؛ unknown: نمی‌دانم؛ missing: ناموجود. برای دارو structural_skip مسیر پرش مستند، missing_eligible ناموجود با امکان پاسخ و missing_unknown_eligibility وضعیت نامشخص است.")
        st.caption("واژگان از کدبوک ثابت است؛ دسته‌های غایب در آموزش ستون مستقل دارند. مقدار جدید خارج از واژگان در transform به بلوک صفر تبدیل می‌شود؛ هیچ ناموجودی پاسخ خیر فرض نمی‌شود.")
    st.write(f"تعداد ویژگی‌ها: {report['input_feature_count']} پیش از تبدیل ← {report['output_feature_count']} پس از کدگذاری.")
    with st.expander("پیش‌نمایش دادهٔ تبدیل‌شدهٔ آموزش و آزمون"):
        for partition, label in [("train", "آموزش"), ("test", "آزمون")]:
            st.write(label)
            frame = pd.read_csv(io.BytesIO(service.export(dataset_id, run_id, "X_" + partition + ".csv")))
            st.dataframe(frame.head(10), hide_index=True, width="stretch")
    with st.expander("بازتولید و اطلاعات منبع"):
        st.caption("UUID منبع: " + config["source"]["dataset_id"])
        st.code(config["source"]["source_sha256"], language=None)
        st.caption("نسخهٔ فاز ۶: " + (config["source"]["feature_run_id"] or "دادهٔ سفارشی اصلی"))
        st.write(config["feature_names"])
    st.warning("برای اعتبارسنجی متقابل آینده، پایپ‌لاین تازه و برازش‌نشده را داخل هر fold روی X خام آموزش برازش کنید. خروجی تبدیل‌شدهٔ این صفحه برای اعتبارسنجی متقابل آماده نیست.")
    st.subheader("دریافت خروجی‌های آماده‌سازی")
    for filename, label in [("X_train.csv", "دریافت ویژگی‌های آموزش"), ("X_test.csv", "دریافت ویژگی‌های آزمون"),
                            ("y_train.csv", "دریافت هدف آموزش"), ("y_test.csv", "دریافت هدف آزمون"),
                            ("assignments.csv", "دریافت تخصیص افراد و گروه‌ها؛ فقط ردیابی"),
                            ("configuration.json", "دریافت پیکربندی پایپ‌لاین"), ("report.json", "دریافت گزارش پیش‌پردازش")]:
        st.download_button(label, service.export(dataset_id, run_id, filename),
                           file_name=f"preparation_{run_id}_{filename}", mime="text/csv" if filename.endswith("csv") else "application/json", key=run_id + filename)


def render_preparation_page():
    st.html('<style>[data-testid="stMainBlockContainer"] {direction: rtl; text-align: right;}</style>')
    st.title("تقسیم داده و پیش‌پردازش")
    st.caption("فاز ۷ از ۲۰ · تقسیم قابل بازتولید و برازش تبدیل‌ها فقط روی آموزش")
    st.info("ورودی اصلی پژوهش، مجموعهٔ مصوب فاز ۶ از جدول اصلی NHANES است. هیچ مدلی در این صفحه آموزش داده نمی‌شود.")
    try:
        catalog = get_catalog()
        catalog.ensure_builtin()
        records = {r["id"]: r for r in catalog.repository.list() if r["status"] == "ready"}
        selected = st.selectbox("انتخاب منبع از کتابخانه", [None, *records], key="prep_dataset",
                                format_func=lambda v: "انتخاب کنید" if v is None else records[v]["name"])
        if not selected:
            st.info("ابتدا منبع اصلی را انتخاب کنید. مجموعه‌های A و B با تنظیمات تقسیم یکسان، تخصیص افراد یکسان خواهند داشت.")
            return
        record = catalog.verify(selected)
        feature_set = st.selectbox("مجموعهٔ ویژگی", ["A", "B"], key="prep_set", format_func=lambda v: "مجموعهٔ " + v)
        service = PreparationService(catalog)
        eligible = service.eligible_features(selected, feature_set)
        feature_id, confirmed = None, bool(record["is_builtin"])
        if eligible:
            runs = {r["id"]: r for r in eligible}
            feature_id = st.selectbox("نسخهٔ ورودی تأییدشدهٔ فاز ۶", list(runs),
                key="prep_feature_" + selected + feature_set, format_func=lambda v: runs[v]["created_at"] + " · " + v[:8])
        elif record["is_builtin"]:
            st.warning("ابتدا این مجموعه را در صفحهٔ مهندسی و انتخاب ویژگی تولید کنید.")
            st.page_link("pages/5_Feature_Engineering.py", label="بازکردن صفحهٔ فاز ۶")
            return
        if not record["is_builtin"]:
            confirmed = st.checkbox("تأیید می‌کنم کدها و نام‌ها با طرح NHANES سازگارند، ویژگی‌ها هنگام پیش‌بینی در دسترس‌اند و این منبع جای‌گذاری یا فیلتر آماری سراسری نشده است.", key="prep_custom_" + selected)
        st.caption("طرح اصلی: گروه‌بندی با ترکیب SDMVSTRA و SDMVPSU. در دادهٔ سفارشی فاقد این ستون‌ها، رکوردهای تکراری هر فرد کنار هم باقی می‌مانند.")
        percent = st.slider("سهم درخواستی آزمون (درصد)", 10, 50, 20, 5, key="prep_percent")
        seed = int(st.number_input("بذر تصادفی", min_value=0, max_value=2**32 - 1, value=42, step=1, key="prep_seed"))
        standardize = st.selectbox("تنظیم پیش‌پردازش عددی", [True, False], key="prep_scale",
            format_func=lambda v: "میانه و استانداردسازی؛ مناسب مدل‌های خطی آینده" if v else "فقط میانه؛ مناسب مدل‌های درختی آینده")
        st.caption("میانه و پارامترهای مقیاس از آموزش آموخته می‌شوند. کدگذاری OneHotEncoder در هر دو حالت فعال است.")
        if st.button("تولید پایپ‌لاین و ذخیرهٔ آماده‌سازی", key="prep_generate", disabled=not confirmed):
            manifest, _ = service.generate(selected, feature_set, feature_run_id=feature_id, custom_confirmed=confirmed,
                                            test_size=percent / 100, seed=seed, standardize=standardize)
            st.session_state["prep_history_" + selected] = manifest["id"]
            st.success("تقسیم و پیش‌پردازش در اجرای مستقل ذخیره شد.")
        history = service.list(selected)
        if history:
            by_id = {r["id"]: r for r in history}
            run = st.selectbox("انتخاب اجرای آماده‌سازی", list(by_id), key="prep_history_" + selected,
                format_func=lambda v: by_id[v]["configuration"]["feature_set"] + " · " + by_id[v]["created_at"] + " · " + v[:8])
            st.caption("نتیجهٔ زیر متعلق به اجرای ذخیره‌شدهٔ انتخابی است؛ تغییر گزینه‌های بالا فقط بر اجرای بعدی اثر دارد.")
            show_preparation(service, selected, run)
    except (PreprocessingError, FeatureError) as exc:
        st.error(str(exc))
    except STORAGE_EXCEPTIONS:
        st.error("منبع یا فایل آماده‌سازی قابل خواندن و تأیید نیست؛ یکپارچگی فایل‌ها را بررسی کنید.")
