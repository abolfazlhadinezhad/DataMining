"""Persistent local dataset library (Phase 4)."""

from src.library_page import render_library_page
from src.ui import configure_page, render_sidebar


configure_page("کتابخانه دیتاست‌ها | Blood Pressure Data Mining")
render_sidebar()
render_library_page()
