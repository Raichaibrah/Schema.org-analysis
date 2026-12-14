"""Teste l'extraction, les caches, les fusions et les analyses de la pipeline."""

import csv
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import download
import extraction_utils
import launch_pipeline
from csv_storage import csv_names, open_csv, require_csv
from independent_file_extraction import (
    cached_file_part,
    extract_file,
    extract_file_parts,
    is_extraction_done,
    main as independent_main,
)
from aggregate_nested_types import aggregate_nested_types
from merge_file_extractions import NESTED_COLUMNS, canonical_type_filename, merge_files, split_legacy_file, type_filename
from nested_completeness import write_latex_top


class PipelineConfigurationTests(unittest.TestCase):
    def test_country_place_and_language_are_added_to_existing_heavy_batches(self):
        from config import HEAVY_CLASSES, WDC_CLASSES, WDC_CLASSES_BATCHES

        self.assertEqual(HEAVY_CLASSES, [
            "Answer", "CreativeWork", "Event", "FAQPage", "GeoCoordinates",
            "LocalBusiness", "Organization", "Person", "Product", "Question",
            "SearchAction", "Country", "Place", "Language",
        ])
        self.assertTrue(all(
            batch == [class_name]
            for class_name in HEAVY_CLASSES
            for batch in WDC_CLASSES_BATCHES
            if class_name in batch
        ))
        self.assertEqual(
            sorted(class_name for batch in WDC_CLASSES_BATCHES for class_name in batch),
            sorted(WDC_CLASSES),
        )
        self.assertEqual(
            sum(len(batch) for batch in WDC_CLASSES_BATCHES),
            len(WDC_CLASSES),
        )

    def test_strict_class_file_lookup_reports_missing_parts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data_dir = root / "Person"
            data_dir.mkdir()
            lookup_path = data_dir / "Person_lookup.csv"
            pd.DataFrame({
                "file_lookup": ["part_0.gz", "part_1.gz"],
            }).to_csv(lookup_path, index=False)
            (data_dir / "part_0.gz").touch()
            config = {
                "data_dir": str(data_dir),
                "lookup_path": str(lookup_path),
            }

            with patch.dict(extraction_utils.CLASSES, {"Person": config}):
                with self.assertRaisesRegex(
                    FileNotFoundError, "part_1.gz"
                ):
                    extraction_utils.get_class_files("Person", require_all=True)

    def test_download_parts_retries_and_reports_failures_after_all_parts(self):
        config = {
            "data_dir": "unused",
            "wdc_url": "https://example.test/Person/",
        }
        with (
            patch("download.get_class_config", return_value=config),
            patch(
                "download.get_class_files",
                return_value=["part_0.gz", "part_1.gz"],
            ),
            patch(
                "download.download_file",
                side_effect=[
                    OSError("persistent failure"),
                    OSError("persistent failure"),
                    OSError("persistent failure"),
                    OSError("persistent failure"),
                    OSError("persistent failure"),
                    OSError("persistent failure"),
                ],
            ) as download_file,
            patch("download.time.sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "part_0.gz"):
                download.download_parts("Person")

        self.assertEqual(download_file.call_count, 6)
        self.assertEqual(
            download_file.call_args_list[-1].args[0],
            "https://example.test/Person/part_1.gz",
        )

    def test_only_known_person_parts_with_three_invalid_downloads_are_skipped(self):
        config = {"data_dir": "unused", "wdc_url": "https://example.test/"}
        with (
            patch("download.get_class_config", return_value=config),
            patch("download.get_class_files", return_value=["part_1950.gz", "part_1951.gz"]),
            patch("download.download_file", side_effect=download.InvalidDownloadedFile("invalid")) as fetch,
            patch("download.time.sleep"),
        ):
            self.assertEqual(download.download_parts("Person"), ["part_1950.gz", "part_1951.gz"])
            self.assertEqual(fetch.call_count, 6)
            with self.assertRaises(RuntimeError):
                download.download_parts("Airport")

    def test_known_person_part_network_failure_is_not_skipped(self):
        config = {"data_dir": "unused", "wdc_url": "https://example.test/"}
        with (
            patch("download.get_class_config", return_value=config),
            patch("download.get_class_files", return_value=["part_1950.gz"]),
            patch("download.download_file", side_effect=OSError("network or disk failure")),
            patch("download.time.sleep"),
        ):
            with self.assertRaises(RuntimeError):
                download.download_parts("Person")

    def test_person_partial_download_is_recorded_and_extracts_only_valid_parts(self):
        from config import CLASSES

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lookup = root / "Person_lookup.csv"
            lookup.write_text(
                "file_lookup\npart_0.gz\npart_1950.gz\npart_1951.gz\n",
                encoding="utf-8",
            )
            (root / "Person_domain_stats.csv").write_text("domain\nexample.org\n", encoding="utf-8")
            with gzip.open(root / "part_0.gz", "wt", encoding="utf-8") as stream:
                stream.write(
                    "<p> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> "
                    "<http://schema.org/Person> <https://example.org/> .\n"
                )
            output = root / "results"
            config = {
                **CLASSES["Person"], "data_dir": str(root), "lookup_path": str(lookup),
                "results_dir": str(output), "wdc_url": "https://example.test/",
            }

            def fake_download(url, path):
                if Path(path).name in {"part_1950.gz", "part_1951.gz"}:
                    raise download.InvalidDownloadedFile("invalid gzip")

            with (
                patch.dict(CLASSES, {"Person": config}),
                patch("download.download_file", side_effect=fake_download),
                patch("download.time.sleep"),
                patch("sys.argv", ["independent_file_extraction.py", "--class-name", "Person"]),
            ):
                download.download_class("Person")
                skipped = ["part_1950.gz", "part_1951.gz"]
                self.assertEqual(download.validated_skipped_parts("Person"), skipped)
                independent_main()
                marker = json.loads((output / ".independent_extraction_done.json").read_text(encoding="utf-8"))
                self.assertEqual(marker["skipped_parts"], skipped)
                self.assertEqual(marker["source_files"], 1)
                self.assertTrue(is_extraction_done("Person"))
                (root / "part_0.gz").unlink()
                with self.assertRaises(RuntimeError):
                    download.validated_skipped_parts("Person")
                self.assertFalse(is_extraction_done("Person"))
                with self.assertRaises(FileNotFoundError):
                    extraction_utils.get_class_files(
                        "Person", require_all=True, excluded_parts=skipped
                    )

    def test_failed_download_skips_extraction_for_pending_classes(self):
        with (
            patch("config.WDC_CLASSES_BATCHES", [["Person"]]),
            patch("config.HEAVY_CLASSES", ["Person"]),
            patch("launch_pipeline.load_config", return_value={
                "parallel": True,
                "workers": 4,
                "max_retries": 1,
            }),
            patch("independent_file_extraction.is_extraction_done", return_value=False),
            patch("launch_pipeline.run_step", side_effect=[True, False, True]),
            patch("launch_pipeline.run_extraction_parallel") as run_extraction,
            patch("launch_pipeline.clean_data_directory_intermediates"),
        ):
            self.assertFalse(launch_pipeline.main())

        run_extraction.assert_not_called()


class TwoPassExperimentTests(unittest.TestCase):
    @staticmethod
    def read_type_rows(directory):
        rows = []
        for name in csv_names(directory):
            with open_csv(directory / name, encoding="utf-8") as stream:
                rows.extend(csv.DictReader(stream))
        return rows

    def test_merge_accepts_mixed_legacy_and_compressed_parts(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            parts = []
            for index in range(2):
                source = root / f"source{index}.gz"
                with gzip.open(source, "wt", encoding="utf-8") as stream:
                    stream.write(
                        f'<a{index}> {rdf} <http://schema.org/Airport> <https://example.org/> .\n'
                        f'<a{index}> <http://schema.org/name> "x" <https://example.org/> .\n'
                    )
                part = root / f"part{index}"
                extract_file(source, part, "Airport")
                parts.append(part)
            for path in parts[0].rglob("*.csv.gz"):
                with gzip.open(path, "rb") as stream:
                    path.with_suffix("").write_bytes(stream.read())
                path.unlink()
            combined = root / "combined"
            merge_files(parts, combined)
            with open_csv(combined / "csets.csv") as stream:
                self.assertEqual(list(csv.DictReader(stream)), [{"C-Set": "name", "Count": "2"}])
            self.assertTrue((combined / "csets.csv.gz").is_file())
            aggregate_nested_types([("Airport", combined / "nested_by_type")], root / "aggregate")

    def test_csv_variants_are_not_silently_mixed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "data.csv"
            path.write_text("a\n1\n", encoding="utf-8")
            with open_csv(path, "w") as stream:
                stream.write("a\n2\n")
            with self.assertRaisesRegex(ValueError, "concurrentes"):
                require_csv(path)

    def test_csv_gzip_preserves_content_and_reduces_repetitive_data(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "data.csv"
            content = "subject,property\n" + "example.org,name\n" * 10000
            with open_csv(path, "w", encoding="utf-8") as stream:
                stream.write(content)
            physical = require_csv(path)
            self.assertEqual(physical.name, "data.csv.gz")
            self.assertLess(physical.stat().st_size, len(content.encode("utf-8")) // 4)
            with open_csv(path, encoding="utf-8") as stream:
                self.assertEqual(stream.read(), content)

    def test_completed_legacy_file_cache_is_reused(self):
        from independent_file_extraction import file_cache_inventory

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "part.gz"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(
                    "<a> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> "
                    "<http://schema.org/Airport> <https://example.org/> .\n"
                )
            cache = root / "cache"
            part = cached_file_part(cache, source, "Airport")
            for path in part.rglob("*.csv.gz"):
                with gzip.open(path, "rb") as stream:
                    path.with_suffix("").write_bytes(stream.read())
                path.unlink()
            marker = part / ".file_extraction_done.json"
            info = json.loads(marker.read_text(encoding="utf-8"))
            info["outputs"] = file_cache_inventory(part)
            marker.write_text(json.dumps(info), encoding="utf-8")
            with patch("independent_file_extraction.extract_file") as extractor:
                self.assertEqual(cached_file_part(cache, source, "Airport"), part)
                extractor.assert_not_called()

    def test_legacy_long_filename_is_canonicalized(self):
        import hashlib

        name = "x" * 233
        old_name = f"type-{name}-{hashlib.sha256(name.encode()).hexdigest()[:10]}.csv"
        self.assertGreater(len(old_name.encode()), 252)
        self.assertEqual(canonical_type_filename(old_name), type_filename(name))

    def test_primary_metrics_are_identical_with_legacy_csv(self):
        import aqs
        import metrics
        from config import CLASSES

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "part.gz"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(
                    "<a> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> "
                    "<http://schema.org/Airport> <https://example.org/> .\n"
                    '<a> <http://schema.org/name> "Airport" <https://example.org/> .\n'
                )
            result = root / "result"
            extract_file(source, result, "Airport")
            config = {**CLASSES["Airport"], "results_dir": str(result)}
            completeness = pd.DataFrame([{
                "Descendant classes considered": "Airport",
                "Property": "http://schema.org/name",
                "Entities": 1,
                "Proportion": 1.0,
            }])
            with patch.dict(CLASSES, {"Airport": config}):
                compressed_metrics = metrics.compute_metrics("Airport", 1)
                compressed_aqs = aqs.compute_class_aqs("Airport", completeness)
                for name in ("csets.csv.gz", "property_occurrences.csv.gz"):
                    path = result / name
                    with gzip.open(path, "rb") as stream:
                        path.with_suffix("").write_bytes(stream.read())
                    path.unlink()
                plain_metrics = metrics.compute_metrics("Airport", 1)
                plain_aqs = aqs.compute_class_aqs("Airport", completeness)
            pd.testing.assert_frame_equal(compressed_metrics, plain_metrics)
            self.assertEqual(compressed_aqs, plain_aqs)

    def test_completeness_latex_reports_use_distinct_files_and_labels(self):
        frame = pd.DataFrame([{
            "Proportion": 1.0,
            "Source class": "Place",
            "Descendant classes considered": "City",
            "Property": "http://schema.org/name",
            "Entities": 1,
            "Entities with property": 1,
            "Proportion (%)": 100.0,
        }])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_latex_top(frame, root)
            write_latex_top(
                frame,
                root,
                output_filename="top20_nested_type_completeness.tex",
                caption="Complétude des types imbriqués",
                label="tab:top20-nested-type-completeness",
            )
            parent_report = (root / "top20_nested_completeness.tex").read_text(
                encoding="utf-8"
            )
            nested_report = (
                root / "top20_nested_type_completeness.tex"
            ).read_text(encoding="utf-8")
            self.assertIn(r"\label{tab:top20-nested-completeness}", parent_report)
            self.assertIn(
                r"\label{tab:top20-nested-type-completeness}", nested_report
            )

    def test_independent_command_combines_results_after_all_files(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "input.gz"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(f'<a> {rdf} <https://schema.org/Airport> <https://example.org/> .\n')
            output = root / "output"
            with patch("sys.argv", [
                "independent_file_extraction.py", "--class-name", "Airport",
                "--output", str(output), str(source),
            ]):
                independent_main()
            with open_csv(output / "csets.csv") as stream:
                self.assertEqual(list(csv.DictReader(stream)), [{"C-Set": "", "Count": "1"}])
            self.assertTrue((output / "nested_by_type" / "manifest.json").is_file())

    def test_parallel_heavy_files_match_sequential_merge(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = [root / f"part_{index}.gz" for index in range(13)]
            for index, source in enumerate(files):
                with gzip.open(source, "wt", encoding="utf-8") as stream:
                    stream.write(
                        f'<event{index}> {rdf} <http://schema.org/Answer> <https://example.org/> .\n'
                        f'_:b {rdf} <https://schema.org/Airline> <https://example.org/> .\n'
                        f'_:b <http://schema.org/name> "Name{index}" <https://example.org/> .\n'
                    )
            sequential = [
                cached_file_part(root / "sequential-cache", path, "Answer")
                for path in files
            ]
            with patch(
                "independent_file_extraction.ProcessPoolExecutor",
                wraps=ProcessPoolExecutor,
            ) as executor:
                parallel = extract_file_parts(root / "parallel-cache", files, "Answer")
                executor.assert_called_once_with(max_workers=12)
            merge_files(sequential, root / "sequential")
            merge_files(parallel, root / "parallel")
            expected = root / "sequential"
            actual = root / "parallel"
            expected_files = sorted(p.relative_to(expected) for p in expected.rglob("*") if p.is_file())
            actual_files = sorted(p.relative_to(actual) for p in actual.rglob("*") if p.is_file())
            self.assertEqual(expected_files, actual_files)
            for relative_path in expected_files:
                if relative_path.suffix == ".gz":
                    with gzip.open(expected / relative_path, "rb") as left, gzip.open(actual / relative_path, "rb") as right:
                        self.assertEqual(left.read(), right.read(), str(relative_path))
                else:
                    self.assertEqual((expected / relative_path).read_bytes(), (actual / relative_path).read_bytes(), str(relative_path))
            rows = self.read_type_rows(actual / "nested_by_type")
            self.assertEqual(
                {row["blank_scope"] for row in rows if row["subject"] == "_:b"},
                {f"part_{index:04d}" for index in range(len(files))},
            )

    def test_parallel_failure_preserves_completed_cache_for_retry(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            good = root / "good.gz"
            bad = root / "bad.gz"
            with gzip.open(good, "wt", encoding="utf-8") as stream:
                stream.write(f'<event> {rdf} <http://schema.org/Answer> <https://example.org/> .\n')
            bad.write_bytes(b"not gzip")
            cache = root / "cache"
            part = cached_file_part(cache, good, "Answer")
            marker = part / ".file_extraction_done.json"
            before = marker.stat().st_mtime_ns
            with self.assertRaises(gzip.BadGzipFile):
                extract_file_parts(cache, [good, bad], "Answer")
            self.assertTrue(marker.is_file())
            with gzip.open(bad, "wt", encoding="utf-8") as stream:
                stream.write(f'<event2> {rdf} <http://schema.org/Answer> <https://example.org/> .\n')
            parts = extract_file_parts(cache, [good, bad], "Answer")
            self.assertEqual(parts[0], part)
            self.assertEqual(marker.stat().st_mtime_ns, before)
            merge_files(parts, root / "combined")
            with open_csv(root / "combined" / "csets.csv") as stream:
                self.assertEqual(list(csv.DictReader(stream)), [{"C-Set": "", "Count": "2"}])

    def test_heavy_class_command_publishes_only_after_parallel_success(self):
        from config import CLASSES

        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = [root / "good.gz", root / "bad.gz"]
            with gzip.open(files[0], "wt", encoding="utf-8") as stream:
                stream.write(f'<event> {rdf} <http://schema.org/Event> <https://example.org/> .\n')
            files[1].write_bytes(b"not gzip")
            lookup = root / "Event_lookup.csv"
            lookup.write_text("file_lookup\n", encoding="utf-8")
            output = root / "results"
            config = {
                **CLASSES["Event"],
                "results_dir": str(output),
                "lookup_path": str(lookup),
            }
            with patch.dict(CLASSES, {"Event": config}), patch(
                "independent_file_extraction.get_class_files",
                return_value=[str(path) for path in files],
            ), patch("sys.argv", [
                "independent_file_extraction.py", "--class-name", "Event", "--purge",
            ]), patch("independent_file_extraction.purge_class_inputs") as purge:
                with self.assertRaises(gzip.BadGzipFile):
                    independent_main()
                self.assertFalse((output / ".independent_extraction_done.json").exists())
                purge.assert_not_called()
                self.assertTrue(list((output / ".independent-file-cache-v1").glob("*/.file_extraction_done.json")))
                with gzip.open(files[1], "wt", encoding="utf-8") as stream:
                    stream.write(f'<event2> {rdf} <http://schema.org/Event> <https://example.org/> .\n')
                independent_main()
                self.assertTrue(is_extraction_done("Event"))
                self.assertFalse((output / ".independent-file-cache-v1").exists())
                purge.assert_called_once_with("Event")

    def test_light_classes_remain_sequential(self):
        files = [Path("part_0.gz"), Path("part_1.gz")]
        for class_name in ("Airport",):
            with self.subTest(class_name=class_name), patch(
                "independent_file_extraction.cached_file_part", side_effect=files
            ) as cached, patch(
                "independent_file_extraction.ProcessPoolExecutor",
                side_effect=AssertionError("unexpected parallel execution"),
            ):
                self.assertEqual(extract_file_parts(Path("cache"), files, class_name), files)
                self.assertEqual(cached.call_count, 2)

    def test_interrupted_class_reuses_completed_file_and_merges_in_source_order(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = [root / "part_0.gz", root / "part_1.gz"]
            for index, source in enumerate(files):
                with gzip.open(source, "wt", encoding="utf-8") as stream:
                    stream.write(
                        f'<airport{index}> {rdf} <http://schema.org/Airport> '
                        '<https://example.org/> .\n'
                        f'_:b {rdf} <http://schema.org/Airline> <https://example.org/> .\n'
                        f'_:b <http://schema.org/name> "Name" <https://example.org/> .\n'
                    )
            output = root / "results"
            args = [
                "independent_file_extraction.py", "--class-name", "Airport",
                "--output", str(output), *(str(path) for path in files),
            ]
            calls = []

            def interrupt_second(path, part, class_name):
                calls.append(path.name)
                if path == files[1]:
                    raise RuntimeError("simulated interruption")
                extract_file(path, part, class_name)

            with patch("sys.argv", args), patch(
                "independent_file_extraction.extract_file",
                side_effect=interrupt_second,
            ):
                with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                    independent_main()
            self.assertEqual(calls, ["part_0.gz", "part_1.gz"])
            cache = output / ".independent-file-cache-v1"
            self.assertEqual(len(list(cache.glob("*/.file_extraction_done.json"))), 1)

            with patch("sys.argv", args), patch(
                "independent_file_extraction.extract_file", wraps=extract_file,
            ) as extractor:
                independent_main()
            self.assertEqual([call.args[0].name for call in extractor.call_args_list], ["part_1.gz"])
            self.assertFalse(cache.exists())
            with open_csv(output / "csets.csv") as stream:
                self.assertEqual(list(csv.DictReader(stream)), [{"C-Set": "", "Count": "2"}])
            rows = self.read_type_rows(output / "nested_by_type")
            blanks = [row for row in rows if row["subject"] == "_:b"]
            self.assertEqual({row["blank_scope"] for row in blanks}, {"part_0000", "part_0001"})

    def test_file_cache_invalidates_missing_outputs_and_changed_inputs(self):
        from independent_file_extraction import cached_file_part

        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "part.gz"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(f'<a> {rdf} <http://schema.org/Airport> <https://example.org/> .\n')
            cache = root / "cache"
            part = cached_file_part(cache, source, "Airport")
            require_csv(part / "csets.csv").unlink()
            with patch(
                "independent_file_extraction.extract_file", wraps=extract_file,
            ) as extractor:
                cached_file_part(cache, source, "Airport")
                self.assertEqual(extractor.call_count, 1)
                with gzip.open(source, "at", encoding="utf-8") as stream:
                    stream.write(f'<b> {rdf} <http://schema.org/Airport> <https://example.org/> .\n')
                new_part = cached_file_part(cache, source, "Airport")
                self.assertEqual(extractor.call_count, 2)
                self.assertNotEqual(part, new_part)
                cached_file_part(cache, source, "Airport", force=True)
                self.assertEqual(extractor.call_count, 3)

    def test_file_cache_survives_merge_failure(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "part.gz"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(f'<a> {rdf} <http://schema.org/Airport> <https://example.org/> .\n')
            output = root / "results"
            args = [
                "independent_file_extraction.py", "--class-name", "Airport",
                "--output", str(output), str(source),
            ]
            with patch("sys.argv", args), patch(
                "independent_file_extraction.merge_files",
                side_effect=RuntimeError("simulated merge failure"),
            ):
                with self.assertRaisesRegex(RuntimeError, "simulated merge failure"):
                    independent_main()
            self.assertTrue(list((output / ".independent-file-cache-v1").glob("*/.file_extraction_done.json")))
            with patch("sys.argv", args), patch(
                "independent_file_extraction.extract_file",
                side_effect=AssertionError("completed file must not be re-extracted"),
            ):
                independent_main()
            self.assertFalse((output / ".independent-file-cache-v1").exists())

    def test_configured_extraction_outputs_cache_marker_and_reuses_it(self):
        from config import CLASSES

        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "part.gz"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(
                    f'<airport> {rdf} <http://schema.org/Airport> '
                    '<https://example.org/> .\n'
                )
            lookup = root / "Airport_lookup.csv"
            lookup.write_text("file_lookup\npart.gz\n", encoding="utf-8")
            output = root / "results"
            config = {
                **CLASSES["Airport"],
                "results_dir": str(output),
                "lookup_path": str(lookup),
            }
            with patch.dict(CLASSES, {"Airport": config}), patch(
                "independent_file_extraction.get_class_files",
                return_value=[str(source)],
            ), patch("sys.argv", [
                "independent_file_extraction.py",
                "--class-name", "Airport",
                "--purge",
            ]), patch("independent_file_extraction.purge_class_inputs"):
                independent_main()
                self.assertTrue(is_extraction_done("Airport"))
                with patch(
                    "independent_file_extraction.extract_file",
                    side_effect=AssertionError("cache should skip extraction"),
                ):
                    independent_main()

    def test_purged_cache_is_checked_before_reading_deleted_inputs(self):
        from config import CLASSES

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "results"
            nested = output / "nested_by_type"
            nested.mkdir(parents=True)
            for name in ("csets.csv", "property_occurrences.csv"):
                (output / name).write_text("", encoding="utf-8")
            (nested / "manifest.json").write_text("{}", encoding="utf-8")
            (output / ".independent_extraction_done.json").write_text(
                '{"version": "1", "purged": true}', encoding="utf-8"
            )
            config = {
                **CLASSES["Airport"],
                "results_dir": str(output),
                "lookup_path": str(root / "deleted_lookup.csv"),
            }
            with patch.dict(CLASSES, {"Airport": config}), patch(
                "independent_file_extraction.get_class_files",
                side_effect=AssertionError("purged inputs must not be read"),
            ), patch("sys.argv", [
                "independent_file_extraction.py", "--class-name", "Airport",
            ]):
                independent_main()

    def test_large_csv_fields_survive_split_merge_and_aggregation(self):
        long_subject = "https://example.org/" + "x" * 200_000
        row = {
            "subject": long_subject,
            "blank_scope": "",
            "primary_class": "Airport",
            "extracted_type": "Airline",
            "property": "name",
            "domain": "example.org",
        }
        previous_limit = csv.field_size_limit()
        self.addCleanup(csv.field_size_limit, previous_limit)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "legacy.csv"
            with source.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=NESTED_COLUMNS)
                writer.writeheader()
                writer.writerow(row)
            part = root / "part"
            part.mkdir()
            (part / "csets.csv").write_text("C-Set,Count\n,0\n", encoding="utf-8")
            (part / "property_occurrences.csv").write_text(
                "Entities,Property,Occurrences\n", encoding="utf-8"
            )
            csv.field_size_limit(131072)
            split_legacy_file(source, part / "nested_by_type")
            csv.field_size_limit(131072)
            merge_files([part], root / "merged")
            csv.field_size_limit(131072)
            aggregate_nested_types(
                [("Airport", root / "merged" / "nested_by_type")],
                root / "aggregate",
            )
            presence = root / "aggregate" / type_filename("Airline")[:-4] / "presence.csv"
            with open_csv(presence, encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["subject"], long_subject)
            self.assertEqual(rows[0]["property"], "name")

    def test_long_type_names_extract_merge_and_aggregate(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        names = ["Long" + "x" * 400, "Long" + "x" * 399 + "y", "é" * 180]
        self.assertEqual(type_filename("Airline"), "type-Airline-efcedfffa5.csv")
        self.assertEqual(len({type_filename(name) for name in names}), len(names))
        self.assertTrue(all(len(type_filename(name).encode("utf-8")) <= 255 for name in names))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "part.gz"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(f'<airport> {rdf} <http://schema.org/Airport> <https://example.org/> .\n')
                for index, name in enumerate(names):
                    stream.write(
                        f'<s{index}> {rdf} <http://schema.org/{name}> '
                        '<https://example.org/> .\n'
                        f'<s{index}> <https://schema.org/name> "Name" '
                        '<https://example.org/> .\n'
                    )
            part = root / "part"
            extract_file(source, part, "Airport")
            combined = root / "combined"
            merge_files([part], combined)
            aggregate = root / "aggregate"
            aggregate_nested_types([("Airport", combined / "nested_by_type")], aggregate)
            for name in names:
                self.assertTrue(require_csv(combined / "nested_by_type" / type_filename(name)).is_file())
                self.assertTrue(require_csv(aggregate / type_filename(name)[:-4] / "csets.csv").is_file())

    def test_merge_independent_files_sums_counts_and_scopes_blank_nodes(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        schema = "http://schema.org/"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            parts = []
            for index in range(2):
                source = root / f"source_{index}.gz"
                with gzip.open(source, "wt", encoding="utf-8") as stream:
                    stream.write(
                        f'<airport{index}> {rdf} <{schema}Airport> <https://example.org/> .\n'
                        f'<airport{index}> <{schema}name> "Name" <https://example.org/> .\n'
                        f'_:b {rdf} <{schema}Airline> <https://example.org/> .\n'
                        f'_:b <{schema}name> "Name" <https://example.org/> .\n'
                    )
                part = root / f"part_{index}"
                extract_file(source, part, "Airport")
                parts.append(part)
            combined = root / "combined"
            merge_files(parts, combined)
            with open_csv(combined / "csets.csv") as stream:
                self.assertEqual(list(csv.DictReader(stream)), [{"C-Set": "name", "Count": "2"}])
            with open_csv(combined / "property_occurrences.csv") as stream:
                self.assertEqual(list(csv.DictReader(stream)), [
                    {"Entities": "2", "Property": "name", "Occurrences": "2"}
                ])
            blanks = [
                row for row in self.read_type_rows(combined / "nested_by_type")
                if row["subject"] == "_:b"
            ]
            self.assertEqual({row["blank_scope"] for row in blanks}, {"part_0000", "part_0001"})
            self.assertTrue(
                require_csv(combined / "nested_by_type" / type_filename("Airline")).is_file()
            )
            self.assertTrue((combined / "nested_by_type" / "manifest.json").is_file())
            with self.assertRaises(FileExistsError):
                merge_files(parts, combined)

    def test_merge_rejects_missing_part_without_publishing_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            part = root / "part"
            part.mkdir()
            with self.assertRaises(FileNotFoundError):
                merge_files([part], root / "combined")
            self.assertFalse((root / "combined").exists())

    def test_legacy_long_csv_splits_to_one_file_per_type(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "nested_presence.csv"
            rows = [
                ["s1", "", "Hospital", "Airline", "name", "a.example"],
                ["s2", "", "Hospital", "Person", "email", "b.example"],
                ["s3", "", "Hospital", "Airline", "url", "c.example"],
                ["s4", "", "Hospital", "", "name", "d.example"],
            ]
            with source.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow([
                    "subject", "blank_scope", "primary_class", "extracted_type",
                    "property", "domain",
                ])
                writer.writerows(rows)
            output = root / "nested_by_type"
            split_legacy_file(source, output)
            airline_file = output / type_filename("Airline")
            with open_csv(airline_file, encoding="utf-8") as stream:
                airline = list(csv.DictReader(stream))
            self.assertEqual([row["property"] for row in airline], ["name", "url"])
            self.assertTrue(require_csv(output / type_filename("Person")).is_file())
            self.assertTrue(require_csv(output / "__unknown_type__.csv").is_file())
            with self.assertRaises(FileExistsError):
                split_legacy_file(source, output)

    def test_independent_files_do_not_associate_across_files(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        schema = "http://schema.org/"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = [root / "part_0.gz", root / "part_1.gz"]
            lines = [
                f'<airline> {rdf} <{schema}Airline> <https://first.example/> .\n'
                f'<airport> {rdf} <{schema}Airport> <https://first.example/> .\n'
                f'<airline> <{schema}name> "Name" <https://first.example/> .\n',
                f'<airline> <{schema}url> "url" <https://second.example/> .\n',
            ]
            for path, content in zip(files, lines):
                with gzip.open(path, "wt", encoding="utf-8") as f:
                    f.write(content)
            for index, file in enumerate(files):
                extract_file(file, root / f"output_{index}", "Airport")
            first = self.read_type_rows(root / "output_0" / "nested_by_type")
            second = self.read_type_rows(root / "output_1" / "nested_by_type")
            self.assertEqual(
                [row["property"] for row in first if row["property"]], ["name"]
            )
            self.assertEqual(second, [])
            self.assertFalse(list((root / "output_0").glob("wdc-file-state-*")))
            self.assertFalse(list((root / "output_1").glob("wdc-file-state-*")))

    def test_missing_nested_type_is_isolated_in_unknown_type_file(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "part.gz"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(
                    f'<hospital> {rdf} <http://schema.org/Hospital> <https://example.org/> .\n'
                    f'<hospital> {rdf} <http://schema.org/> <https://example.org/> .\n'
                    '<hospital> <http://schema.org/name> "Hospital" <https://example.org/> .\n'
                )
            output = root / "output"
            extract_file(source, output, "Hospital")
            unknown_file = output / "nested_by_type" / "__unknown_type__.csv"
            with open_csv(unknown_file, encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["extracted_type"], "")

    def test_independent_export_preserves_wide_types_and_empty_csets(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        schema = "http://schema.org/"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "part.gz"
            lines = [
                f'<airport> {rdf} <{schema}Airport> <https://example.org/> .',
                f'<empty> {rdf} <https://schema.org/Airport> <https://example.org/> .',
                f'<airline> {rdf} <{schema}Airline> <https://example.org/> .',
                f'_:b {rdf} <{schema}Airline> <https://example.org/> .',
                f'<hotel> {rdf} <{schema}hotel> <https://example.org/> .',
                f'<airport> <https://schema.org/name> "Airport" <https://example.org/> .',
            ]
            lines.extend(
                f'<airline> <{schema}prop{i}> "x" <https://example.org/> .'
                for i in range(2005)
            )
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write("\n".join(lines) + "\n")

            output = root / "output"
            extract_file(source, output, "Airport")
            rows = self.read_type_rows(output / "nested_by_type")
            airline = [row for row in rows if row["extracted_type"] == "Airline"]
            self.assertEqual(len(airline), 2006)
            self.assertEqual(
                {row["subject"] for row in airline}, {"<airline>", "_:b"}
            )
            self.assertEqual(len([row for row in airline if not row["property"]]), 1)
            self.assertFalse(any(row["extracted_type"] == "hotel" for row in rows))
            with open_csv(output / "csets.csv") as stream:
                csets = {row["C-Set"]: int(row["Count"]) for row in csv.DictReader(stream)}
            self.assertEqual(csets, {"name": 1, "": 1})

    def test_nested_metrics_aggregate_by_type_and_deduplicate_uri_subjects(self):
        rdf = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        schema = "http://schema.org/"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sources = []
            inputs = {
                "Airport": (
                    f'<airport> {rdf} <{schema}Airport> <https://airport.example/> .\n'
                    f'<shared> {rdf} <{schema}Airline> <https://airport.example/> .\n'
                    f'<shared> <{schema}name> "Name" <https://airport.example/> .\n'
                    f'_:b {rdf} <{schema}Airline> <https://airport.example/> .\n'
                ),
                "Hotel": (
                    f'<hotel> {rdf} <{schema}Hotel> <https://hotel.example/> .\n'
                    f'<shared> {rdf} <{schema}Airline> <https://hotel.example/> .\n'
                    f'<shared> <{schema}url> "url" <https://hotel.example/> .\n'
                    f'_:b {rdf} <{schema}Airline> <https://hotel.example/> .\n'
                    f'_:b <{schema}telephone> "phone" <https://hotel.example/> .\n'
                ),
            }
            for class_name, content in inputs.items():
                source_file = root / f"{class_name}.gz"
                with gzip.open(source_file, "wt", encoding="utf-8") as stream:
                    stream.write(content)
                class_output = root / class_name
                extract_file(source_file, class_output, class_name)
                sources.append((class_name, class_output / "nested_by_type"))

            output = root / "ALL_NESTED"
            aggregate_nested_types(sources, output)
            airline_dir = output / type_filename("Airline")[:-4]
            with open_csv(airline_dir / "csets.csv") as stream:
                csets = {row["C-Set"]: int(row["Count"]) for row in csv.DictReader(stream)}
            self.assertEqual(csets, {"name,url": 1, "": 1, "telephone": 1})
            with open_csv(airline_dir / "property_occurrences.csv") as stream:
                occurrences = list(csv.DictReader(stream))
            self.assertEqual(
                occurrences,
                [
                    {"Entities": "3", "Property": "name", "Occurrences": "1"},
                    {"Entities": "3", "Property": "telephone", "Occurrences": "1"},
                    {"Entities": "3", "Property": "url", "Occurrences": "1"},
                ],
            )
            with open_csv(airline_dir / "presence.csv", encoding="utf-8") as stream:
                presence = list(csv.DictReader(stream))
            shared = [row for row in presence if row["subject"] == "<shared>"]
            self.assertEqual({row["property"] for row in shared}, {"name", "url"})
            blank = [row for row in presence if row["subject"] == "_:b"]
            self.assertEqual(len(blank), 2)
            self.assertEqual({row["blank_scope"] for row in blank}, {""})

            import aqs
            import analyze_global_types as analysis_main
            import metrics
            import nested_completeness

            with patch.object(analysis_main, "RESULTS_DIR", str(root)):
                collection = analysis_main.load_aggregated_type_summaries()
            self.assertIn("Airline", collection.type_summaries)

            with patch.object(metrics, "RESULTS_DIR", str(root)):
                nested_metrics = metrics.compute_nested_type_metrics(2)
            self.assertIn("Airline", set(nested_metrics["Class"]))

            with patch.object(nested_completeness, "RESULTS_DIR", str(root)):
                nested_statistics = nested_completeness.load_aggregated_nested_statistics()
                nested_completeness.compute_nested_completeness(
                    ["Airline"],
                    statistics_overrides={
                        "Airline": nested_statistics["Airline"],
                    },
                )
                nested_completeness.compute_nested_completeness(
                    list(nested_statistics),
                    statistics_overrides=nested_statistics,
                    output_filename="nested_type_completeness.csv",
                    latex_output_filename="top20_nested_type_completeness.tex",
                    latex_caption=(
                        "Top 20 des propriétés selon leur complétude des types imbriqués"
                    ),
                    latex_label="tab:top20-nested-type-completeness",
                )
            with patch.object(aqs, "RESULTS_DIR", str(root)):
                nested_aqs = aqs.compute_nested_type_aqs()
            self.assertTrue((root / "global" / "nested_type_completeness.csv.gz").is_file())
            self.assertTrue((root / "global" / "top20_nested_completeness.tex").is_file())
            self.assertTrue(
                (root / "global" / "top20_nested_type_completeness.tex").is_file()
            )
            self.assertTrue((root / "global" / "metrics_nested_types_top_2.csv.gz").is_file())
            self.assertTrue((root / "global" / "aqs_by_nested_type.csv.gz").is_file())
            self.assertIn("Airline", set(nested_aqs["Class"]))

            for path in output.rglob("*.csv.gz"):
                with gzip.open(path, "rb") as stream:
                    path.with_suffix("").write_bytes(stream.read())
                path.unlink()
            completeness = root / "global" / "nested_type_completeness.csv.gz"
            with gzip.open(completeness, "rb") as stream:
                completeness.with_suffix("").write_bytes(stream.read())
            completeness.unlink()
            with patch.object(analysis_main, "RESULTS_DIR", str(root)):
                legacy_collection = analysis_main.load_aggregated_type_summaries()
            self.assertEqual(collection.summary(), legacy_collection.summary())
            with patch.object(metrics, "RESULTS_DIR", str(root)):
                legacy_metrics = metrics.compute_nested_type_metrics(2)
            pd.testing.assert_frame_equal(nested_metrics, legacy_metrics)
            with patch.object(nested_completeness, "RESULTS_DIR", str(root)):
                self.assertEqual(nested_statistics, nested_completeness.load_aggregated_nested_statistics())
            with patch.object(aqs, "RESULTS_DIR", str(root)):
                legacy_aqs = aqs.compute_nested_type_aqs()
            pd.testing.assert_frame_equal(nested_aqs, legacy_aqs)

if __name__ == "__main__":
    unittest.main()
