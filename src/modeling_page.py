"""Persian model training and descriptive evaluation for Phase 8."""

import io
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .data.features import FeatureError
from .data.modeling import MODELS, MODEL_LABELS, ModelingError
from .data.preprocessing import PreprocessingError
from .library_page import STORAGE_EXCEPTIONS
from .storage import get_catalog
from .storage.modeling import ModelRunService
from .storage.preparation import PreparationService

try:
    from .ui.typography import style_plotly_figure
except ImportError:
    def style_plotly_figure(figure):
        return figure.update_layout(font={"family": "IRANSansX, Tahoma, sans-serif"})


def chart(figure, key):
    st.plotly_chart(style_plotly_figure(figure), width="stretch", key=key)


def show_model_run(service, dataset_id, run_id):
    report = json.loads(service.export(dataset_id, run_id, "report.json"))
    metrics = pd.DataFrame(report["metrics"])
    st.header("مقایسهٔ مدل‌ها")
    st.caption("نتایج اجرای ذخیره‌شده؛ MAE و RMSE بر حسب میلی‌متر جیوه و R² بدون واحد است. خطای کمتر و R² بیشتر بهتر است؛ آمار بدون وزن‌دهی است.")
    table = metrics.copy()
    table["model"] = table.model.map(MODEL_LABELS)
    table["partition"] = table.partition.map({"train": "آموزش", "test": "آزمون"})
    st.dataframe(table.rename(columns={"feature_set": "مجموعه", "model": "مدل", "partition": "بخش", "MAE": "MAE (mmHg)", "RMSE": "RMSE (mmHg)", "R2": "R²"}),
                 hide_index=True, width="stretch", height=min(500, len(table) * 35 + 38))
    for note in report["comparison"]:
        st.write(note)
    st.caption("این نتایج دقت بالینی یا رابطهٔ علّی را اثبات نمی‌کنند. B به آگاهی از تشخیص و درمان قبلی وابسته است؛ مناسب‌بودن آن به اطلاعات موجود هنگام پیش‌بینی بستگی دارد.")
    figure = go.Figure()
    for partition, label, color in [("train", "آموزش", "#0F766E"), ("test", "آزمون", "#75A9BD")]:
        subset = metrics[metrics.partition.eq(partition)]
        figure.add_bar(name=label, x=[r.feature_set + " · " + MODEL_LABELS[r.model] for r in subset.itertuples()],
                       y=subset.RMSE, marker_color=color)
    figure.update_layout(title="مقایسهٔ خطای مدل‌ها", yaxis_title="RMSE (mmHg)", barmode="group", height=400)
    chart(figure, "model_comparison_" + run_id)
    with st.expander("آلفای ریج و اعتبارسنجی گروهی آموزش", expanded=True):
        for name, result in report["feature_sets"].items():
            cv = result["ridge_cv"]
            if cv["best_alpha"] is not None:
                st.write(f"مجموعهٔ {name}: آلفای منتخب {cv['best_alpha']:g} از {len(cv['folds'])} fold گروهی آموزش.")
                rows = [{"آلفا": r["alpha"], "میانگین RMSE اعتبارسنجی (mmHg)": r["mean_validation_RMSE"],
                         "انحراف معیار RMSE بین foldها": r["std_validation_RMSE"]} for r in cv["results"]]
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("آلفا از بین ۰٫۱، ۱، ۱۰ و ۱۰۰ با کمترین میانگین RMSE در GroupKFold آموزش انتخاب شد؛ دادهٔ آزمون در انتخاب آن دخالت نداشت.")
    references = report["references"]
    first = next(iter(report["feature_sets"].values()))
    st.success(f"کنترل نشت موفق: {first['train_rows']:,} ردیف آموزش و {first['test_rows']:,} آزمون از تخصیص موجود فاز ۷؛ هم‌پوشانی فرد و گروه صفر است. پیش‌پردازش هر مدل و هر fold تازه برازش شد.")
    with st.expander("منبع و مرجع تقسیم"):
        st.code(report["source_sha256"], language=None)
        for reference in references:
            st.caption(f"مجموعهٔ {reference['feature_set']} · seed ثبت‌شده: {reference['seed']} · اجرای فاز ۷: {reference['preparation_id']}")
        st.caption("ماتریس تبدیل‌شدهٔ کل آموزش فاز ۷ وارد اعتبارسنجی متقابل نشده است؛ X خام و کارخانهٔ پایپ‌لاین همان فاز استفاده شدند.")
    predictions = pd.read_csv(io.BytesIO(service.export(dataset_id, run_id, "predictions.csv")), dtype={"SEQN": object})
    keys = [(name, model) for name, result in report["feature_sets"].items() for model in result["models"]]
    selected = st.selectbox("مدل برای نمودار و پیش‌نمایش", keys, key="model_plot_" + run_id,
                            format_func=lambda v: v[0] + " · " + MODEL_LABELS[v[1]])
    partition = st.selectbox("بخش نمایش نمودار", ["test", "train"], key="model_partition_" + run_id,
                             format_func=lambda v: "آزمون" if v == "test" else "آموزش؛ برازش‌شده")
    selected_rows = predictions[predictions.feature_set.eq(selected[0]) & predictions.model.eq(selected[1]) & predictions.partition.eq(partition)]
    st.subheader("مقدار واقعی و پیش‌بینی‌شده")
    scatter = go.Figure(go.Scattergl(x=selected_rows.actual, y=selected_rows.predicted, mode="markers",
                                   marker=dict(size=5, opacity=.4, color="#0F766E"), name="مشاهده‌ها"))
    limits = [float(min(selected_rows.actual.min(), selected_rows.predicted.min())), float(max(selected_rows.actual.max(), selected_rows.predicted.max()))]
    scatter.add_trace(go.Scatter(x=limits, y=limits, mode="lines", name="برابری واقعی و پیش‌بینی", line=dict(dash="dash", color="#64748B")))
    scatter.update_layout(xaxis_title="فشار واقعی (mmHg)", yaxis_title="فشار پیش‌بینی‌شده (mmHg)", height=420)
    chart(scatter, "model_scatter_" + run_id)
    st.subheader("توزیع باقیمانده‌ها")
    histogram = go.Figure(go.Histogram(x=selected_rows.residual, nbinsx=40, marker_color="#0F766E"))
    histogram.add_vline(x=0, line_dash="dash", line_color="#64748B")
    histogram.update_layout(xaxis_title="باقیمانده = واقعی − پیش‌بینی (mmHg)", yaxis_title="تعداد", height=330)
    chart(histogram, "model_residual_" + run_id)
    st.caption("باقیماندهٔ مثبت یعنی مدل فشار را کمتر برآورد کرده است. نمودارها فقط بخش انتخاب‌شده را نشان می‌دهند.")
    with st.expander("پیش‌نمایش پیش‌بینی‌ها؛ حداکثر ۲۰ ردیف"):
        st.dataframe(selected_rows.head(20).rename(columns={"SEQN": "شناسه", "actual": "واقعی", "predicted": "پیش‌بینی", "residual": "باقیمانده"}), hide_index=True, width="stretch")
    st.subheader("دریافت نتایج")
    for filename, label in [("predictions.csv", "دریافت CSV پیش‌بینی‌ها؛ آموزش و آزمون"),
                            ("metrics.csv", "دریافت جدول معیارها"), ("report.json", "دریافت گزارش و پیکربندی مدل‌ها")]:
        st.download_button(label, service.export(dataset_id, run_id, filename), file_name=f"models_{run_id}_{filename}",
                           mime="application/json" if filename.endswith("json") else "text/csv", key=run_id + filename)
    st.caption("فایل پیش‌بینی شامل شناسه، بخش، مجموعه، مدل، فشار واقعی، پیش‌بینی و باقیمانده است. پایپ‌لاین‌های برازش‌شده در پوشهٔ مستقل همین اجرا ذخیره شده‌اند.")


def render_modeling_page():
    st.html('<style>[data-testid="stMainBlockContainer"] {direction: rtl; text-align: right;}</style>')
    st.title("آموزش مدل و ارزیابی اولیه")
    st.caption("فاز ۸ از ۲۰ · مبنای میانگین، رگرسیون خطی و ریج")
    st.info("تقسیم جدید ایجاد نمی‌شود. مدل‌ها از تخصیص‌های ذخیره‌شدهٔ فاز ۷ استفاده می‌کنند و آلفای ریج فقط در آموزش انتخاب می‌شود.")
    try:
        catalog = get_catalog()
        catalog.ensure_builtin()
        records = {r["id"]: r for r in catalog.repository.list() if r["status"] == "ready"}
        dataset_id = st.selectbox("انتخاب منبع از کتابخانه", [None, *records], key="model_dataset",
                                  format_func=lambda v: "انتخاب کنید" if v is None else records[v]["name"])
        if not dataset_id:
            st.info("منبع و اجرای فاز ۷ را انتخاب کنید؛ برای مقایسهٔ کامل، هر دو مجموعه و هر سه مدل را نگه دارید.")
            return
        service = ModelRunService(catalog)
        selection = st.selectbox("مجموعهٔ ویژگی برای آموزش", ["A و B", "A", "B"], key="model_sets")
        names = ["A", "B"] if selection == "A و B" else [selection]
        available = [r for r in PreparationService(catalog).list(dataset_id) if r["configuration"]["standardize"]]
        preparation_ids = []
        for name in names:
            runs = {r["id"]: r for r in available if r["configuration"]["feature_set"] == name}
            if not runs:
                st.warning(f"نسخهٔ استانداردسازی‌شدهٔ فاز ۷ برای مجموعهٔ {name} موجود نیست.")
                st.page_link("pages/6_Preprocessing_Pipeline.py", label="بازکردن صفحهٔ فاز ۷")
                return
            preparation_ids.append(st.selectbox("مرجع تقسیم فاز ۷ — " + name, list(runs), key="model_reference_" + dataset_id + name,
                format_func=lambda v, records=runs: records[v]["created_at"] + " · seed=" + str(records[v]["configuration"]["seed"]) + " · " + v[:8]))
        models = st.multiselect("مدل‌های آموزشی", list(MODELS), default=list(MODELS), format_func=lambda v: MODEL_LABELS[v], key="model_names")
        st.caption("برای A و B، تخصیص افراد و گروه‌ها باید کاملاً یکسان باشد. معیارهای آزمون فقط برای گزارش مقایسه استفاده می‌شوند؛ برندهٔ خودکار انتخاب نمی‌شود.")
        if st.button("آموزش و ارزیابی مدل‌ها", key="model_train", disabled=not models):
            with st.spinner("آموزش و اعتبارسنجی گروهی در حال اجراست…"):
                manifest, _ = service.generate(dataset_id, preparation_ids, models=models)
            st.session_state["model_history_" + dataset_id] = manifest["id"]
            st.success("مدل‌ها و نتایج در اجرای مستقل ذخیره شدند.")
        history = service.list(dataset_id)
        if history:
            by_id = {r["id"]: r for r in history}
            run_id = st.selectbox("انتخاب اجرای مدل", list(by_id), key="model_history_" + dataset_id,
                                  format_func=lambda v: by_id[v]["created_at"] + " · " + v[:8])
            st.caption("نتایج زیر متعلق به اجرای ذخیره‌شدهٔ انتخابی است؛ تغییر گزینه‌های بالا فقط بر آموزش بعدی اثر دارد.")
            show_model_run(service, dataset_id, run_id)
    except (ModelingError, PreprocessingError, FeatureError) as exc:
        st.error(str(exc))
    except STORAGE_EXCEPTIONS:
        st.error("خواندن یا تأیید یکپارچگی منبع، تخصیص یا فایل مدل ممکن نشد.")
