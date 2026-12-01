"""Phase 7: group holdout and training-only preprocessing."""

from src.preparation_page import render_preparation_page
from src.ui import configure_page, render_sidebar


configure_page("تقسیم داده و پیش‌پردازش | Blood Pressure Data Mining")
render_sidebar()
render_preparation_page()
