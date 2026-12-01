"""Shared Persian page styling and sidebar navigation."""

import streamlit as st


def configure_page(title: str = "Blood Pressure Data Mining") -> None:
    st.set_page_config(page_title=title, page_icon="🩺", layout="centered", initial_sidebar_state="auto")
    st.html(
        """
        <style>
            [data-testid="stMainBlockContainer"],
            [data-testid="stSidebarUserContent"] {
                direction: rtl;
                text-align: right;
            }
            [data-testid="stMainBlockContainer"] :is(h1, h2, h3, p, label),
            [data-testid="stSidebarUserContent"] :is(h1, h2, h3, p) {
                text-align: right;
            }
            [data-testid="stPageLink"] a {
                direction: rtl;
                justify-content: flex-start;
            }
            [data-testid="stCode"] {
                direction: ltr;
                text-align: left;
            }
        </style>
        """
    )


def render_sidebar() -> None:
    with st.sidebar:
        st.header("پژوهش فشار خون")
        st.caption("سامانهٔ داده‌کاوی برای پژوهش دانشگاهی")
        st.divider()
        st.page_link("app.py", label="خانه")
        st.page_link("pages/1_Dataset_Management.py", label="ورود و دریافت داده‌ها")
        st.page_link("pages/2_Dataset_Library.py", label="کتابخانه دیتاست‌ها")
        st.page_link("pages/4_Data_Cleaning.py", label="پاک‌سازی و آماده‌سازی داده‌ها")
        st.page_link("pages/5_Feature_Engineering.py", label="مهندسی و انتخاب ویژگی")
        st.page_link("pages/6_Preprocessing_Pipeline.py", label="تقسیم داده و پیش‌پردازش")
        st.page_link("pages/7_Model_Training.py", label="آموزش مدل و ارزیابی اولیه")
        st.divider()
        st.caption("فاز ۹ از ۲۰ · مقایسهٔ مدل‌های خطی و درختی")
