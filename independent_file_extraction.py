"""Extrait chaque fichier WDC indépendamment en deux passes, avec cache et reprise."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import gzip
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

from config import CLASSES, HEAVY_CLASSES, WDC_CLASSES, normalize_schema_uri
from extraction_utils import (
    RDF_TYPE_TOKENS,
    get_class_files,
    normalize_domain,
    parse_line,
    purge_class_inputs,
    schema_property_name,
)
from merge_file_extractions import merge_files
from export_extraction_results import export_file_extraction_results
from step_cache import fingerprint, is_fresh, mark_done
from download import validated_skipped_parts
from csv_storage import csv_names, find_csv, require_csv


INDEPENDENT_EXTRACTION_VERSION = "1"
FILE_CACHE_VERSION = "1"
HEAVY_FILE_WORKERS = 12


def file_cache_inventory(part):
    nested = part / "nested_by_type"
    required = [find_csv(part / name) for name in ("csets.csv", "property_occurrences.csv")]
    if any(path is None for path in required) or not nested.is_dir():
        return None
    files = required + [require_csv(nested / name) for name in csv_names(nested)]
    inventory = {}
    for path in files:
        stat = path.stat()
        inventory[path.relative_to(part).as_posix()] = [stat.st_size, stat.st_mtime_ns]
    return inventory


def cached_file_part(cache_root, path, class_name, force=False):
    extra = f"independent-file-{FILE_CACHE_VERSION}|{INDEPENDENT_EXTRACTION_VERSION}|{class_name}"
    source_fingerprint = fingerprint([path], extra=extra)
    if source_fingerprint is None:
        raise FileNotFoundError(f"Cannot fingerprint source file: {path}")
    cache_root.mkdir(parents=True, exist_ok=True)
    part = cache_root / source_fingerprint
    marker = part / ".file_extraction_done.json"

    if not force and marker.is_file():
        try:
            with marker.open(encoding="utf-8") as stream:
                cached = json.load(stream)
            inventory = file_cache_inventory(part)
            if (
                cached.get("fingerprint") == source_fingerprint
                and inventory is not None
                and cached.get("outputs") == inventory
            ):
                print(f"{path.name}: reusing completed file cache", flush=True)
                return part
        except (OSError, ValueError):
            pass
        print(f"{path.name}: file cache invalid; re-extracting", flush=True)

    with tempfile.TemporaryDirectory(prefix=".file-extraction-", dir=cache_root) as temp:
        staged = Path(temp) / "part"
        extract_file(path, staged, class_name)
        if fingerprint([path], extra=extra) != source_fingerprint:
            raise RuntimeError(f"Source file changed during extraction: {path}")
        inventory = file_cache_inventory(staged)
        if inventory is None:
            raise RuntimeError(f"Incomplete extraction output for {path}")
        mark_done(
            str(staged / ".file_extraction_done.json"),
            source_fingerprint,
            outputs=inventory,
        )
        if part.exists():
            shutil.rmtree(part)
        staged.rename(part)
    return part


def extract_file_parts(cache_root, files, class_name, force=False):
    workers = HEAVY_FILE_WORKERS if class_name in HEAVY_CLASSES else 1
    workers = min(workers, len(files))
    if workers <= 1:
        return [
            cached_file_part(cache_root, path, class_name, force=force)
            for path in files
        ]

    print(f"{class_name}: extracting files with {workers} workers", flush=True)
    parts = {}
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(cached_file_part, cache_root, path, class_name, force): index
            for index, path in enumerate(files)
        }
        try:
            for future in as_completed(futures):
                parts[futures[future]] = future.result()
        except BaseException:
            for future in futures:
                future.cancel()
            raise
    return [parts[index] for index in range(len(files))]


def is_extraction_done(class_name, output=None):
    output = Path(output or CLASSES[class_name]["results_dir"])
    marker = output / ".independent_extraction_done.json"
    outputs_exist = all(
        find_csv(output / name) is not None
        for name in ("csets.csv", "property_occurrences.csv")
    ) and (output / "nested_by_type" / "manifest.json").is_file()
    if not outputs_exist:
        return False

    try:
        with marker.open(encoding="utf-8") as stream:
            marker_data = json.load(stream)
    except (OSError, ValueError):
        return False

    if marker_data.get("version") != INDEPENDENT_EXTRACTION_VERSION:
        return False
    if marker_data.get("purged"):
        return True

    try:
        skipped_parts = validated_skipped_parts(class_name)
        if marker_data.get("skipped_parts", []) != skipped_parts:
            return False
        files = [
            Path(path).resolve(strict=True)
            for path in get_class_files(
                class_name, require_all=True, excluded_parts=skipped_parts
            )
        ]
        lookup_path = Path(CLASSES[class_name]["lookup_path"]).resolve(strict=True)
    except (FileNotFoundError, OSError, RuntimeError) as error:
        print(f"{class_name}: cache à vérifier : {error}", flush=True)
        return False
    current_fingerprint = fingerprint(
        [lookup_path, *files],
        extra=f"independent-{INDEPENDENT_EXTRACTION_VERSION}|{class_name}",
    )
    return is_fresh(str(marker), current_fingerprint)


def extract_file(path, output, class_name):
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="wdc-file-state-", dir=str(output)) as temp:
        conn = sqlite3.connect(str(Path(temp) / "state.sqlite"))
        try:
            conn.executescript("""
                CREATE TABLE types (
                    scope TEXT NOT NULL, subject TEXT NOT NULL, type TEXT NOT NULL,
                    domain TEXT NOT NULL, PRIMARY KEY (scope, subject, type, domain)
                ) WITHOUT ROWID;
                CREATE TABLE properties (
                    scope TEXT NOT NULL, subject TEXT NOT NULL, property TEXT NOT NULL,
                    domain TEXT NOT NULL, PRIMARY KEY (scope, subject, property, domain)
                ) WITHOUT ROWID;
            """)
            for pass_number in (1, 2):
                print(f"{path.name}: pass {pass_number}", flush=True)
                table = "types" if pass_number == 1 else "properties"
                sql = f"INSERT OR IGNORE INTO {table} VALUES (?, ?, ?, ?)"
                batch = []
                with conn:
                    with gzip.open(path, "rt", encoding="utf-8") as source:
                        for line in source:
                            quad = parse_line(line)
                            if quad is None:
                                continue
                            subject, predicate, obj, graph = quad
                            if pass_number == 1:
                                value = normalize_schema_uri(obj) if predicate in RDF_TYPE_TOKENS else None
                            else:
                                value = None if predicate in RDF_TYPE_TOKENS else schema_property_name(predicate)
                            if value:
                                batch.append(("", subject, value, normalize_domain(graph)))
                            if len(batch) >= 10000:
                                conn.executemany(sql, batch)
                                batch.clear()
                    if batch:
                        conn.executemany(sql, batch)
            print(f"{path.name}: association and export", flush=True)
            export_file_extraction_results(conn, output, class_name, allow_empty_class=True)
        finally:
            conn.close()
    print(f"{path.name}: completed; temporary state removed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--class-name", required=True, choices=WDC_CLASSES)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--purge", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()

    class_name = args.class_name
    configured_output = Path(CLASSES[class_name]["results_dir"])
    output = args.output.resolve() if args.output else configured_output.resolve()
    if not args.files and not args.force and is_extraction_done(class_name, output):
        print(f"{class_name}: independent extraction already complete", flush=True)
        return

    skipped_parts = validated_skipped_parts(class_name) if not args.files else []
    if skipped_parts:
        print(
            f"ATTENTION : {class_name} incomplet, fichiers ignorés : "
            + ", ".join(skipped_parts),
            flush=True,
        )
    files = (
        [p.resolve(strict=True) for p in args.files]
        if args.files else [
            Path(path).resolve(strict=True)
            for path in get_class_files(
                class_name, require_all=True, excluded_parts=skipped_parts
            )
        ]
    )
    if len(set(files)) != len(files):
        parser.error("Input files must be unique")
    lookup_path = (
        Path(CLASSES[class_name]["lookup_path"]).resolve(strict=True)
        if not args.files else None
    )
    fingerprint_paths = ([lookup_path] if lookup_path else []) + files
    current_fingerprint = fingerprint(
        fingerprint_paths,
        extra=f"independent-{INDEPENDENT_EXTRACTION_VERSION}|{class_name}",
    )
    if current_fingerprint is None:
        raise FileNotFoundError(f"Cannot fingerprint inputs for {class_name}")
    marker = output / ".independent_extraction_done.json"

    output.mkdir(parents=True, exist_ok=True)
    cache_root = output / ".independent-file-cache-v1"
    parts = extract_file_parts(cache_root, files, class_name, force=args.force)
    if fingerprint(
        fingerprint_paths,
        extra=f"independent-{INDEPENDENT_EXTRACTION_VERSION}|{class_name}",
    ) != current_fingerprint:
        raise RuntimeError(f"Inputs changed during extraction of {class_name}")
    with tempfile.TemporaryDirectory(
        prefix=".independent-extraction-", dir=output
    ) as temp:
        workspace = Path(temp)
        combined = workspace / "combined"
        merge_files(parts, combined)

        old_nested = output / "nested_by_type"
        backup_nested = workspace / "previous_nested_by_type"
        if old_nested.exists():
            old_nested.rename(backup_nested)
        try:
            (combined / "nested_by_type").rename(old_nested)
        except Exception:
            if backup_nested.exists() and not old_nested.exists():
                backup_nested.rename(old_nested)
            raise

        for name in ("csets.csv", "property_occurrences.csv"):
            source = require_csv(combined / name)
            destination = output / source.name
            os.replace(source, destination)
            old_plain = output / name
            if old_plain != destination and old_plain.exists():
                old_plain.unlink()

    if not args.files:
        mark_done(
            str(marker),
            current_fingerprint,
            version=INDEPENDENT_EXTRACTION_VERSION,
            purged=bool(args.purge),
            source_files=len(files),
            skipped_parts=skipped_parts,
        )
        if args.purge:
            purge_class_inputs(class_name)
    shutil.rmtree(cache_root)


if __name__ == "__main__":
    main()
