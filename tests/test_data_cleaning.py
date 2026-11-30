"""Synthetic fixtures test software behavior, never research results."""

import json
import unittest

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from src.data.profiling import profile_dataframe
from src.data.validation import validate_dataframe, unit_metadata
from src.data.cleaning.duplicates import duplicate_report, remove_duplicates
from src.data.cleaning.missing_values import handle_missing
from src.data.cleaning.outliers import screen_iqr, handle_outliers
from src.data.cleaning.invalid_values import handle_invalid
from src.data.cleaning.pipeline import CleaningError, execute_pipeline, validate_configuration


MAPPING = {"participant_id": "id", "systolic_bp": "sbp", "diastolic_bp": "dbp"}


def fixture():
    return pd.DataFrame({"id": ["a", "a", "b", "c", "d", "e"],
        "sbp": [120., 120., 130., 140., 125., np.nan], "dbp": [80., 80., 85., 90., 81., 88.],
        "category": ["NA", "NA", "unknown", None, "refused", "not applicable"],
        "BPQ030": [1., 1., 2., 7., 9., np.nan], "BPQ150": [2., 2., np.nan, np.nan, np.nan, np.nan],
        "WTMEC2YR": [1., 1., 2., 3., 4., 5.], "unmapped": ["x"] * 6})


class ProfilingTests(unittest.TestCase):
    def test_numeric_statistics(self):
        report = profile_dataframe(pd.DataFrame({"x": [1., 2., 3., 4., np.nan]}))
        column = report["columns"][0]
        for key, value in {"min": 1, "max": 4, "mean": 2.5, "median": 2.5, "q1": 1.75, "q3": 3.25, "non_null": 4, "missing": 1, "missing_percent": 20}.items():
            self.assertEqual(column[key], value)
        self.assertAlmostEqual(column["std"], np.std([1, 2, 3, 4], ddof=1))

    def test_categories_preserve_literal_response_labels(self):
        c = profile_dataframe(pd.DataFrame({"x": ["No", "No", "unknown", "refused", None]}))["columns"][0]
        self.assertEqual((c["mode"], c["mode_frequency"], c["categories"], c["distinct_values"], c["unique_values"]), ("No", 2, 3, 3, 2))
        self.assertEqual(len(c["top_categories"]), 3)

    def test_empty_constant_and_missing_cells(self):
        r = profile_dataframe(pd.DataFrame({"empty": [None, None], "constant": [1, 1], "x": [2., np.nan]}))
        self.assertEqual(r["overview"]["empty_columns"], ["empty"])
        self.assertEqual(r["overview"]["constant_columns"], ["constant", "x"])
        self.assertEqual(r["overview"]["missing_cells"], 3)
        self.assertEqual(r["overview"]["missing_percent"], 50)
        self.assertEqual(r["overview"]["high_missingness_columns"], ["empty"])

    def test_duplicated_columns_and_missingness_groups(self):
        r = profile_dataframe(pd.DataFrame({"a": [1., np.nan], "b": [1., np.nan], "c": [3., np.nan]}))
        self.assertEqual(r["potentially_duplicated_columns"], [["a", "b"]])
        self.assertEqual(r["shared_missingness_patterns"], [["a", "b", "c"]])

    def test_zero_rows_and_infinite_statistics_are_json_safe(self):
        for frame in [pd.DataFrame({"x": pd.Series(dtype=float)}), pd.DataFrame({"x": [np.inf, -np.inf, np.nan]})]:
            report = profile_dataframe(frame)
            json.dumps(report, allow_nan=False)
            self.assertIsNone(report["columns"][0]["mean"])

    def test_invalid_profile_inputs(self):
        for frame in [pd.DataFrame(), pd.DataFrame([[1, 2]], columns=["x", "x"])]:
            with self.assertRaises(ValueError):
                profile_dataframe(frame)
        for threshold in [-1, 101, float("nan")]:
            with self.assertRaises(ValueError):
                profile_dataframe(fixture(), missing_threshold=threshold)


class MissingTests(unittest.TestCase):
    def impute(self, frame, strategy, columns, **extra):
        return handle_missing(frame, {"strategy": strategy, "columns": columns, "confirm_medical_risk": True, **extra})

    def test_keep_default_is_independent_copy(self):
        f = fixture()
        result, details = handle_missing(f, {})
        assert_frame_equal(f, result)
        self.assertIsNot(f, result)
        self.assertEqual(details["affected_cells"], 0)

    def test_mean(self):
        f = pd.DataFrame({"x": [1., 2., 9., np.nan]})
        r, audit = self.impute(f, "mean", ["x"])
        self.assertEqual(r.x.iloc[3], 4)
        self.assertEqual(audit["affected_cells"], 1)
        self.assertTrue(pd.isna(f.x.iloc[3]))

    def test_median_and_nullable_integer_fraction(self):
        f = pd.DataFrame({"x": pd.Series([1, 2, None], dtype="Int64")})
        r, _ = self.impute(f, "median", ["x"])
        self.assertEqual(r.x.iloc[2], 1.5)

    def test_mode_tie_deterministic(self):
        r, _ = self.impute(pd.DataFrame({"x": ["b", "a", None]}), "mode", ["x"])
        self.assertEqual(r.x.iloc[2], "a")

    def test_constant_numeric_and_category(self):
        for f, value in [(pd.DataFrame({"x": [1., np.nan]}), 0), (pd.DataFrame({"x": pd.Categorical(["a", None])}), "unknown"),
                         (pd.DataFrame({"x": pd.Series([True, None], dtype="boolean")}), False)]:
            r, _ = self.impute(f, "constant", ["x"], value=value)
            self.assertEqual(r.x.iloc[1], value)

    def test_drop_rows_only_selected_columns(self):
        f = pd.DataFrame({"x": [1., np.nan, 3.], "other": [np.nan, 2., 3.]})
        r, audit = handle_missing(f, {"strategy": "drop_rows", "columns": ["x"]})
        self.assertEqual(len(r), 2)
        self.assertTrue(pd.isna(r.other.iloc[0]))
        self.assertEqual(audit["removed_positions"], [1])

    def test_drop_columns_threshold_strict_and_selected(self):
        f = pd.DataFrame({"x": [1., np.nan], "y": [np.nan, np.nan], "keep": [1, 2]})
        r, _ = handle_missing(f, {"strategy": "drop_columns", "columns": ["x", "y"], "threshold": 50})
        self.assertEqual(list(r), ["x", "keep"])

    def test_all_missing_stays_missing(self):
        for strategy, dtype in [("mean", float), ("median", float), ("mode", object)]:
            r, audit = self.impute(pd.DataFrame({"x": pd.Series([None, None], dtype=dtype)}), strategy, ["x"])
            self.assertTrue(r.x.isna().all())
            self.assertEqual(audit["affected_cells"], 0)

    def test_structural_protection_for_all_strategies(self):
        f = fixture()
        for column in ["BPQ030", "BPQ150"]:
            for strategy in ["mean", "median", "mode", "constant"]:
                with self.subTest(column=column, strategy=strategy), self.assertRaises(ValueError):
                    self.impute(f, strategy, [column], value=0)

    def test_mapped_and_explicit_structural_protection(self):
        for mapping, protected in [({"taking_bp_medication": "custom"}, []), ({}, ["custom"])]:
            with self.assertRaises(ValueError):
                handle_missing(pd.DataFrame({"custom": [1., np.nan]}), {"strategy": "constant", "columns": ["custom"], "value": 0, "confirm_medical_risk": True}, mapping, protected)

    def test_imputation_requires_explicit_risk_acknowledgment(self):
        with self.assertRaises(ValueError):
            handle_missing(fixture(), {"strategy": "mean", "columns": ["sbp"]})

    def test_invalid_strategy_columns_values_and_threshold(self):
        f = fixture()
        for op in [{"strategy": "bad", "columns": ["sbp"]}, {"strategy": "mean", "columns": ["missing"]},
                   {"strategy": "drop_columns", "columns": ["sbp"], "threshold": float("nan")},
                   {"strategy": "drop_rows", "columns": []}]:
            with self.subTest(op=op), self.assertRaises(ValueError):
                handle_missing(f, op)
        for value in [None, float("inf"), {}, "0"]:
            with self.assertRaises(ValueError):
                self.impute(f, "constant", ["sbp"], value=value)


class DuplicateTests(unittest.TestCase):
    def test_exact_and_participant_counts(self):
        r = duplicate_report(fixture(), MAPPING)
        self.assertEqual(r["exact_extra_rows"], 1)
        self.assertEqual(r["duplicate_id_records"], 2)
        self.assertEqual(r["duplicate_id_count"], 1)

    def test_exact_removal_and_original_immutability(self):
        f = fixture()
        r, audit = remove_duplicates(f, {"confirmed": True}, MAPPING)
        self.assertEqual(len(r), 5)
        self.assertEqual(len(f), 6)
        self.assertEqual(audit["removed_positions"], [1])

    def test_repeated_visits_are_not_automatically_removed(self):
        f = fixture()
        f.loc[1, "sbp"] = 125.
        r = execute_pipeline(f, {}, MAPPING)
        assert_frame_equal(r.frame, f)
        self.assertEqual(r.report["before"]["duplicates"]["duplicate_id_records"], 2)

    def test_duplicate_identifier_requires_confirmation_and_keeps_missing_ids(self):
        f = fixture()
        f.loc[2:3, "id"] = None
        with self.assertRaises(ValueError):
            remove_duplicates(f, {"kind": "participant"}, MAPPING)
        r, _ = remove_duplicates(f, {"kind": "participant", "confirmed": True}, MAPPING)
        self.assertEqual(r.id.isna().sum(), 2)
        self.assertEqual(len(r), 5)

    def test_seqn_fallback_and_selected_subset(self):
        f = pd.DataFrame({"SEQN": [1, 1], "x": [1, 2]})
        self.assertEqual(duplicate_report(f)["duplicate_id_records"], 2)
        self.assertEqual(duplicate_report(f, columns=["SEQN"])["exact_extra_rows"], 1)


class ValidationTests(unittest.TestCase):
    def test_invalid_numeric_infinite_negative_zero(self):
        f = pd.DataFrame({"sbp": ["bad", "inf", "-1", "0", "120"], "dbp": [80.] * 5})
        r = validate_dataframe(f, MAPPING)
        codes = {i["code"] for i in r["issues"]}
        self.assertTrue({"non_numeric", "infinite", "negative", "zero"} <= codes)
        self.assertEqual(r["invalid_cells"], 4)
        self.assertIn("sbp", r["unexpected_types"])

    def test_consistency_incomplete_measurements_and_required_fields(self):
        f = pd.DataFrame({"sbp": [80., np.nan, 120.], "dbp": [90., 80., np.nan]})
        units = {field: {"unit": "mmHg", "confirmed": True} for field in ("systolic_bp", "diastolic_bp")}
        r = validate_dataframe(f, MAPPING, units=units)
        self.assertEqual(r["suspicious_rows"], 2)
        self.assertTrue(any(i["code"] == "missing_measurement" for i in r["issues"]))
        self.assertEqual(validate_dataframe(f, {})["missing_required_fields"], ["systolic_bp", "diastolic_bp"])

    def test_group_mapping_uses_readings_without_adding_columns(self):
        f = pd.DataFrame({"s1": [120.], "s2": [130.], "d1": [140.], "d2": [140.]})
        before = f.copy(deep=True)
        units = {field: {"unit": "mmHg", "confirmed": True} for field in ("systolic_bp", "diastolic_bp")}
        r = validate_dataframe(f, {"systolic_bp": ["s1", "s2"], "diastolic_bp": ["d1", "d2"]}, units=units)
        self.assertEqual(r["suspicious_rows"], 1)
        assert_frame_equal(f, before)

    def test_units_unknown_for_upload_and_documented_for_builtin(self):
        self.assertEqual(unit_metadata(MAPPING)["systolic_bp"]["unit"], "")
        unit = unit_metadata(MAPPING, "builtin_nhanes")["systolic_bp"]
        self.assertEqual(unit["unit"], "mmHg")
        self.assertTrue(unit["confirmed"])
        self.assertIn("BPXO_L.htm", unit["source"])

    def test_custom_unit_confirmation_never_converts_values(self):
        f = fixture()
        before = f.copy(deep=True)
        r = validate_dataframe(f, MAPPING, units={"systolic_bp": {"unit": "kPa", "confirmed": True}})
        self.assertNotIn("systolic_bp", r["unconfirmed_units"])
        assert_frame_equal(f, before)

    def test_documented_ranges_require_confirmed_matching_units(self):
        rule = {"sbp": {"max": 150, "unit": "kPa", "rationale": "Synthetic instrument specification for a software test, not a medical range."}}
        report = validate_dataframe(fixture(), MAPPING, technical_ranges=rule)
        self.assertTrue(any(c["check"] == "technical_range" for c in report["unperformed_checks"]))
        units = {"systolic_bp": {"unit": "kPa", "confirmed": True}}
        self.assertEqual(validate_dataframe(fixture(), MAPPING, units=units, technical_ranges=rule)["invalid_cells"], 0)

    def test_questionnaire_and_survey_codes_unchanged(self):
        f = fixture()
        f.loc[0, "WTMEC2YR"] = 0.
        r = execute_pipeline(f, {}, MAPPING)
        assert_frame_equal(r.frame, f)
        self.assertEqual(r.report["after"]["validation"]["invalid_cells"], 0)

    def test_explicit_invalid_numeric_to_missing(self):
        f = pd.DataFrame({"sbp": ["bad", "120"], "dbp": [80., 80.]})
        op = {"action": "set_missing", "columns": ["sbp"], "codes": ["non_numeric"], "confirmed": True}
        r, audit = handle_invalid(f, op, MAPPING)
        self.assertTrue(pd.isna(r.sbp.iloc[0]))
        self.assertEqual(f.sbp.iloc[0], "bad")
        self.assertEqual(audit["affected_cells"], 1)

    def test_invalid_replacement_cannot_collapse_questionnaire_response_states(self):
        f = pd.DataFrame({"BPQ150": ["unknown", "refused", "No", None]})
        with self.assertRaises(ValueError):
            handle_invalid(f, {"action": "set_missing", "columns": ["BPQ150"], "codes": ["non_numeric"], "confirmed": True}, numeric_columns=["BPQ150"])

    def test_explicit_numeric_columns_and_non_numeric_bool_dtype(self):
        f = pd.DataFrame({"custom": ["123", "bad"], "sbp": [True, False]})
        r = validate_dataframe(f, {"systolic_bp": "sbp"}, numeric_columns=["custom"])
        self.assertEqual(r["invalid_cells"], 3)


class OutlierTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame({"x": [1., 2., 2., 3., 3., 4., 100., np.nan]})

    def test_iqr_bounds_values_and_percentage(self):
        r = screen_iqr(self.frame, ["x"])
        self.assertEqual(r["positions"], [6])
        self.assertEqual(r["flagged_percent"], 12.5)
        self.assertEqual(r["flags"][0]["value"], 100)
        self.assertEqual(r["bounds"][0]["lower"], -.25)
        self.assertEqual(r["bounds"][0]["upper"], 5.75)

    def test_multiplier_changes_screening(self):
        self.assertEqual(screen_iqr(self.frame, ["x"], multiplier=100)["flagged_rows"], 0)

    def test_default_flags_preserve_extreme_values(self):
        r, _ = handle_outliers(self.frame, {})
        assert_frame_equal(r, self.frame)

    def test_removal_requires_explicit_confirmation(self):
        with self.assertRaises(ValueError):
            handle_outliers(self.frame, {"action": "remove"})
        r, audit = handle_outliers(self.frame, {"action": "remove", "confirmed": True, "columns": ["x"]})
        self.assertEqual(len(r), 7)
        self.assertEqual(audit["removed_positions"], [6])

    def test_invalid_multiplier_and_insufficient_data(self):
        for value in [0, -1, float("inf"), float("nan")]:
            with self.assertRaises(ValueError):
                screen_iqr(self.frame, multiplier=value)
        self.assertEqual(screen_iqr(self.frame.head(3))["flagged_rows"], 0)


class PipelineTests(unittest.TestCase):
    def test_ordering_changes_result_as_configured(self):
        f = pd.DataFrame({"x": [1., np.nan]})
        fill = {"type": "missing", "strategy": "mean", "columns": ["x"], "confirm_medical_risk": True}
        drop = {"type": "missing", "strategy": "drop_rows", "columns": ["x"]}
        self.assertEqual(len(execute_pipeline(f, {"operations": [fill, drop]}).frame), 2)
        self.assertEqual(len(execute_pipeline(f, {"operations": [drop, fill]}).frame), 1)

    def test_reproducibility_audit_before_after_and_all_columns(self):
        f = fixture()
        config = {"operations": [{"type": "duplicates", "confirmed": True}]}
        a, b = execute_pipeline(f, config, MAPPING), execute_pipeline(f, config, MAPPING)
        assert_frame_equal(a.frame, b.frame)
        self.assertEqual(a.report, b.report)
        self.assertEqual(list(a.frame), list(f))
        self.assertEqual(a.report["before"]["profile"]["overview"]["rows"], 6)
        self.assertEqual(a.report["after"]["profile"]["overview"]["rows"], 5)
        self.assertEqual(a.report["output_original_row_positions"], [0, 2, 3, 4, 5])

    def test_failure_after_previous_operation_preserves_original(self):
        f = fixture()
        original = f.copy(deep=True)
        config = {"operations": [{"type": "duplicates", "confirmed": True}, {"type": "missing", "strategy": "mean", "columns": ["BPQ150"], "confirm_medical_risk": True}]}
        with self.assertRaises(CleaningError):
            execute_pipeline(f, config, MAPPING)
        assert_frame_equal(f, original)

    def test_all_rows_can_be_removed_and_missing_required_column_is_reported(self):
        f = pd.DataFrame({"sbp": [np.nan], "dbp": [80.]})
        r = execute_pipeline(f, {"operations": [{"type": "missing", "strategy": "drop_rows", "columns": ["sbp"]}]}, MAPPING)
        self.assertEqual(r.frame.shape, (0, 2))

    def test_unknown_configuration_and_false_confirmations_rejected(self):
        for config in [{"scale": True}, {"schema_version": True}, {"operations": [{"type": "pca"}]}, {"operations": [{"type": "missing", "typo": 1}]}, {"iqr_multiplier": float("nan")}, {"operations": [{"type": "duplicates", "confirmed": "yes"}]}]:
            with self.subTest(config=config), self.assertRaises(ValueError):
                execute_pipeline(fixture(), config, MAPPING)

    def test_default_excludes_coded_questionnaire_and_design_from_iqr(self):
        r = execute_pipeline(fixture(), {}, MAPPING)
        columns = [b["column"] for b in r.report["before"]["outliers"]["bounds"]]
        self.assertNotIn("BPQ030", columns)
        self.assertNotIn("id", columns)

    def test_explicit_nonexistent_and_nonnumeric_screening_columns_rejected(self):
        for config in [{"numeric_columns": ["absent"]}, {"protected_columns": ["absent"]},
                       {"outlier_columns": ["category"]}, {"missing_threshold": "50"}]:
            with self.assertRaises(CleaningError):
                execute_pipeline(fixture(), config, MAPPING)

    def test_removing_required_source_reports_missing_mapping(self):
        f = pd.DataFrame({"sbp": [120., np.nan, np.nan], "dbp": [80.] * 3})
        result = execute_pipeline(f, {"operations": [{"type": "missing", "strategy": "drop_columns", "columns": ["sbp"], "threshold": 50}]}, MAPPING)
        self.assertEqual(result.report["after"]["validation"]["missing_required_fields"], ["systolic_bp"])

    def test_multiple_removals_keep_original_row_lineage(self):
        f = fixture()
        config = {"operations": [{"type": "missing", "strategy": "drop_rows", "columns": ["sbp"]}, {"type": "duplicates", "confirmed": True}]}
        result = execute_pipeline(f, config, MAPPING)
        self.assertEqual(result.report["operations"][0]["removed_positions"], [5])
        self.assertEqual(result.report["operations"][1]["removed_positions"], [1])
        self.assertEqual(result.report["output_original_row_positions"], [0, 2, 3, 4])


if __name__ == "__main__":
    unittest.main()
