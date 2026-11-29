"""Synthetic fixtures are ONLY unit-test data, never research observations.

Run with: python -m unittest discover -s tests -v
Real-file integration checks run when the four CDC XPT files are present.
"""

from contextlib import contextmanager
import copy
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal, assert_series_equal

from src.data.nhanes_loader import (
    CDC_BASE, DERIVED_COLUMNS, PROJECT_ROOT, SELECTED_COLUMNS, SOURCE_COLUMNS,
    NhanesDataError, add_derived_features, download_source, load_xpt,
    merge_sources, read_manifest, recode_questionnaire, select_adults,
    select_variables, sha256_file, validate_seqn, verify_manifest_entry,
)
from src.data.nhanes_report import make_quality_report


def synthetic_sources() -> dict[str, pd.DataFrame]:
    """Three clearly synthetic people with known answers and reading means."""
    sources = {
        source: pd.DataFrame({column: [np.nan] * 3 for column in columns})
        for source, columns in SOURCE_COLUMNS.items()
    }
    for frame in sources.values():
        frame["SEQN"] = [1., 2., 3.]
    bp = sources["BPXO_L"]
    bp[["BPXOSY1", "BPXOSY2", "BPXOSY3"]] = [[120., 130., 140.], [120., 140., np.nan], [120., np.nan, np.nan]]
    bp[["BPXODI1", "BPXODI2", "BPXODI3"]] = [[70., 80., 90.], [70., np.nan, np.nan], [np.nan, 70., 90.]]
    bp[["BPXOPLS1", "BPXOPLS2", "BPXOPLS3"]] = [[60., 70., 80.], [60., 80., np.nan], [60., np.nan, np.nan]]
    sources["DEMO_L"]["RIDAGEYR"] = [19., 20., 80.]
    sources["DEMO_L"]["WTMEC2YR"] = [10., 20., 30.]
    for column in ("BPQ020", "BPQ030", "BPQ150", "BPQ080", "BPQ101D"):
        sources["BPQ_L"][column] = [1., 2., 9.]
    return sources


def synthetic_xpt() -> bytes:
    """Construct a tiny SAS v5 XPORT file with synthetic numeric BPXO records.

    This independent test writer uses fixed-width SAS headers/NAMESTR records
    and IBM base-16 floats. No participant data or downloaded file is embedded.
    """
    frame = synthetic_sources()["BPXO_L"]
    def record(value: str) -> bytes:
        return value.encode("ascii").ljust(80, b" ")
    def number(value: float) -> bytes:
        if np.isnan(value):
            return b"." + b"\x00" * 7
        if value == 0:
            return b"\x00" * 8
        exponent = 64
        fraction = abs(value)
        while fraction >= 1:
            fraction /= 16
            exponent += 1
        while fraction < 1 / 16:
            fraction *= 16
            exponent -= 1
        sign = 128 if value < 0 else 0
        return bytes([sign | exponent]) + int(fraction * (1 << 56)).to_bytes(7, "big")
    headers = [
        record("HEADER RECORD*******LIBRARY HEADER RECORD!!!!!!!000000000000000000000000000000  "),
        record("SAS     SAS     SASLIB   9.4     TEST".ljust(64) + "01JAN24:00:00:00"),
        record("01JAN24:00:00:00"),
        record("HEADER RECORD*******MEMBER  HEADER RECORD!!!!!!!000000000000000001600000000140  "),
        record("HEADER RECORD*******DSCRPTR HEADER RECORD!!!!!!!000000000000000000000000000000  "),
        record("SAS     SYNTHBP SASDATA  9.4     TEST".ljust(64) + "01JAN24:00:00:00"),
        record("01JAN24:00:00:00".ljust(32) + "SYNTHETIC UNIT TEST ONLY"),
        record("HEADER RECORD*******NAMESTR HEADER RECORD!!!!!!!000000" + f"{len(frame.columns):04d}" + "00000000000000000000"),
    ]
    fields = b"".join(struct.pack(
        ">hhhh8s40s8shhh2s8shhl52s", 1, 0, 8, index + 1,
        column.encode("ascii").ljust(8, b" "), b"Synthetic test value".ljust(40, b" "),
        b" " * 8, 0, 0, 0, b" " * 2, b" " * 8, 0, 0, index * 8, b" " * 52,
    ) for index, column in enumerate(frame.columns))
    fields += b" " * (-len(fields) % 80)
    values = b"".join(number(value) for row in frame.to_numpy() for value in row)
    values += b" " * (-len(values) % 80)
    return b"".join(headers) + fields + record("HEADER RECORD*******OBS     HEADER RECORD!!!!!!!000000000000000000000000000000  ") + values


@contextmanager
def http_response(payload: bytes, *, status: int = 200, length: int | None = None):
    """A deterministic synthetic HTTP body for offline download unit tests."""
    response = io.BytesIO(payload)
    response.status = status
    response.url = f"{CDC_BASE}/BPXO_L.xpt"
    response.headers = {"Content-Length": str(len(payload) if length is None else length), "Content-Type": "text/plain"}
    yield response


class XptAndSelectionTests(unittest.TestCase):
    def test_load_actual_synthetic_xpt_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic_unit_test.xpt"
            path.write_bytes(synthetic_xpt())
            actual = load_xpt(path, "BPXO_L")
            assert_frame_equal(actual, synthetic_sources()["BPXO_L"])

    def test_html_and_truncation_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.xpt"
            for content in (b"<html>CDC unavailable</html>".ljust(800, b" "), synthetic_xpt()[:-1]):
                with self.subTest(content=content[:20]):
                    path.write_bytes(content)
                    with self.assertRaises(NhanesDataError):
                        load_xpt(path, "BPXO_L")

    def test_sas_character_blanks_are_missing(self):
        frame = synthetic_sources()["BPXO_L"].assign(BPAOARM=["R", "", "  "])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.xpt"
            path.write_bytes(synthetic_xpt())
            with patch("src.data.nhanes_loader.pd.read_sas", return_value=frame):
                loaded = load_xpt(path, "BPXO_L")
            self.assertEqual(loaded.BPAOARM.iloc[0], "R")
            self.assertEqual(int(loaded.BPAOARM.isna().sum()), 2)

    def test_selection_order_and_source_preservation(self):
        for source, frame in synthetic_sources().items():
            frame["EXTRA"] = 123.
            selected = select_variables(frame, source)
            self.assertEqual(list(selected), list(SOURCE_COLUMNS[source]))
            self.assertIn("EXTRA", frame)
            assert_frame_equal(selected, frame[list(SOURCE_COLUMNS[source])])

    def test_missing_or_nonnumeric_variable_is_rejected(self):
        frame = synthetic_sources()["BPXO_L"]
        with self.assertRaisesRegex(NhanesDataError, "BPXOSY1"):
            select_variables(frame.drop(columns="BPXOSY1"), "BPXO_L")
        frame["BPXOSY1"] = "invalid"
        with self.assertRaisesRegex(NhanesDataError, "numeric"):
            select_variables(frame, "BPXO_L")

    def test_invalid_and_duplicate_identifiers_are_rejected(self):
        for ids in ([1., 1.], [1., np.nan], [1., np.inf], [1., -1.], [1., 1.5], ["1", "2"]):
            with self.subTest(ids=ids), self.assertRaises(NhanesDataError):
                validate_seqn(pd.DataFrame({"SEQN": ids}), "synthetic")


class MergeAndFeatureTests(unittest.TestCase):
    def test_left_merge_audit_and_original_columns(self):
        sources = synthetic_sources()
        sources["BPQ_L"].loc[2, "SEQN"] = 99.
        sources["BPXO_L"]["BPAOARM"] = ["R", "L", "R"]
        originals = copy.deepcopy(sources)
        merged, audit = merge_sources(sources)
        self.assertEqual(merged.SEQN.tolist(), [1., 2., 3.])
        self.assertTrue(pd.isna(merged.loc[2, "BPQ020"]))
        self.assertEqual(audit[-1]["left_unmatched"], 1)
        self.assertEqual(audit[-1]["right_not_in_bpxo"], 1)
        self.assertTrue(all(step["after_records"] == 3 for step in audit))
        self.assertEqual(merged.BPAOARM.tolist(), ["R", "L", "R"])
        for name in sources:
            assert_frame_equal(sources[name], originals[name])

    def test_duplicates_on_either_side_block_many_to_many(self):
        for name in SOURCE_COLUMNS:
            sources = synthetic_sources()
            sources[name] = pd.concat([sources[name], sources[name].iloc[[0]]], ignore_index=True)
            with self.subTest(source=name), self.assertRaisesRegex(NhanesDataError, "duplicate SEQN"):
                merge_sources(sources)

    def test_colliding_columns_are_rejected(self):
        sources = synthetic_sources()
        sources["BMX_L"]["RIDAGEYR"] = 22.
        with self.assertRaisesRegex(NhanesDataError, "conflicting"):
            merge_sources(sources)

    def test_means_require_two_valid_readings_independently(self):
        merged, _ = merge_sources(synthetic_sources())
        derived = add_derived_features(merged)
        self.assertEqual(derived.avg_systolic.tolist()[:2], [130., 130.])
        self.assertTrue(pd.isna(derived.avg_systolic.iloc[2]))
        self.assertEqual(derived.avg_diastolic.iloc[0], 80.)
        self.assertTrue(pd.isna(derived.avg_diastolic.iloc[1]))
        self.assertEqual(derived.avg_diastolic.iloc[2], 80.)
        self.assertEqual(derived.avg_pulse.iloc[0], 70.)
        self.assertEqual(derived.avg_pulse.iloc[1], 70.)
        self.assertTrue(pd.isna(derived.avg_pulse.iloc[2]))
        self.assertEqual(derived.bp_readings_count.tolist(), [3, 1, 0])
        self.assertEqual(derived.pulse_readings_count.tolist(), [3, 2, 1])
        assert_frame_equal(derived[list(merged.columns)], merged)

    def test_pulse_pressure_map_and_missingness(self):
        merged, _ = merge_sources(synthetic_sources())
        derived = add_derived_features(merged)
        self.assertEqual(derived.pulse_pressure.iloc[0], 50.)
        self.assertAlmostEqual(derived.mean_arterial_pressure.iloc[0], 290. / 3)
        self.assertTrue(derived.pulse_pressure.iloc[1:].isna().all())
        self.assertTrue(derived.mean_arterial_pressure.iloc[1:].isna().all())

    def test_disjoint_available_readings_and_all_missing(self):
        merged, _ = merge_sources(synthetic_sources())
        merged.loc[0, ["BPXOSY1", "BPXOSY2", "BPXOSY3"]] = [120., 140., np.nan]
        merged.loc[0, ["BPXODI1", "BPXODI2", "BPXODI3"]] = [np.nan, 70., 90.]
        for prefix in ("BPXOSY", "BPXODI", "BPXOPLS"):
            merged.loc[1, [f"{prefix}{i}" for i in (1, 2, 3)]] = np.nan
        derived = add_derived_features(merged)
        self.assertEqual(derived.avg_systolic.iloc[0], 130.)
        self.assertEqual(derived.avg_diastolic.iloc[0], 80.)
        self.assertEqual(derived.bp_readings_count.iloc[0], 1)
        self.assertTrue(derived.loc[1, ["avg_systolic", "avg_diastolic", "avg_pulse", "pulse_pressure", "mean_arterial_pressure"]].isna().all())
        self.assertEqual(derived.bp_readings_count.iloc[1], 0)
        self.assertEqual(derived.pulse_readings_count.iloc[1], 0)

    def test_invalid_readings_do_not_mutate_original_or_trim_outliers(self):
        merged, _ = merge_sources(synthetic_sources())
        merged.loc[0, ["BPXOSY1", "BPXOSY2", "BPXOSY3"]] = [np.inf, -1., 0.]
        merged.loc[1, ["BPXOSY1", "BPXOSY2", "BPXOSY3"]] = [230., 240., np.nan]
        merged.loc[2, ["BPXOPLS1", "BPXOPLS2", "BPXOPLS3"]] = [77., 99., 999.]
        derived = add_derived_features(merged)
        self.assertTrue(pd.isna(derived.avg_systolic.iloc[0]))
        self.assertEqual(derived.avg_systolic.iloc[1], 235.)
        self.assertAlmostEqual(derived.avg_pulse.iloc[2], 1175 / 3)
        assert_frame_equal(derived[list(merged.columns)], merged)

    def test_questionnaire_yes_no_unknown_missing(self):
        actual = recode_questionnaire(pd.Series([1., 2., 7., 9., np.nan]))
        assert_series_equal(actual, pd.Series([1., 0., np.nan, np.nan, np.nan]))
        with self.assertRaises(NhanesDataError):
            recode_questionnaire(pd.Series([3.]))

    def test_questionnaire_skips_never_become_no(self):
        merged, _ = merge_sources(synthetic_sources())
        merged.loc[0, "BPQ030"] = np.nan
        merged.loc[1, "BPQ150"] = 7.
        derived = add_derived_features(merged)
        self.assertTrue(pd.isna(derived.hypertension_told_twice.iloc[0]))
        self.assertTrue(pd.isna(derived.taking_bp_medication.iloc[1]))
        self.assertEqual(derived.hypertension_self_reported.iloc[0], 1.)

    def test_adult_boundary_missing_age_and_missing_measurements(self):
        frame = pd.DataFrame({"RIDAGEYR": [19., 20., 80., np.nan], "avg_systolic": [120., np.nan, 140., 120.]})
        adults = select_adults(frame)
        self.assertEqual(adults.index.tolist(), [1, 2])
        self.assertTrue(pd.isna(adults.avg_systolic.iloc[0]))

    def test_quality_report_handles_empty_adult_cohort(self):
        sources = synthetic_sources()
        merged, audit = merge_sources(sources)
        adults = add_derived_features(select_adults(merged.assign(RIDAGEYR=10.)[list(SELECTED_COLUMNS)]))
        report = make_quality_report(sources, merged, adults, audit, {"sources": {}}, "synthetic unit test", {})
        self.assertIn("unweighted", report.lower())
        self.assertIn("Adults (RIDAGEYR >= 20) | 0", report)


class DownloadTests(unittest.TestCase):
    def test_download_records_metadata_and_reuses_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("src.data.nhanes_loader.urlopen", return_value=http_response(synthetic_xpt())):
                first = download_source("BPXO_L", root)
            path = root / "raw" / "BPXO_L.xpt"
            initial_mtime = path.stat().st_mtime_ns
            self.assertEqual(first["records"], 3)
            self.assertEqual(first["http_status"], 200)
            self.assertEqual(first["sha256"], sha256_file(path))
            self.assertIsNotNone(first["downloaded_at_utc"])
            with patch("src.data.nhanes_loader.urlopen") as network:
                reused = download_source("BPXO_L", root)
                network.assert_not_called()
            self.assertEqual(reused["action"], "reused")
            self.assertEqual(initial_mtime, path.stat().st_mtime_ns)

    def test_force_explicitly_redownloads(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("src.data.nhanes_loader.urlopen", side_effect=lambda *a, **kw: http_response(synthetic_xpt())) as network:
                download_source("BPXO_L", root)
                result = download_source("BPXO_L", root, force=True)
                self.assertEqual(network.call_count, 2)
                self.assertEqual(result["action"], "downloaded")

    def test_failed_force_preserves_previous_file_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("src.data.nhanes_loader.urlopen", return_value=http_response(synthetic_xpt())):
                download_source("BPXO_L", root)
            path = root / "raw" / "BPXO_L.xpt"
            manifest_path = root / "metadata" / "source_manifest.json"
            previous = (path.read_bytes(), manifest_path.read_bytes())
            errors = [URLError("synthetic timeout"), HTTPError(f"{CDC_BASE}/BPXO_L.xpt", 503, "synthetic outage", {}, None)]
            for error in errors:
                with self.subTest(error=error), patch("src.data.nhanes_loader.urlopen", side_effect=error):
                    with self.assertRaises(NhanesDataError):
                        download_source("BPXO_L", root, force=True)
                self.assertEqual(previous, (path.read_bytes(), manifest_path.read_bytes()))

    def test_html_short_body_and_non_200_do_not_publish(self):
        cases = [
            {"payload": b"<html>error</html>".ljust(800, b" ")},
            {"payload": synthetic_xpt(), "length": len(synthetic_xpt()) + 80},
            {"payload": synthetic_xpt(), "status": 206},
        ]
        for case in cases:
            with self.subTest(case=list(case)), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with patch("src.data.nhanes_loader.urlopen", return_value=http_response(**case)):
                    with self.assertRaises(NhanesDataError):
                        download_source("BPXO_L", root)
                self.assertFalse((root / "raw" / "BPXO_L.xpt").exists())
                self.assertFalse(list((root / "raw").glob("*.part")))

    def test_checksum_mismatch_is_rejected_without_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("src.data.nhanes_loader.urlopen", return_value=http_response(synthetic_xpt())):
                download_source("BPXO_L", root)
            manifest_path = root / "metadata" / "source_manifest.json"
            manifest = read_manifest(manifest_path)
            manifest["sources"]["BPXO_L"]["sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with patch("src.data.nhanes_loader.urlopen") as network:
                with self.assertRaisesRegex(NhanesDataError, "checksum"):
                    download_source("BPXO_L", root)
                network.assert_not_called()

    def test_manual_registration_does_not_invent_download_time(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "raw").mkdir()
            path = root / "raw" / "BPXO_L.xpt"
            path.write_bytes(synthetic_xpt())
            with self.assertRaisesRegex(NhanesDataError, "unregistered"):
                download_source("BPXO_L", root)
            entry = download_source("BPXO_L", root, register_existing=True)
            self.assertEqual(entry["action"], "registered")
            self.assertIsNone(entry["downloaded_at_utc"])
            self.assertIsNotNone(entry["registered_at_utc"])

    def test_malformed_manifest_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            for text in ("{", "[]", '{"schema_version": 99}'):
                with self.subTest(text=text):
                    path.write_text(text, encoding="utf-8")
                    with self.assertRaises(NhanesDataError):
                        read_manifest(path)


@unittest.skipUnless(all((PROJECT_ROOT / "data" / "raw" / f"{source}.xpt").exists() for source in SOURCE_COLUMNS), "Download the real CDC files to run local integration checks.")
class RealCdcIntegrationTests(unittest.TestCase):
    def test_real_xpt_integrity_selection_and_original_values(self):
        manifest = read_manifest(PROJECT_ROOT / "data" / "metadata" / "source_manifest.json")
        sources = {}
        for source in SOURCE_COLUMNS:
            path = PROJECT_ROOT / "data" / "raw" / f"{source}.xpt"
            verify_manifest_entry(path, source, manifest["sources"][source])
            frame = sources[source] = load_xpt(path, source)
            self.assertEqual(len(frame), manifest["sources"][source]["records"])
            self.assertTrue(frame.SEQN.is_unique)
            self.assertEqual(list(select_variables(frame, source)), list(SOURCE_COLUMNS[source]))
        merged, audit = merge_sources(sources)
        self.assertEqual(len(merged), len(sources["BPXO_L"]))
        self.assertEqual(len(merged.columns), sum(len(frame.columns) for frame in sources.values()) - 3)
        for source, frame in sources.items():
            expected = frame.set_index("SEQN").reindex(merged.SEQN)
            actual = merged.set_index("SEQN")[list(expected.columns)]
            assert_frame_equal(actual, expected, check_dtype=False)
        adults = add_derived_features(select_adults(merged[list(SELECTED_COLUMNS)]))
        self.assertTrue(adults.RIDAGEYR.ge(20).all())
        self.assertEqual(list(adults.columns), [*SELECTED_COLUMNS, *DERIVED_COLUMNS])
        for step in audit:
            self.assertEqual(step["matched"] + step["left_unmatched"], len(merged))


if __name__ == "__main__":
    unittest.main()
