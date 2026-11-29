"""Local dataset library services; no research records are sent externally."""

import os
from pathlib import Path

from src.data.nhanes_loader import PROJECT_ROOT


def get_catalog():
    """Return a lightweight service; connections are opened per operation."""
    from .catalog import DatasetCatalogService

    data_root = Path(os.environ.get("BP_DATA_HOME", str(PROJECT_ROOT / "data")))
    return DatasetCatalogService(data_root, PROJECT_ROOT / "data/processed/nhanes_adults.csv")
