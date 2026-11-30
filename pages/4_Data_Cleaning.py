"""Phase 5: explicit, auditable research-data cleaning."""

from src.cleaning_page import render_cleaning_page
from src.ui import configure_page, render_sidebar


configure_page("پاک‌سازی و آماده‌سازی داده‌ها | Blood Pressure Data Mining")
render_sidebar()
render_cleaning_page()
