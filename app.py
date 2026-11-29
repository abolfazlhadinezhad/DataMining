"""Persian home page for Phase 1 of Blood Pressure Data Mining."""

import streamlit as st

from src.ui import configure_page, render_sidebar


def render_home() -> None:
    """Explain the project's purpose and the scope of the current phase."""
    st.title("داده‌کاوی فشار خون")
    st.caption("Blood Pressure Data Mining")

    st.warning(
        "صرفاً برای استفادهٔ پژوهشی — این سامانه ابزار پزشکی نیست و نباید "
        "برای تشخیص، درمان یا تصمیم‌گیری بالینی استفاده شود."
    )

    st.header("خانه")
    st.write(
        "به سامانهٔ داده‌کاوی فشار خون خوش آمدید. هدف این پروژه، فراهم‌کردن "
        "محیطی ساده و یکپارچه برای مطالعهٔ مجموعه‌داده‌های فشار خون و "
        "بررسی الگوهای موجود در داده‌ها در پژوهش‌های دانشگاهی است."
    )

    with st.container(border=True):
        st.subheader("دربارهٔ این نسخه")
        st.write(
            "این نسخه شامل صفحهٔ خانه و زیرساخت اولیهٔ پروژه است. "
            "قابلیت‌های ورود داده، پیش‌پردازش، تحلیل آماری و داده‌کاوی "
            "در فازهای بعدی و به‌صورت تدریجی توسعه خواهند یافت."
        )


def main() -> None:
    """Render the initial application without loading any research data."""
    configure_page()
    render_sidebar()
    render_home()


if __name__ == "__main__":
    main()
