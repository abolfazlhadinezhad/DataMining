"""Synthetic import fixtures are software tests only, never research results."""

from contextlib import contextmanager
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from pandas.testing import assert_frame_equal

from src.data.dataset_import import DatasetImportError, parse_upload, upload_token, worksheet_names
from src.data.dataset_session import clear_dataset, set_dataset, update_mapping
from src.data.dataset_validation import quality_summary, validate_mapping
from src.data.nhanes_loader import PROJECT_ROOT, average_readings, load_prepared_adults
from src.data.schema import SCHEMA, csv_template, detect_columns


def synthetic_workbook(rows=None) -> bytes:
    workbook = Workbook()
    workbook.active.title = "First"
    for row in rows if rows is not None else [["sbp", "dbp"], [120, 80]]:
        workbook.active.append(row)
    second = workbook.create_sheet("Second")
    second.append(["systolic", "diastolic"])
    second.append([130, 85])
    target = io.BytesIO()
    workbook.save(target)
    workbook.close()
    return target.getvalue()


def synthetic_frame() -> pd.DataFrame:
    return pd.DataFrame({"id": ["001", "002", "002"], "sbp": [120., 130., np.nan], "dbp": [80., 85., 90.], "age": [20., 40., 60.]})


class ParsingTests(unittest.TestCase):
    def test_csv_numeric_types_missingness_and_leading_zero_ids(self):
        frame = parse_upload("test.CSV", b"id,sbp,dbp,gender\n001,120,80,NA\n002,,85,F\n")
        self.assertEqual(frame.shape, (2, 4))
        self.assertEqual(frame.id.tolist(), ["001", "002"])
        self.assertTrue(pd.isna(frame.sbp.iloc[1]))
        self.assertEqual(frame.gender.iloc[0], "NA")
        self.assertTrue(pd.api.types.is_numeric_dtype(frame.dbp))

    def test_persian_utf8_bom_and_selected_legacy_encoding(self):
        text = "sbp,dbp,gender\n120,80,زن\n"
        for encoding in ("utf-8-sig", "cp1256", "utf-16"):
            with self.subTest(encoding=encoding):
                frame = parse_upload("test.csv", text.encode(encoding), encoding=encoding)
                self.assertEqual(frame.gender.iloc[0], "زن")

    def test_long_numeric_identifiers_do_not_lose_precision(self):
        identifier = "1234567890123456789012345"
        frame = parse_upload("test.csv", f"id,sbp,dbp\n{identifier},120,80".encode())
        self.assertEqual(frame.id.iloc[0], identifier)

    def test_encoding_error_is_useful_and_not_a_silent_fallback(self):
        with self.assertRaisesRegex(DatasetImportError, "کدگذاری"):
            parse_upload("test.csv", b"sbp,dbp\n\xff,80")

    def test_explicit_delimiters_and_quoted_multiline_values(self):
        frame = parse_upload("test.csv", b'sbp;dbp;note\n120;80;"line1\nline2"\n', delimiter=";")
        self.assertEqual(frame.note.iloc[0], "line1\nline2")
        frame = parse_upload("test.csv", b"sbp\tdbp\n120\t80", delimiter="\t")
        self.assertEqual(frame.shape, (1, 2))

    def test_empty_and_header_only_files_are_rejected(self):
        for content in (b"", b"   ", b"sbp,dbp\n", b"sbp,dbp\n,\n"):
            with self.subTest(content=content), self.assertRaises(DatasetImportError):
                parse_upload("empty.csv", content)

    def test_unsupported_and_disguised_binary_files_are_rejected(self):
        for name, content in (("test.pkl", b"pickle"), ("test.py", b"print('x')"), ("test.xls", b"excel"), ("binary.csv", b"\x00\x01"), ("fake.xlsx", b"not excel")):
            with self.subTest(name=name), self.assertRaises(DatasetImportError):
                parse_upload(name, content)

    def test_malformed_csv_never_silently_discards_or_shifts_cells(self):
        for content in (b"sbp,dbp\n120,80,70", b"sbp,dbp\n120", b'sbp,dbp\n"120,80'):
            with self.subTest(content=content), self.assertRaises(DatasetImportError):
                parse_upload("broken.csv", content)

    def test_duplicate_and_blank_csv_headers_are_rejected(self):
        for content in (b"sbp,sbp\n120,80", b" sbp ,SBP\n120,80", b"sbp,\n120,80"):
            with self.subTest(content=content), self.assertRaises(DatasetImportError):
                parse_upload("duplicate.csv", content)

    def test_upload_and_table_size_limits_are_enforced(self):
        with patch("src.data.dataset_import.MAX_UPLOAD_BYTES", 4):
            with self.assertRaises(DatasetImportError):
                parse_upload("large.csv", b"sbp,dbp\n120,80")
        with patch("src.data.dataset_import.MAX_ROWS", 1):
            with self.assertRaises(DatasetImportError):
                parse_upload("large.csv", b"sbp,dbp\n120,80\n130,85")
        with patch("src.data.dataset_import.MAX_COLUMNS", 1):
            with self.assertRaises(DatasetImportError):
                parse_upload("wide.csv", b"sbp,dbp\n120,80")

    def test_xlsx_sheet_listing_and_selection(self):
        content = synthetic_workbook()
        self.assertEqual(worksheet_names("test.xlsx", content), ["First", "Second"])
        first = parse_upload("test.xlsx", content, sheet_name="First")
        second = parse_upload("test.xlsx", content, sheet_name="Second")
        self.assertEqual(first.sbp.iloc[0], 120)
        self.assertEqual(second.systolic.iloc[0], 130)
        with self.assertRaises(DatasetImportError):
            parse_upload("test.xlsx", content, sheet_name="Missing")

    def test_chart_sheets_are_not_offered_as_data_worksheets(self):
        workbook = Workbook()
        workbook.active.append(["sbp", "dbp"])
        workbook.active.append([120, 80])
        chart = BarChart()
        chart.add_data(Reference(workbook.active, min_col=1, max_col=2, min_row=1, max_row=2), titles_from_data=True)
        workbook.create_chartsheet("ChartOnly").add_chart(chart)
        buffer = io.BytesIO()
        workbook.save(buffer)
        workbook.close()
        self.assertEqual(worksheet_names("test.xlsx", buffer.getvalue()), ["Sheet"])
        with self.assertRaises(DatasetImportError):
            parse_upload("test.xlsx", buffer.getvalue(), sheet_name="ChartOnly")

    def test_empty_xlsx_and_duplicate_headers_are_rejected(self):
        for rows in ([], [["sbp", "dbp"]], [["sbp", "sbp"], [120, 80]], [[None, "dbp"], [120, 80]]):
            with self.subTest(rows=rows), self.assertRaises(DatasetImportError):
                parse_upload("test.xlsx", synthetic_workbook(rows), sheet_name="First")

    def test_xlsx_formulas_are_not_executed(self):
        frame = parse_upload("test.xlsx", synthetic_workbook([["sbp", "dbp"], ["=100+20", 80]]), sheet_name="First")
        self.assertEqual(frame.sbp.iloc[0], "=100+20")
        result = validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp"})
        self.assertFalse(result.valid)

    def test_corrupt_workbook_xml_has_a_persian_error(self):
        buffer = io.BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("[Content_Types].xml", "<broken>")
            archive.writestr("xl/workbook.xml", "<broken>")
        with self.assertRaisesRegex(DatasetImportError, "XLSX"):
            worksheet_names("broken.xlsx", buffer.getvalue())

    def test_temporary_csv_and_xlsx_files(self):
        with tempfile.TemporaryDirectory() as directory:
            csv_path, excel_path = Path(directory) / "software_test.csv", Path(directory) / "software_test.xlsx"
            csv_path.write_bytes(b"sbp,dbp\n120,80")
            excel_path.write_bytes(synthetic_workbook())
            self.assertEqual(parse_upload(csv_path.name, csv_path.read_bytes()).shape, (1, 2))
            self.assertEqual(parse_upload(excel_path.name, excel_path.read_bytes(), sheet_name="First").shape, (1, 2))

    def test_template_has_only_twelve_headers(self):
        text = csv_template().decode("utf-8-sig")
        self.assertEqual(text.strip().split(","), list(SCHEMA))
        self.assertEqual(len(text.splitlines()), 1)


class DetectionAndValidationTests(unittest.TestCase):
    def test_common_aliases_case_spaces_and_punctuation(self):
        columns = [" SBP ", "D_b_P", "Age Years", "SEX", "heart-rate", "BMI", "weight_kg", "height cm", "waist", "subject_id"]
        result = detect_columns(columns)
        for field, expected in (("systolic_bp", " SBP "), ("diastolic_bp", "D_b_P"), ("age", "Age Years"), ("gender", "SEX"), ("pulse", "heart-rate"), ("bmi", "BMI"), ("participant_id", "subject_id")):
            self.assertEqual(result[field]["selection"], expected)

    def test_ambiguous_aliases_require_manual_review(self):
        result = detect_columns(["sbp", "systolic", "dbp", "estimated_systolic_target"])
        self.assertEqual(result["systolic_bp"]["status"], "ambiguous")
        self.assertIsNone(result["systolic_bp"]["selection"])
        self.assertNotIn("estimated_systolic_target", result["systolic_bp"]["candidates"])

    def test_nhanes_averages_take_precedence_over_original_readings(self):
        columns = ["SEQN", "RIDAGEYR", "RIAGENDR", "avg_systolic", "avg_diastolic", "avg_pulse", "BMXBMI", "BMXWT", "BMXHT", "BMXWAIST", "hypertension_self_reported", "taking_bp_medication", "BPXOSY1", "BPXOSY2", "BPXOSY3"]
        result = detect_columns(columns)
        self.assertTrue(all(info["selection"] is not None for info in result.values()))
        self.assertEqual(result["systolic_bp"]["selection"], "avg_systolic")

    def test_nhanes_individual_alias_and_normalized_collision(self):
        result = detect_columns(["BPXOSY1", "BPXODI1"])
        self.assertEqual(result["systolic_bp"]["selection"], "BPXOSY1")
        result = detect_columns(["BPXOSY1", "BPXO_SY1", "BPXOSY2"])
        self.assertIsNone(result["systolic_bp"]["selection"])

    def test_required_missing_unknown_sources_and_conflicts(self):
        frame = synthetic_frame()
        for mapping in ({}, {"systolic_bp": "missing", "diastolic_bp": "dbp"}, {"systolic_bp": "sbp", "diastolic_bp": "sbp"}, {"unknown": "sbp"}):
            with self.subTest(mapping=mapping):
                self.assertFalse(validate_mapping(frame, mapping).valid)

    def test_partial_numeric_conversion_is_reported_and_original_preserved(self):
        frame = pd.DataFrame({"sbp": ["120", "invalid", "inf", None], "dbp": [80., 80., 85., 90.]})
        original = frame.copy(deep=True)
        result = validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp"})
        self.assertTrue(result.valid)
        self.assertEqual(result.conversions["systolic_bp"], 2)
        self.assertEqual(result.canonical.systolic_bp.isna().sum(), 3)
        assert_frame_equal(frame, original)

    def test_no_usable_measurement_and_empty_frames_are_invalid(self):
        for values in ([None, None], ["bad", "bad"], [-10., 0.], [True, False]):
            frame = pd.DataFrame({"sbp": values, "dbp": [80., 90.]})
            self.assertFalse(validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp"}).valid)
        self.assertFalse(validate_mapping(pd.DataFrame(columns=["sbp", "dbp"]), {"systolic_bp": "sbp", "diastolic_bp": "dbp"}).valid)

    def test_excel_dates_are_not_accepted_as_numeric_pressure(self):
        frame = pd.DataFrame({"sbp": pd.to_datetime(["2026-01-01"]), "dbp": [80.]})
        result = validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp"})
        self.assertFalse(result.valid)
        self.assertEqual(result.conversions["systolic_bp"], 1)

    def test_canonical_order_optional_fields_and_missingness(self):
        frame = synthetic_frame()
        result = validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp", "participant_id": "id", "age": "age"})
        self.assertTrue(result.valid)
        self.assertEqual(list(result.canonical), ["participant_id", "age", "systolic_bp", "diastolic_bp"])
        self.assertEqual(result.canonical.participant_id.iloc[0], "001")
        self.assertTrue(pd.isna(result.canonical.systolic_bp.iloc[2]))

    def test_derived_readings_reuse_phase_two_rule_and_preserve_raw(self):
        frame = pd.DataFrame({"BPXOSY1": [120., 120.], "BPXOSY2": [140., np.nan], "BPXOSY3": [np.nan, np.nan], "BPXODI1": [70., 70.], "BPXODI2": [90., 90.]})
        before = frame.copy(deep=True)
        mapping = {key: info["selection"] for key, info in detect_columns(list(frame)).items()}
        with patch("src.data.dataset_validation.average_readings", wraps=average_readings) as shared:
            result = validate_mapping(frame, mapping)
            self.assertEqual(shared.call_count, 2)
        self.assertTrue(result.valid)
        self.assertEqual(result.canonical.systolic_bp.iloc[0], 130.)
        self.assertTrue(pd.isna(result.canonical.systolic_bp.iloc[1]))
        self.assertEqual(result.canonical.diastolic_bp.tolist(), [80., 80.])
        assert_frame_equal(frame, before)

    def test_invalid_or_conflicting_reading_group_is_rejected(self):
        frame = pd.DataFrame({"BPXOSY1": [120.], "BPXOSY2": [130.], "dbp": [80.]})
        for mapping in ({"systolic_bp": ("BPXOSY1",), "diastolic_bp": "dbp"}, {"systolic_bp": ("BPXOSY1", "BPXOSY2"), "diastolic_bp": "dbp", "age": "BPXOSY1"}):
            self.assertFalse(validate_mapping(frame, mapping).valid)

    def test_nhanes_questionnaire_unknowns_never_become_no(self):
        frame = pd.DataFrame({"sbp": [120.] * 5, "dbp": [80.] * 5, "BPQ020": [1., 2., 7., 9., np.nan]})
        result = validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp", "hypertension_self_reported": "BPQ020"})
        values = result.canonical.hypertension_self_reported
        self.assertEqual(values.iloc[:2].tolist(), [1., 2.])
        self.assertTrue(values.iloc[2:].isna().all())

    def test_custom_questionnaire_codes_are_not_reinterpreted(self):
        frame = pd.DataFrame({"sbp": [120., 130.], "dbp": [80., 85.], "history": ["Yes", None]})
        result = validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp", "hypertension_self_reported": "history"})
        self.assertEqual(result.canonical.hypertension_self_reported.iloc[0], "Yes")
        self.assertTrue(pd.isna(result.canonical.hypertension_self_reported.iloc[1]))

    def test_duplicate_rows_ids_and_missingness_are_reported(self):
        frame = pd.concat([synthetic_frame(), synthetic_frame().iloc[[0]]], ignore_index=True)
        summary = quality_summary(frame)
        self.assertEqual(summary["duplicate_rows"], 1)
        self.assertEqual(summary["numeric_columns"], 3)
        self.assertEqual(summary["categorical_columns"], 1)
        profile = summary["profile"].set_index("ستون")
        self.assertEqual(profile.loc["sbp", "مقدار گمشده"], 1)
        self.assertEqual(profile.loc["sbp", "درصد گمشده"], 25.)
        result = validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp", "participant_id": "id"})
        self.assertTrue(any("شناسهٔ تکراری" in warning for warning in result.warnings))
        self.assertEqual(len(result.canonical), 4)

    def test_suspicious_values_warn_without_deletion_or_diagnosis(self):
        frame = pd.DataFrame({"sbp": [350., 60.], "dbp": [80., 90.], "age": [-1., 30.]})
        result = validate_mapping(frame, {"systolic_bp": "sbp", "diastolic_bp": "dbp", "age": "age"})
        self.assertTrue(result.valid)
        self.assertGreaterEqual(len(result.warnings), 3)
        self.assertEqual(result.canonical.systolic_bp.tolist(), [350., 60.])


class SessionTests(unittest.TestCase):
    def test_dataset_identity_reuses_original_and_confirmed_mapping(self):
        state = {}
        self.assertTrue(set_dataset(state, synthetic_frame(), name="test", source="unit test only", token="one"))
        state["dataset_current"]["canonical"] = pd.DataFrame({"systolic_bp": [120.]})
        self.assertFalse(set_dataset(state, pd.DataFrame(), name="other", source="unit test only", token="one"))
        self.assertEqual(state["dataset_current"]["name"], "test")
        self.assertIsNotNone(state["dataset_current"]["canonical"])

    def test_changed_mapping_invalidates_canonical_and_replacement_clears_widgets(self):
        state = {}
        set_dataset(state, synthetic_frame(), name="test", source="unit test only", token="one")
        current = state["dataset_current"]
        current["canonical"] = pd.DataFrame({"systolic_bp": [120.]})
        update_mapping(current, {"systolic_bp": "age", "diastolic_bp": "dbp"})
        self.assertIsNone(current["canonical"])
        state["dataset_map_systolic_bp"] = "age"
        set_dataset(state, synthetic_frame(), name="new", source="unit test only", token="two")
        self.assertNotIn("dataset_map_systolic_bp", state)

    def test_clear_removes_all_dataset_state_without_touching_other_features(self):
        state = {"dataset_current": {}, "dataset_upload_0": b"unit test", "dataset_workbook": {}, "other": 7}
        clear_dataset(state)
        self.assertEqual(state, {"dataset_epoch": 1, "other": 7})

    def test_tokens_include_worksheet_and_parser_configuration(self):
        base = upload_token("test.csv", b"unit test", None, "utf-8-sig", ",")
        for args in (("test.csv", b"other", None, "utf-8-sig", ","), ("test.xlsx", b"unit test", "Second", "utf-8-sig", ","), ("test.csv", b"unit test", None, "cp1256", ",")):
            self.assertNotEqual(base, upload_token(*args))


class PreparedNhanesTests(unittest.TestCase):
    def test_missing_prepared_file_is_not_replaced_or_downloaded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "absent.csv"
            with self.assertRaises(ValueError):
                load_prepared_adults(path)
            self.assertFalse(path.exists())

    @unittest.skipUnless((PROJECT_ROOT / "data/processed/nhanes_adults.csv").is_file(), "Build the real NHANES adult extract first.")
    def test_real_prepared_dataset_detects_all_twelve_fields(self):
        frame = load_prepared_adults()
        mapping = {key: info["selection"] for key, info in detect_columns(list(frame)).items()}
        self.assertTrue(all(mapping.values()))
        result = validate_mapping(frame, mapping)
        self.assertTrue(result.valid, result.errors)
        self.assertEqual(list(result.canonical), list(SCHEMA))
        self.assertEqual(len(result.canonical), len(frame))


if __name__ == "__main__":
    unittest.main()
