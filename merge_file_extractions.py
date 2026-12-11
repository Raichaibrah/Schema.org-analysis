"""Fusionne les sorties par fichier d'une classe sans associer leurs sujets entre eux."""

import argparse
import csv
import ctypes
import hashlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import quote, unquote

from csv_storage import csv_names, open_csv, compressed_csv

NESTED_COLUMNS = [
    "subject", "blank_scope", "primary_class", "extracted_type", "property", "domain"
]


def type_filename(type_name):
    if not type_name:
        return "__unknown_type__.csv"
    encoded = quote(type_name, safe="")
    digest = hashlib.sha256(type_name.encode("utf-8")).hexdigest()
    filename = f"type-{encoded}-{digest[:10]}.csv"
    if len(filename.encode("utf-8")) > 252:
        return f"type-{digest}.csv"
    return filename


def canonical_type_filename(filename):
    """Normalise les anciens noms dont le suffixe gzip dépasserait 255 octets."""
    if not filename.startswith("type-") or not filename.endswith(".csv"):
        return filename
    stem = filename[5:-4]
    if "-" not in stem:
        return filename
    encoded, digest = stem.rsplit("-", 1)
    type_name = unquote(encoded)
    if hashlib.sha256(type_name.encode("utf-8")).hexdigest()[:10] != digest:
        return filename
    return type_filename(type_name)


def allow_large_csv_fields():
    try:
        csv.field_size_limit(sys.maxsize)
    except OverflowError:
        csv.field_size_limit((1 << (ctypes.sizeof(ctypes.c_long) * 8 - 1)) - 1)


def read_rows(path, columns):
    allow_large_csv_fields()
    with open_csv(path) as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != columns:
            raise ValueError(f"Unexpected columns in {path}: {reader.fieldnames}")
        yield from reader


def split_legacy_file(source, output):
    if source.name.endswith(".csv.gz"):
        source = source.with_suffix("")
    source = source.resolve()
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)

    type_rows = Counter()
    initialized = set()
    with tempfile.TemporaryDirectory(prefix="wdc-split-", dir=output.parent) as temp:
        result = Path(temp) / "nested_by_type"
        result.mkdir()
        current_filename = None
        stream = None
        writer = None
        try:
            allow_large_csv_fields()
            with open_csv(source) as source_stream:
                reader = csv.DictReader(source_stream)
                if reader.fieldnames != NESTED_COLUMNS:
                    raise ValueError(f"Unexpected columns in {source}: {reader.fieldnames}")
                for row in reader:
                    type_name = row["extracted_type"]
                    filename = type_filename(type_name)
                    if filename != current_filename:
                        if stream is not None:
                            stream.close()
                        current_filename = filename
                        mode = "a" if filename in initialized else "w"
                        stream = open_csv(result / filename, mode, encoding="utf-8")
                        writer = csv.DictWriter(stream, fieldnames=NESTED_COLUMNS)
                        if filename not in initialized:
                            writer.writeheader()
                            initialized.add(filename)
                    writer.writerow(row)
                    type_rows[type_name] += 1
        finally:
            if stream is not None:
                stream.close()

        with (result / "manifest.json").open("w", encoding="utf-8") as stream:
            json.dump({
                "types": {
                    type_name: {
                        "file": compressed_csv(type_filename(type_name)).name,
                        "presence_rows": count,
                    }
                    for type_name, count in sorted(type_rows.items())
                }
            }, stream, indent=2)
        result.rename(output)
    print(
        f"Split {sum(type_rows.values())} rows into {len(type_rows)} type files in {output}",
        flush=True,
    )


def merge_files(parts, output):
    parts = [path.resolve(strict=True) for path in parts]
    if not parts or len(set(parts)) != len(parts):
        raise ValueError("Provide at least one unique part directory")
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    csets = Counter()
    occurrences = Counter()
    type_rows = Counter()
    total = 0

    with tempfile.TemporaryDirectory(prefix="wdc-merge-", dir=output.parent) as temp:
        result = Path(temp) / "result"
        result.mkdir()
        nested_dir = result / "nested_by_type"
        nested_dir.mkdir()
        part_filenames = []
        for part in parts:
            filenames = {}
            for name in csv_names(part / "nested_by_type"):
                canonical = canonical_type_filename(name)
                if canonical in filenames:
                    raise ValueError(f"Noms de type concurrents dans {part}: {name}")
                filenames[canonical] = name
            part_filenames.append(filenames)
        nested_filenames = sorted({name for names in part_filenames for name in names})

        for index, part in enumerate(parts):
            part_total = 0
            for row in read_rows(part / "csets.csv", ["C-Set", "Count"]):
                count = int(row["Count"])
                if count < 0:
                    raise ValueError(f"Negative C-Set count in {part}")
                csets[row["C-Set"]] += count
                part_total += count
            total += part_total
            for row in read_rows(
                part / "property_occurrences.csv", ["Entities", "Property", "Occurrences"]
            ):
                count = int(row["Occurrences"])
                if int(row["Entities"]) != part_total or count < 0 or count > part_total:
                    raise ValueError(f"Invalid property count in {part}: {row}")
                occurrences[row["Property"]] += count

        for filename in nested_filenames:
            output_path = nested_dir / filename
            with open_csv(output_path, "w", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=NESTED_COLUMNS)
                writer.writeheader()
                for index, part in enumerate(parts):
                    source_name = part_filenames[index].get(filename)
                    if source_name is None:
                        continue
                    source_path = part / "nested_by_type" / source_name
                    for row in read_rows(source_path, NESTED_COLUMNS):
                        if type_filename(row["extracted_type"]) != filename:
                            raise ValueError(f"Type does not match filename in {source_path}")
                        if row["subject"].startswith("_:"):
                            row["blank_scope"] = f"part_{index:04d}"
                        type_rows[row["extracted_type"]] += 1
                        writer.writerow(row)

        with open_csv(result / "csets.csv", "w") as stream:
            writer = csv.writer(stream)
            writer.writerow(["C-Set", "Count"])
            writer.writerows(sorted(csets.items(), key=lambda item: (-item[1], item[0])))
        with open_csv(result / "property_occurrences.csv", "w") as stream:
            writer = csv.writer(stream)
            writer.writerow(["Entities", "Property", "Occurrences"])
            writer.writerows((total, prop, count) for prop, count in sorted(occurrences.items()))
        with (nested_dir / "manifest.json").open("w", encoding="utf-8") as stream:
            json.dump({
                "types": {
                    type_name: {
                        "file": compressed_csv(type_filename(type_name)).name,
                        "presence_rows": count,
                    }
                    for type_name, count in sorted(type_rows.items())
                }
            }, stream, indent=2)
        result.rename(output)
    print(
        f"Combined {len(parts)} files and {total} primary subjects; "
        f"{len(type_rows)} nested types in {output / 'nested_by_type'}",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--split-legacy", type=Path)
    parser.add_argument("parts", nargs="*", type=Path)
    args = parser.parse_args()
    if args.split_legacy:
        if args.parts:
            parser.error("Pass either --split-legacy or part directories, not both")
        split_legacy_file(args.split_legacy, args.output)
    else:
        if not args.parts:
            parser.error("Pass at least one part directory")
        merge_files(args.parts, args.output)


if __name__ == "__main__":
    main()
