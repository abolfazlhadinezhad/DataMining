"""Astra C1/M1-M5/S1-S4 regressions. All observations are software fixtures."""

import json
import unittest

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from src.data.cleaning.pipeline import execute_pipeline
from src.data.cleaning.missing_values import handle_missing
from src.data.cleaning.outliers import handle_outliers
from src.data.column_roles import column_roles
from src.data.derived import assess_derived
from src.data.nhanes_loader import MEASUREMENT_DEPENDENCIES, SELECTED_COLUMNS, add_derived_features, merge_sources
from src.data.profiling import profile_dataframe
from src.data.schema import detect_columns
from src.data.validation import validate_dataframe
from test_nhanes_data import synthetic_sources


def fixture():
    merged, _ = merge_sources(synthetic_sources())
    frame = merged[list(SELECTED_COLUMNS)].copy()
    frame["RIDAGEYR"] = [30., 40., 50.]
    return add_derived_features(frame)


def mapping_for(frame):
    return {k: v["selection"] for k, v in detect_columns(list(frame)).items()}


def independently_derived(frame):
    groups, result = {}, {}
    for kind, prefix in (("systolic", "BPXOSY"), ("diastolic", "BPXODI"), ("pulse", "BPXOPLS")):
        values = frame[[f"{prefix}{i}" for i in (1, 2, 3)]].to_numpy(dtype=float, na_value=np.nan)
        valid = np.isfinite(values) & (values > 0)
        count = valid.sum(axis=1)
        mean = np.full(len(frame), np.nan)
        np.divide(np.where(valid, values, 0).sum(axis=1), count, out=mean, where=count >= 2)
        result["avg_" + kind] = mean
        groups[kind] = valid
    result["pulse_pressure"] = result["avg_systolic"] - result["avg_diastolic"]
    result["mean_arterial_pressure"] = (result["avg_systolic"] + 2 * result["avg_diastolic"]) / 3
    result["bp_readings_count"] = (groups["systolic"] & groups["diastolic"]).sum(axis=1)
    result["pulse_readings_count"] = groups["pulse"].sum(axis=1)
    return result


class FinalAuditRegressionTests(unittest.TestCase):
    def test_boolean_measurements_are_excluded_from_validation_and_means(self):
        frame = fixture()
        frame["BPXOSY1"] = pd.Series([True, np.bool_(False), 150], dtype=object)
        frame[["BPXOSY2", "BPXOSY3"]] = 120.
        result = execute_pipeline(frame, {}, mapping_for(frame), source_type="builtin_nhanes")
        self.assertEqual(result.frame.avg_systolic.tolist(), [120., 120., 130.])
        bad = [i for i in result.report["after"]["validation"]["issues"]
               if i["column"] == "BPXOSY1" and i["code"] == "non_numeric"]
        self.assertEqual(bad[0]["positions"], [0, 1])

    def test_incomplete_numbered_groups_compare_only_the_shared_visit(self):
        frame = pd.DataFrame({"BPXOSY1": [100], "BPXOSY2": [145], "BPXODI2": [110], "BPXODI3": [85]})
        mapping = mapping_for(frame)
        units = {f: {"unit": "mmHg", "confirmed": True} for f in ("systolic_bp", "diastolic_bp")}
        report = validate_dataframe(frame, mapping, units=units)
        self.assertEqual([(p["systolic"], p["diastolic"]) for p in report["paired_reading_checks"]],
                         [("BPXOSY2", "BPXODI2")])
        self.assertEqual(report["suspicious_rows"], 0)
        with self.assertRaises(ValueError):
            validate_dataframe(frame, mapping, units=units,
                               measurement_pairs=[{"systolic": "BPXOSY1", "diastolic": "BPXODI2"}])

    def test_range_uses_effective_column_unit(self):
        frame = pd.DataFrame({"s": [16.]})
        rule = {"s": {"min": 50, "unit": "mmHg", "rationale": "Test instrument"}}
        for label, confirmed in [("kPa", True), ("", False)]:
            report = validate_dataframe(frame, {"systolic_bp": "s"},
                units={"systolic_bp": {"unit": "mmHg", "confirmed": True}},
                column_units={"s": {"unit": label, "confirmed": confirmed}}, technical_ranges=rule)
            self.assertEqual(report["unperformed_checks"][0]["check"], "technical_range")
            self.assertFalse(report["issues"])

    def test_custom_questionnaire_and_identifier_protections(self):
        frame = pd.DataFrame({"q": [1., None], "pid": ["A-1", "0002"]})
        config = {"column_roles": {"q": "questionnaire"}, "numeric_columns": ["pid"]}
        mapping = {"participant_id": "pid"}
        operations = [
            {"type": "missing", "strategy": "constant", "columns": ["q"], "value": 2, "confirm_medical_risk": True},
            {"type": "invalid", "action": "set_missing", "columns": ["pid"], "codes": ["non_numeric"], "confirmed": True},
            {"type": "missing", "strategy": "drop_rows", "columns": ["q"]},
        ]
        for op in operations:
            with self.subTest(op=op), self.assertRaises(ValueError):
                execute_pipeline(frame, {**config, "operations": [op]}, mapping)
        result = execute_pipeline(frame, {**config, "operations": [{**operations[-1], "confirmed": True}]}, mapping)
        self.assertEqual(result.frame.pid.tolist(), ["A-1"])
        self.assertTrue(result.report["operations"][0]["warnings"])


class DerivedConsistencyTests(unittest.TestCase):
    def test_c1_all_seven_recalculated_after_each_source_imputation(self):
        frame = fixture()
        before = frame.copy(deep=True)
        ops = [{"type": "missing", "strategy": "constant", "columns": [c], "value": value, "confirm_medical_risk": True}
               for c, value in (("BPXOSY2", 160), ("BPXODI2", 75), ("BPXOPLS2", 90))]
        for count in range(1, len(ops) + 1):
            result = execute_pipeline(frame, {"operations": ops[:count]}, mapping_for(frame), source_type="builtin_nhanes")
            expected = independently_derived(result.frame)
            for column in MEASUREMENT_DEPENDENCIES:
                np.testing.assert_allclose(result.frame[column], expected[column], rtol=1e-15, equal_nan=True)
                self.assertEqual(result.report["after"]["derived_consistency"]["features"][column]["status"], "consistent")
        assert_frame_equal(frame, before)

    def test_c1_inconsistent_existing_derived_values_repaired_on_empty_config(self):
        frame = fixture()
        frame.loc[0, list(MEASUREMENT_DEPENDENCIES)] = 999.
        result = execute_pipeline(frame, {}, mapping_for(frame), source_type="builtin_nhanes")
        for column, expected in independently_derived(frame).items():
            np.testing.assert_allclose(result.frame[column], expected, equal_nan=True)
        self.assertFalse(result.report["before"]["derived_consistency"]["analytical_ready"])
        self.assertTrue(result.report["after"]["derived_consistency"]["analytical_ready"])

    def test_c1_missing_source_and_intermediate_dependency_are_unavailable(self):
        frame = fixture()
        for removed in ("BPXOSY3", "avg_systolic"):
            altered = frame.drop(columns=removed)
            result, report = assess_derived(altered, source_type="builtin_nhanes", reconcile=True)
            self.assertTrue(result.pulse_pressure.isna().all())
            self.assertTrue(result.mean_arterial_pressure.isna().all())
            self.assertFalse(report["analytical_ready"])
            np.testing.assert_allclose(result.avg_pulse, independently_derived(frame)["avg_pulse"], equal_nan=True)

    def test_c1_declared_empty_registry_cannot_disable_nhanes_checks(self):
        frame = fixture()
        frame.loc[0, "avg_systolic"] = 999.
        result = execute_pipeline(frame, {"derived_features": []}, mapping_for(frame), source_type="builtin_nhanes")
        self.assertEqual(len(result.report["after"]["derived_consistency"]["managed_features"]), 7)
        self.assertEqual(result.frame.avg_systolic.iloc[0], 130.)

    def test_c1_derived_unit_cannot_disagree_with_confirmed_raw_units(self):
        frame = fixture()
        mapping = mapping_for(frame)
        units = {"systolic_bp": {"unit": "mmHg", "confirmed": True}, "diastolic_bp": {"unit": "mmHg", "confirmed": True}, "pulse": {"unit": "beats/minute", "confirmed": True}}
        column_units = {f"BPXO{kind}{i}": {"unit": unit, "confirmed": True}
                        for kind, unit in (("SY", "kPa"), ("DI", "mmHg"), ("PLS", "beats/minute")) for i in (1, 2, 3)}
        result = execute_pipeline(frame, {"units": units, "column_units": column_units}, mapping)
        self.assertTrue(result.frame.avg_systolic.isna().all())
        self.assertEqual(result.report["after"]["derived_consistency"]["features"]["avg_systolic"]["reason"], "incompatible_derived_unit")
        units["systolic_bp"]["unit"] = "kPa"
        for i in (1, 2, 3):
            column_units[f"BPXOSY{i}"]["unit"] = "mmHg"
        result = execute_pipeline(frame, {"units": units, "column_units": column_units}, mapping)
        self.assertTrue(result.frame.pulse_pressure.isna().all())
        self.assertEqual(result.report["after"]["derived_consistency"]["features"]["pulse_pressure"]["reason"], "unavailable_dependency")


class ScreeningAndNullableTests(unittest.TestCase):
    def test_m2_exact_row_sets_and_multiplier_match_overview_operation_execution(self):
        frame = pd.DataFrame({"pid": [1, 2, 3, 4, 5, 999], "gender": [1, 1, 2, 2, 2, 9],
                              "WTMEC2YR": [1, 1, 1, 1, 1, 1e9], "SDMVPSU": [1, 1, 1, 2, 2, 99],
                              "bmi": [20., 21., 22., 23., 24., 100.]})
        mapping = {"participant_id": "pid", "gender": "gender", "bmi": "bmi"}
        config = {"iqr_multiplier": 2., "operations": [{"type": "outliers", "action": "flag"}]}
        result = execute_pipeline(frame, config, mapping)
        overview = result.report["before"]["outliers"]
        operation = result.report["operations"][0]["screening"]
        _, direct = handle_outliers(frame, {}, mapping, configuration=config)
        self.assertEqual(overview["columns"], ["bmi"])
        for report in (operation, direct["screening"], result.report["after"]["outliers"]):
            self.assertEqual(set(report["positions"]), set(overview["positions"]))
            self.assertEqual(report["columns"], overview["columns"])
            self.assertEqual(report["multiplier"], 2.)
        assert_frame_equal(result.frame, frame)

    def test_m2_explicit_operation_configuration_is_used_by_preview_report(self):
        frame = pd.DataFrame({"weight": [1., 2., 3., 4., 100.]})
        result = execute_pipeline(frame, {"operations": [{"type": "outliers", "columns": ["weight"], "multiplier": 5.}]})
        self.assertEqual(result.report["before"]["outliers"]["multiplier"], 5.)
        self.assertEqual(result.report["before"]["outliers"]["flags"], result.report["operations"][0]["screening"]["flags"])

    def test_m2_identifiers_gender_and_weights_cannot_be_screened_as_continuous(self):
        frame = pd.DataFrame({"SEQN": [1, 2, 999], "gender": [1, 2, 9], "WTMEC2YR": [1., 2., 1000.]})
        for column in frame:
            with self.assertRaises(ValueError):
                handle_outliers(frame, {"columns": [column]})

    def test_m3_nullable_5_row_reproducer_empty_configuration_all_reports(self):
        for dtype in ("Int64", "Float64"):
            frame = pd.DataFrame({"sbp": pd.Series([120, 121, 122, 220, pd.NA], dtype=dtype),
                                  "dbp": pd.Series([80, 81, 82, 90, pd.NA], dtype=dtype)})
            mapping = {"systolic_bp": "sbp", "diastolic_bp": "dbp"}
            profile_dataframe(frame)
            validate_dataframe(frame, mapping)
            result = execute_pipeline(frame, {}, mapping)
            json.dumps(result.report, allow_nan=False)
            assert_frame_equal(result.frame, frame)
            self.assertEqual(result.report["after"]["outliers"]["positions"], [3])

    def test_m3_all_missing_nullable_and_empty_rows_do_not_crash(self):
        for frame in (pd.DataFrame({"weight": pd.Series([pd.NA] * 5, dtype="Int64")}),
                      pd.DataFrame({"weight": pd.Series(dtype="Float64")})):
            json.dumps(execute_pipeline(frame, {}).report, allow_nan=False)

    def test_s2_after_row_removal_iqr_reports_both_position_spaces(self):
        frame = pd.DataFrame({"weight": [None, 1., 2., 3., 4., 100.], "keep": ["x"] * 6})
        config = {"operations": [{"type": "missing", "strategy": "drop_rows", "columns": ["weight"]}, {"type": "outliers", "action": "flag"}]}
        result = execute_pipeline(frame, config)
        screening = result.report["operations"][1]["screening"]
        self.assertEqual(screening["positions"], [4])
        self.assertEqual(screening["original_positions"], [5])
        self.assertEqual(screening["flags"][0]["input_position"], 4)
        self.assertEqual(screening["flags"][0]["original_position"], 5)


class UnitAndRoleTests(unittest.TestCase):
    def test_m4_unknown_and_mixed_units_never_compared(self):
        frame = pd.DataFrame({"sbp": [16.], "dbp": [80.]})
        mapping = {"systolic_bp": "sbp", "diastolic_bp": "dbp"}
        for units, reason in [({}, "unknown_units"), ({"systolic_bp": {"unit": "kPa", "confirmed": True}, "diastolic_bp": {"unit": "mmHg", "confirmed": True}}, "incompatible_units")]:
            result = validate_dataframe(frame, mapping, units=units)
            self.assertEqual(result["suspicious_rows"], 0)
            self.assertEqual(result["unperformed_checks"][0]["reason"], reason)
            self.assertFalse(result["paired_reading_checks"][0]["performed"])

    def test_m4_individual_pair_inconsistency_hidden_by_averages_is_flagged(self):
        frame = pd.DataFrame({"s1": [70.], "s2": [170.], "d1": [90.], "d2": [70.]})
        mapping = {"systolic_bp": ["s1", "s2"], "diastolic_bp": ["d1", "d2"]}
        units = {f: {"unit": "mmHg", "confirmed": True} for f in mapping}
        report = validate_dataframe(frame, mapping, units=units)
        self.assertGreater(frame[["s1", "s2"]].mean(axis=1).iloc[0], frame[["d1", "d2"]].mean(axis=1).iloc[0])
        self.assertEqual(report["suspicious_rows"], 1)
        self.assertTrue(any(i["column"] == "s1 / d1" for i in report["issues"]))

    def test_m4_explicit_pairs_column_units_and_legitimate_extremes_are_preserved(self):
        frame = pd.DataFrame({"custom_sy": [250.], "custom_di": [100.]})
        units = {c: {"unit": "mmHg", "confirmed": True} for c in frame}
        report = validate_dataframe(frame, column_units=units, measurement_pairs=[{"systolic": "custom_sy", "diastolic": "custom_di"}])
        self.assertEqual(report["suspicious_rows"], 0)
        self.assertTrue(report["paired_reading_checks"][0]["performed"])
        self.assertEqual(frame.custom_sy.iloc[0], 250.)

    def test_m4_builtin_column_unit_override_cannot_contradict_official_metadata(self):
        frame = fixture()
        with self.assertRaises(ValueError):
            validate_dataframe(frame, mapping_for(frame), source_type="builtin_nhanes", column_units={"avg_systolic": {"unit": "kPa", "confirmed": True}})

    def test_m5_numeric_and_zero_padded_mapped_identifiers_cannot_be_imputed(self):
        for column in ("SEQN", "custom_identifier"):
            for values in (pd.Series([1, 2, pd.NA], dtype="Int64"), pd.Series(["001", "002", None], dtype=object)):
                frame = pd.DataFrame({column: values})
                mapping = {"participant_id": column}
                before = frame.copy(deep=True)
                for strategy in ("mean", "median", "mode", "constant"):
                    with self.assertRaises(ValueError):
                        handle_missing(frame, {"strategy": strategy, "columns": [column], "value": 1.5, "confirm_medical_risk": True}, mapping)
                assert_frame_equal(frame, before)

    def test_s3_structural_missingness_row_removal_has_explicit_warning(self):
        _, audit = handle_missing(pd.DataFrame({"BPQ150": [1., None]}), {"strategy": "drop_rows", "columns": ["BPQ150"], "confirmed": True})
        self.assertEqual(audit["structural_missingness_columns"], ["BPQ150"])
        self.assertTrue(audit["warnings"])

    def test_s4_roles_distinguish_storage_from_scientific_meaning(self):
        frame = pd.DataFrame({"SEQN": [1], "gender": [1], "WTMEC2YR": [1.], "SDMVPSU": [1], "bmi": [20.], "code": [7]})
        roles = column_roles(frame)
        self.assertEqual([roles[c]["role"] for c in frame], ["identifier", "categorical", "survey_weight", "survey_design", "continuous", "unclassified_numeric"])
        self.assertEqual(profile_dataframe(frame)["columns"][0]["role"], "identifier")


if __name__ == "__main__":
    unittest.main()
