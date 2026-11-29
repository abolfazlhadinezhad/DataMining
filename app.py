"""Persian home page for Phase 1 of Blood Pressure Data Mining."""

import streamlit as st


def configure_page() -> None:
    """Set the page identity and apply RTL styling to application content."""
    st.set_page_config(
        page_title="Blood Pressure Data Mining",
        page_icon="🩺",
        layout="centered",
        initial_sidebar_state="expanded",
    )
    # Streamlit has no global RTL setting. Keep overrides scoped to app content.
    st.html(
        """
        <style>
            [data-testid="stMainBlockContainer"],
            [data-testid="stSidebarUserContent"] {
                direction: rtl;
                text-align: right;
            }

            [data-testid="stMainBlockContainer"] :is(h1, h2, h3, p),
            [data-testid="stSidebarUserContent"] :is(h1, h2, h3, p) {
                text-align: right;
            }

            [data-testid="stPageLink"] a {
                direction: rtl;
                justify-content: flex-start;
            }
        </style>
        """
    )


def render_sidebar() -> None:
    """Render navigation for the currently available home page."""
    with st.sidebar:
        st.header("پژوهش فشار خون")
        st.caption("سامانهٔ داده‌کاوی برای پژوهش دانشگاهی")
        st.divider()
        st.page_link("app.py", label="خانه")
        st.divider()
        st.caption("فاز ۱ از ۱۰ · راه‌اندازی اولیه")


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
