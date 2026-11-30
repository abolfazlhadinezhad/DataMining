"""Session-bound analytical input references; loading never changes selection."""

from dataclasses import asdict, dataclass
import json

from src.data.derived import require_consistent_features
from .files import StorageError, validate_id
from .repository import SelectionConflict


@dataclass(frozen=True)
class AnalyticalInputReference:
    dataset_id: str
    processing_run_id: str | None
    output_sha256: str

    def __post_init__(self):
        validate_id(self.dataset_id)
        if self.processing_run_id is not None:
            validate_id(self.processing_run_id)
        if not isinstance(self.output_sha256, str) or len(self.output_sha256) != 64 or any(c not in "0123456789abcdef" for c in self.output_sha256):
            raise StorageError("SHA-256 ورودی تحلیلی معتبر نیست.")


class ActiveDatasetService:
    def __init__(self, catalog):
        self.catalog = catalog

    @staticmethod
    def clear_session(state):
        revision = state.get("active_selection_revision", "stale-session")
        for key in ("active_dataset_id", "active_dataset", "active_dataset_checksum", "active_processing_run_id", "active_working", "active_working_token", "active_input_reference", "active_selection_revision", "active_selection_restored"):
            state.pop(key, None)
        # Clearing an existing session is not a fresh-session restore request.
        # Keep a tombstone so a later read cannot silently adopt another input.
        state["active_selection_restored"] = True
        state["active_selection_revision"] = revision

    def _restore(self, state):
        if state.get("active_selection_restored"):
            return
        saved = self.catalog.repository.active_selection()
        if not state.get("active_dataset_id"):
            if saved["dataset_id"]:
                state["active_dataset_id"] = saved["dataset_id"]
                state["active_processing_run_id"] = saved["run_id"]
            state["active_selection_revision"] = saved["revision"]
        else:
            matching = (state["active_dataset_id"], state.get("active_processing_run_id")) == (saved["dataset_id"], saved["run_id"])
            state.setdefault("active_selection_revision", saved["revision"] if matching else "stale-session")
        state["active_selection_restored"] = True

    def _persist(self, identifier, run_id, state):
        self._restore(state)
        try:
            revision = self.catalog.repository.set_active_selection(identifier, run_id, expected_revision=state["active_selection_revision"])
            state["active_selection_revision"] = revision
            state.pop("active_selection_warning", None)
        except SelectionConflict as exc:
            # Explicit local selection cannot clobber another session's durable default.
            state["active_selection_warning"] = str(exc)

    def _reference(self, identifier, run_id):
        record = self.catalog.verify(identifier)
        if run_id is not None:
            from .processing import ProcessingRunService
            run = ProcessingRunService(self.catalog).require(run_id)
            if run["dataset_id"] != identifier:
                raise StorageError("نسخهٔ پردازش به دیتاست این نشست تعلق ندارد.")
            checksum = run["output_sha256"]
        else:
            metadata = json.loads(record["metadata_json"])
            checksum = record["sha256"] if record["is_builtin"] else metadata["file_hashes"]["original/table.csv"]
        return AnalyticalInputReference(identifier, run_id, checksum)

    def activate(self, identifier, state):
        frame = self.catalog.load(identifier)
        reference = self._reference(identifier, None)
        self._persist(identifier, None, state)
        state["active_dataset_id"] = identifier
        state["active_dataset"] = frame
        state["active_dataset_checksum"] = self.catalog.require(identifier)["sha256"]
        state["active_processing_run_id"] = None
        state["active_input_reference"] = asdict(reference)
        for key in ("active_working", "active_working_token"):
            state.pop(key, None)

    def load_active(self, state):
        """Legacy canonical view; read-only, including on invalid references."""
        self._restore(state)
        identifier = state.get("active_dataset_id")
        if identifier is None:
            return None
        try:
            record = self.catalog.verify(identifier)
            if state.get("active_dataset_checksum") != record["sha256"] or state.get("active_dataset") is None:
                state["active_dataset"] = self.catalog.load(identifier)
                state["active_dataset_checksum"] = record["sha256"]
            return state["active_dataset"]
        except (StorageError, ValueError):
            if state.get("active_processing_run_id"):
                raise StorageError("منبع نسخهٔ پردازش انتخاب‌شده در دسترس یا معتبر نیست؛ ورودی تحلیلی بارگذاری نشد.")
            self.clear_session(state)
            return None

    def get_reference(self, state):
        self._restore(state)
        identifier = state.get("active_dataset_id")
        if identifier is None:
            return None
        run_id = state.get("active_processing_run_id")
        stored = state.get("active_input_reference")
        reference = AnalyticalInputReference(**stored) if stored else self._reference(identifier, run_id)
        if (reference.dataset_id, reference.processing_run_id) != (identifier, run_id):
            raise StorageError("ارجاع صریح ورودی تحلیلی با انتخاب نشست تطابق ندارد.")
        state["active_input_reference"] = asdict(reference)
        return reference

    def load_input(self, reference, *, required_features=None):
        if not isinstance(reference, AnalyticalInputReference):
            raise StorageError("ورودی تحلیل باید با UUID دیتاست، UUID اجرا و SHA-256 صریح مشخص شود.")
        if reference.processing_run_id is not None:
            from .processing import ProcessingRunService
            return ProcessingRunService(self.catalog).load_for_analysis(reference.dataset_id, reference.processing_run_id,
                reference.output_sha256, required_features=required_features)
        expected = self._reference(reference.dataset_id, None)
        if expected != reference:
            raise StorageError("SHA-256 نسخهٔ اصلی با ارجاع ورودی تطابق ندارد.")
        record = self.catalog.require(reference.dataset_id)
        frame = self.catalog.load(reference.dataset_id, original=True)
        try:
            require_consistent_features(frame, source_type=record["source_type"], mapping=json.loads(record["column_mapping_json"]), required_features=required_features)
        except ValueError as exc:
            raise StorageError(str(exc)) from exc
        return frame.copy(deep=True)

    def activate_processing(self, run_id, state, *, required_features=None):
        self._restore(state)
        identifier = state.get("active_dataset_id")
        if identifier is None:
            raise StorageError("ابتدا دیتاست این نشست را صریح انتخاب کنید.")
        reference = self._reference(identifier, run_id)
        frame = self.load_input(reference, required_features=required_features)
        self._persist(identifier, run_id, state)
        state["active_processing_run_id"] = run_id
        state["active_input_reference"] = asdict(reference)
        state["active_working"] = frame
        state["active_working_token"] = (identifier, run_id, reference.output_sha256)

    def use_original(self, state):
        self._restore(state)
        identifier = state.get("active_dataset_id")
        if identifier is None:
            raise StorageError("دیتاستی برای انتخاب نسخهٔ اصلی موجود نیست.")
        self.activate(identifier, state)

    def load_working(self, state, *, required_features=None):
        """Load exactly this session's verified reference. Never fall back."""
        reference = self.get_reference(state)
        if reference is None:
            return None
        return self.load_input(reference, required_features=required_features)
