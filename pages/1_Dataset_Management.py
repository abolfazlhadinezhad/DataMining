"""Dataset import, schema review, and preview (Phase 3 only)."""

from src.dataset_page import render_dataset_page
from src.ui import configure_page, render_sidebar


configure_page("ورود و دریافت داده‌ها | Blood Pressure Data Mining")
render_sidebar()
render_dataset_page()
