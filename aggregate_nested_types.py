"""Agrège et déduplique les entités et propriétés des types imbriqués entre classes."""

import argparse
import csv
import json
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path

from merge_file_extractions import NESTED_COLUMNS, allow_large_csv_fields, type_filename, canonical_type_filename
from csv_storage import csv_names, open_csv


def parse_source(value):
    class_name, separator, path = value.partition("=")
    if not separator or not class_name or not path:
        raise argparse.ArgumentTypeError("Sources must use PRIMARY_CLASS=PATH")
    return class_name, Path(path)


def _entity_key(primary_class, subject, blank_scope):
    if subject.startswith("_:"):
        return json.dumps(
            [primary_class, blank_scope, subject],
            ensure_ascii=True,
            separators=(",", ":"),
        )
    return subject


def _write_type_results(conn, type_name, output_dir):
    type_dir = output_dir / type_filename(type_name)[:-4]
    type_dir.mkdir()
    entity_count = conn.execute(
        "SELECT COUNT(*) FROM entities WHERE type_name=?", (type_name,)
    ).fetchone()[0]

    csets = Counter()
    property_counts = Counter()
    current_entity = None
    properties = []
    with open_csv(type_dir / "presence.csv", "w", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow([
            "subject", "blank_scope", "extracted_type", "property",
            "primary_classes", "domains",
        ])
        rows = conn.execute("""
            SELECT e.entity_key,e.subject,e.blank_scope,p.property,
                   group_concat(DISTINCT p.primary_class),
                   group_concat(DISTINCT p.domain)
            FROM entities e
            LEFT JOIN property_sources p
              ON p.type_name=e.type_name AND p.entity_key=e.entity_key
            WHERE e.type_name=?
            GROUP BY e.entity_key,e.subject,e.blank_scope,p.property
            ORDER BY e.entity_key,p.property
        """, (type_name,))
        for entity_key, subject, blank_scope, prop, sources, domains in rows:
            if current_entity is not None and entity_key != current_entity:
                csets[",".join(properties)] += 1
                properties = []
            current_entity = entity_key
            if prop:
                properties.append(prop)
                property_counts[prop] += 1
            writer.writerow([
                subject, blank_scope, type_name, prop or "",
                sources or "", domains or "",
            ])
        if current_entity is not None:
            csets[",".join(properties)] += 1

    with open_csv(type_dir / "csets.csv", "w") as stream:
        writer = csv.writer(stream)
        writer.writerow(["C-Set", "Count"])
        writer.writerows(sorted(csets.items(), key=lambda item: (-item[1], item[0])))

    with open_csv(type_dir / "property_occurrences.csv", "w") as stream:
        writer = csv.writer(stream)
        writer.writerow(["Entities", "Property", "Occurrences"])
        writer.writerows(
            (entity_count, prop, count)
            for prop, count in sorted(property_counts.items())
        )

    sources = [
        row[0] for row in conn.execute(
            "SELECT DISTINCT primary_class FROM entity_sources "
            "WHERE type_name=? ORDER BY primary_class",
            (type_name,),
        )
    ]
    return {
        "directory": type_dir.name,
        "entities": entity_count,
        "primary_classes": sources,
    }


def aggregate_nested_types(sources, output):
    allow_large_csv_fields()
    normalized_sources = []
    for primary_class, path in sources:
        path = Path(path).resolve(strict=True)
        if not path.is_dir():
            raise NotADirectoryError(path)
        normalized_sources.append((primary_class, path))
    if not normalized_sources:
        raise ValueError("Provide at least one primary-class source")
    if len({name for name, _ in normalized_sources}) != len(normalized_sources):
        raise ValueError("Primary-class sources must be unique")

    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="wdc-nested-aggregate-", dir=output.parent) as temp:
        result = Path(temp) / "nested_types"
        result.mkdir()
        db = sqlite3.connect(str(Path(temp) / "aggregate.sqlite"))
        try:
            db.executescript("""
                CREATE TABLE entities (
                    type_name TEXT NOT NULL,
                    entity_key TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    blank_scope TEXT NOT NULL,
                    PRIMARY KEY (type_name, entity_key)
                ) WITHOUT ROWID;
                CREATE TABLE entity_sources (
                    type_name TEXT NOT NULL,
                    entity_key TEXT NOT NULL,
                    primary_class TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    PRIMARY KEY (type_name, entity_key, primary_class, domain)
                ) WITHOUT ROWID;
                CREATE TABLE property_sources (
                    type_name TEXT NOT NULL,
                    entity_key TEXT NOT NULL,
                    property TEXT NOT NULL,
                    primary_class TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    PRIMARY KEY (
                        type_name, entity_key, property, primary_class, domain
                    )
                ) WITHOUT ROWID;
            """)

            for primary_class, source_dir in sorted(normalized_sources):
                paths = [source_dir / name for name in csv_names(source_dir)]
                for path in paths:
                    with open_csv(path) as stream:
                        reader = csv.DictReader(stream)
                        if reader.fieldnames != NESTED_COLUMNS:
                            raise ValueError(
                                f"Unexpected columns in {path}: {reader.fieldnames}"
                            )
                        with db:
                            for row in reader:
                                row_class = row["primary_class"]
                                if row_class != primary_class:
                                    raise ValueError(
                                        f"Primary class mismatch in {path}: {row_class}"
                                    )
                                type_name = row["extracted_type"] or ""
                                if type_filename(type_name) != canonical_type_filename(path.name):
                                    raise ValueError(
                                        f"Type does not match filename in {path}"
                                    )
                                subject = row["subject"]
                                blank_scope = row["blank_scope"] or ""
                                entity_key = _entity_key(
                                    primary_class, subject, blank_scope
                                )
                                domain = row["domain"] or ""
                                db.execute(
                                    "INSERT OR IGNORE INTO entities VALUES (?, ?, ?, ?)",
                                    (type_name, entity_key, subject, blank_scope),
                                )
                                db.execute(
                                    "INSERT OR IGNORE INTO entity_sources VALUES (?, ?, ?, ?)",
                                    (type_name, entity_key, primary_class, domain),
                                )
                                prop = row["property"] or ""
                                if prop:
                                    db.execute(
                                        "INSERT OR IGNORE INTO property_sources "
                                        "VALUES (?, ?, ?, ?, ?)",
                                        (type_name, entity_key, prop, primary_class, domain),
                                    )

            type_names = [
                row[0] for row in db.execute(
                    "SELECT DISTINCT type_name FROM entities ORDER BY type_name"
                )
            ]
            manifest = {
                "types": {
                    type_name: _write_type_results(db, type_name, result)
                    for type_name in type_names
                }
            }
        finally:
            db.close()

        with (result / "manifest.json").open("w", encoding="utf-8") as stream:
            json.dump(manifest, stream, indent=2)
        backup = Path(temp) / "previous_nested_types"
        if output.exists():
            output.rename(backup)
        try:
            result.rename(output)
        except Exception:
            if backup.exists() and not output.exists():
                backup.rename(output)
            raise

    print(
        f"Aggregated {len(manifest['types'])} nested types across "
        f"{len(normalized_sources)} primary classes into {output}",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--source", action="append", required=True, type=parse_source,
        metavar="PRIMARY_CLASS=PATH",
    )
    args = parser.parse_args()
    aggregate_nested_types(args.source, args.output)


if __name__ == "__main__":
    main()
