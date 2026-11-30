"""Load one active canonical dataset and restore its durable local ID."""

from .files import StorageError


class ActiveDatasetService:
    def __init__(self, catalog):
        self.catalog = catalog

    @staticmethod
    def clear_session(state) -> None:
        for key in ("active_dataset_id", "active_dataset", "active_dataset_checksum", "active_processing_run_id", "active_working", "active_working_token"):
            state.pop(key, None)

    def activate(self, identifier: str, state) -> None:
        frame = self.catalog.load(identifier)
        record = self.catalog.require(identifier)
        self.catalog.repository.set_active(identifier)
        state["active_dataset_id"] = identifier
        state["active_dataset"] = frame
        state["active_dataset_checksum"] = record["sha256"]
        for key in ("active_processing_run_id", "active_working", "active_working_token"):
            state.pop(key, None)

    def load_active(self, state):
        identifier = state.get("active_dataset_id") or self.catalog.repository.active_id()
        if identifier is None:
            return None
        try:
            record = self.catalog.verify(identifier)
            if state.get("active_dataset_id") != identifier or state.get("active_dataset_checksum") != record["sha256"] or state.get("active_dataset") is None:
                state["active_dataset"] = self.catalog.load(identifier)
                state["active_dataset_id"] = identifier
                state["active_dataset_checksum"] = record["sha256"]
            return state["active_dataset"]
        except (StorageError, ValueError):
            self.clear_session(state)
            if self.catalog.repository.active_id() == identifier:
                self.catalog.repository.set_active(None)
            return None

    def activate_processing(self, run_id, state):
        from .processing import ProcessingRunService
        runs = ProcessingRunService(self.catalog)
        record = runs.verify(run_id)
        identifier = state.get("active_dataset_id") or self.catalog.repository.active_id()
        if identifier != record["dataset_id"]:
            raise StorageError("نسخهٔ انتخاب‌شده به دیتاست فعال تعلق ندارد.")
        frame = runs.load(run_id)
        self.catalog.repository.set_active_run(identifier, run_id)
        state["active_processing_run_id"] = run_id
        state["active_working"] = frame
        state["active_working_token"] = (identifier, run_id, record["output_sha256"])

    def use_original(self, state):
        self.catalog.repository.set_active_run(state.get("active_dataset_id"), None)
        for key in ("active_processing_run_id", "active_working", "active_working_token"):
            state.pop(key, None)

    def load_working(self, state):
        """Future analytical modules use this full-column working-copy loader.

        load_active remains the backwards-compatible Phase 4 canonical view.
        Invalid processed references fall back to the verified full original.
        """
        from .processing import ProcessingRunService
        if self.load_active(state) is None:
            return None
        identifier = state["active_dataset_id"]
        runs = ProcessingRunService(self.catalog)
        run_id = self.catalog.repository.active_run_id()
        if run_id:
            try:
                record = runs.verify(run_id)
                if record["dataset_id"] != identifier:
                    raise StorageError("نسخهٔ پردازش به دیتاست دیگری تعلق دارد.")
                token = (identifier, run_id, record["output_sha256"])
                if state.get("active_working_token") != token or state.get("active_working") is None:
                    state["active_working"] = runs.load(run_id)
                    state["active_working_token"] = token
                state["active_processing_run_id"] = run_id
                return state["active_working"].copy(deep=True)
            except (StorageError, ValueError):
                self.use_original(state)
        else:
            state.pop("active_processing_run_id", None)
        token = (identifier, None, state["active_dataset_checksum"])
        if state.get("active_working_token") != token or state.get("active_working") is None:
            state["active_working"] = self.catalog.load(identifier, original=True)
            state["active_working_token"] = token
        return state["active_working"].copy(deep=True)
