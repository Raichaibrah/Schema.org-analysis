"""Exporte les C-Sets, occurrences de propriétés et types extraits d'un fichier."""

import csv
from config import WDC_CLASSES
from csv_storage import open_csv
from merge_file_extractions import NESTED_COLUMNS, type_filename


def export_file_extraction_results(conn, output, class_name, allow_empty_class=False):
    target = "http://schema.org/" + class_name
    target_count = conn.execute(
        "SELECT COUNT(*) FROM (SELECT DISTINCT scope,subject FROM types WHERE type=?)",
        (target,),
    ).fetchone()[0]
    if not target_count and not allow_empty_class:
        raise ValueError(f"No subjects of {class_name} found")

    conn.execute("DROP TABLE IF EXISTS target_subjects")
    conn.execute("""
        CREATE TEMP TABLE target_subjects AS
        SELECT DISTINCT scope, subject FROM types WHERE type=?
    """, (target,))
    conn.execute("CREATE UNIQUE INDEX target_subjects_key ON target_subjects(scope, subject)")
    conn.execute("DROP TABLE IF EXISTS target_pairs")
    conn.execute("""
        CREATE TEMP TABLE target_pairs AS
        SELECT DISTINCT p.scope,p.subject,p.property FROM properties p
        JOIN target_subjects t ON p.scope=t.scope AND p.subject=t.subject
    """)

    counts = {}
    cursor = conn.execute("""
        SELECT scope,subject,property FROM target_pairs ORDER BY scope,subject,property
    """)
    previous = None
    props = []
    with_properties = 0
    for scope, subject, prop in cursor:
        key = (scope, subject)
        if previous is not None and key != previous:
            profile = ",".join(props)
            counts[profile] = counts.get(profile, 0) + 1
            with_properties += 1
            props = []
        previous = key
        props.append(prop)
    if previous is not None:
        profile = ",".join(props)
        counts[profile] = counts.get(profile, 0) + 1
        with_properties += 1
    if target_count > with_properties:
        counts[""] = target_count - with_properties
    with open_csv(output / "csets.csv", "w") as stream:
        writer = csv.writer(stream)
        writer.writerow(["C-Set", "Count"])
        writer.writerows(sorted(counts.items(), key=lambda item: (-item[1], item[0])))
    with open_csv(output / "property_occurrences.csv", "w") as stream:
        writer = csv.writer(stream)
        writer.writerow(["Entities", "Property", "Occurrences"])
        for prop, count in conn.execute(
            "SELECT property,COUNT(*) FROM target_pairs GROUP BY property ORDER BY property"
        ):
            writer.writerow([target_count, prop, count])

    excluded = {name.lower() for name in WDC_CLASSES if name != class_name}
    nested_dir = output / "nested_by_type"
    nested_dir.mkdir(exist_ok=True)
    query = """
        SELECT t.subject,t.scope,t.type,p.property,p.domain
        FROM types t
        LEFT JOIN properties p ON p.scope=t.scope AND p.subject=t.subject
        ORDER BY t.type,t.subject,t.scope,p.property,p.domain
    """
    current_filename = None
    stream = None
    writer = None
    try:
        for subject, scope, type_uri, prop, domain in conn.execute(query):
            type_name = type_uri.rsplit("/", 1)[-1]
            if type_name and type_name.lower() in excluded:
                continue
            filename = type_filename(type_name)
            if filename != current_filename:
                if stream is not None:
                    stream.close()
                current_filename = filename
                stream = open_csv(nested_dir / filename, "w", encoding="utf-8")
                writer = csv.DictWriter(stream, fieldnames=NESTED_COLUMNS)
                writer.writeheader()
            writer.writerow({
                "subject": subject,
                "blank_scope": scope,
                "primary_class": class_name,
                "extracted_type": type_name,
                "property": prop or "",
                "domain": domain or "",
            })
    finally:
        if stream is not None:
            stream.close()
    print(f"Exported {target_count} primary subjects to {output}", flush=True)
