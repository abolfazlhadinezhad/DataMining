"""Load one active canonical dataset and restore its durable local ID."""

from .files import StorageError


class ActiveDatasetService:
    def __init__(self, catalog):
        self.catalog = catalog

    @staticmethod
    def clear_session(state) -> None:
        for key in ("active_dataset_id", "active_dataset", "active_dataset_checksum"):
            state.pop(key, None)

    def activate(self, identifier: str, state) -> None:
        frame = self.catalog.load(identifier)
        record = self.catalog.require(identifier)
        self.catalog.repository.set_active(identifier)
        state["active_dataset_id"] = identifier
        state["active_dataset"] = frame
        state["active_dataset_checksum"] = record["sha256"]

    def load_active(self, state):
        identifier = state.get("active_dataset_id") or self.catalog.repository.active_id()
        if identifier is None:
            return None
        try:
            record = self.catalog.verify(identifier)
            if state.get("active_dataset_id") != identifier or state.get("active_dataset_checksum") != record["sha256"] or state.get("active_dataset") is None:
                self.activate(identifier, state)
            return state["active_dataset"]
        except (StorageError, ValueError):
            self.clear_session(state)
            if self.catalog.repository.active_id() == identifier:
                self.catalog.repository.set_active(None)
            return None
