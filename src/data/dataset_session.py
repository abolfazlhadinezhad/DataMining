"""Plain session-state operations, independent of Streamlit's widget runtime."""

from .schema import detect_columns


def set_dataset(state, frame, *, name: str, source: str, token: str, original_bytes: bytes | None = None, original_filename: str | None = None, import_options: dict | None = None, source_type: str = "uploaded") -> bool:
    current = state.get("dataset_current")
    if current is not None and current["token"] == token:
        return False
    for key in list(state):
        if key.startswith("dataset_map_"):
            del state[key]
    suggestions = detect_columns(list(frame.columns))
    state["dataset_current"] = {
        "original": frame.copy(deep=True), "name": name, "source": source,
        "token": token, "suggestions": suggestions,
        "mapping": {field: suggestion["selection"] for field, suggestion in suggestions.items()},
        "canonical": None, "confirmed_mapping": None,
        "original_bytes": original_bytes, "original_filename": original_filename,
        "import_options": import_options or {}, "source_type": source_type,
    }
    return True


def clear_dataset(state) -> None:
    epoch = state.get("dataset_epoch", 0) + 1
    for key in list(state):
        if key.startswith("dataset_"):
            del state[key]
    state["dataset_epoch"] = epoch


def update_mapping(current: dict, mapping: dict) -> None:
    if current["mapping"] != mapping:
        current["mapping"] = mapping.copy()
        current["canonical"] = None
        current["confirmed_mapping"] = None
        current.pop("saved_library_id", None)
