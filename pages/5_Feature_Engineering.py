"""Phase 6: prespecified feature engineering and inspection."""

from src.features_page import render_features_page
from src.ui import configure_page, render_sidebar


configure_page("مهندسی و انتخاب ویژگی | Blood Pressure Data Mining")
render_sidebar()
render_features_page()
