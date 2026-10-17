
import argparse
import gzip
import os
import sqlite3
import time
from urllib.parse import urlsplit

import pandas as pd

from config import CLASSES, normalize_schema_uri


RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDF_TYPE_HTTPS = "https://www.w3.org/1999/02/22-rdf-syntax-ns#type"

RDF_TYPE_TOKENS = {
    f"<{RDF_TYPE}>",
    f"<{RDF_TYPE_HTTPS}>",
}
def parse_line(line):
    """
    Extrait les termes d'un quad N-Quads :
    sujet, prédicat, objet et graphe.

    Préserve les littéraux contenant des espaces, les caractères
    échappés et les suffixes de langue ou de datatype.
    """
    line = line.strip()

    if not line or line.startswith("#"):
        return None

    parts = []
    i = 0
    n = len(line)

    while i < n:
        while i < n and line[i].isspace():
            i += 1

        if i >= n or line[i] == ".":
            break

        start = i

        if line[i] == "<":
            i += 1
            while i < n:
                if line[i] == "\\":
                    i += 2
                elif line[i] == ">":
                    i += 1
                    break
                else:
                    i += 1

        elif line[i] == '"':
            i += 1
            while i < n:
                if line[i] == "\\":
                    i += 2
                elif line[i] == '"':
                    i += 1
                    break
                else:
                    i += 1

            if i < n and line[i] == "@":
                i += 1
                while i < n and not line[i].isspace():
                    i += 1

            elif line[i:i + 2] == "^^":
                i += 2

                if i < n and line[i] == "<":
                    i += 1
                    while i < n:
                        if line[i] == "\\":
                            i += 2
                        elif line[i] == ">":
                            i += 1
                            break
                        else:
                            i += 1
                else:
                    while i < n and not line[i].isspace():
                        i += 1

        else:
            while i < n and not line[i].isspace():
                i += 1

        parts.append(line[start:i])

    if len(parts) < 3:
        return None

    subject, predicate, obj = parts[:3]
    graph = parts[3] if len(parts) >= 4 else ""

    return subject, predicate, obj, graph


def get_class_files(class_name):
    """
    Retourne les fichiers WDC référencés dans le lookup
    de la classe, dans leur ordre d'apparition.
    """
    config = CLASSES[class_name]
    lookup = pd.read_csv(config["lookup_path"])

    files = []

    for filename in lookup["file_lookup"].dropna().unique():
        path = os.path.join(config["data_dir"], filename)

        if os.path.exists(path):
            files.append(path)

    return files


def extract_file(file_path, target_type):
    """
    Ancienne fonction d'extraction conservée pour compatibilité.

    Retourne :
      - les propriétés des sujets cibles présents dans ce fichier ;
      - l'ensemble des sujets de la classe cible identifiés dans ce fichier.

    Pour les gros volumes, utiliser extract_class_to_db().
    """
    from collections import defaultdict

    target_type_normalized = normalize_schema_uri(target_type)

    entity_properties = defaultdict(lambda: defaultdict(set))
    target_subjects = set()

    # Premier passage : identifier les sujets cibles.
    with gzip.open(file_path, "rt", encoding="utf-8") as f:
        for line in f:
            parsed = parse_line(line)

            if parsed is None:
                continue

            subject, predicate, obj, graph = parsed

            if (
                predicate in RDF_TYPE_TOKENS
                and normalize_schema_uri(obj) == target_type_normalized
            ):
                target_subjects.add(subject)

    # Deuxième passage : récupérer leurs propriétés.
    with gzip.open(file_path, "rt", encoding="utf-8") as f:
        for line in f:
            parsed = parse_line(line)

            if parsed is None:
                continue

            subject, predicate, obj, graph = parsed

            if subject not in target_subjects:
                continue

            if predicate in RDF_TYPE_TOKENS:
                continue

            predicate_uri = normalize_schema_uri(predicate)

            if predicate_uri is None:
                continue

            if "#" in predicate_uri:
                prop = predicate_uri.rsplit("#", 1)[-1]
            else:
                prop = predicate_uri.rsplit("/", 1)[-1]

            entity_properties[subject][prop].add((obj, graph))

    result = {
        subject: {
            prop: sorted(values)
            for prop, values in properties.items()
        }
        for subject, properties in entity_properties.items()
    }

    return result, target_subjects


def extract_class(class_name):
    """
    Ancienne interface conservée pour les éventuels autres modules.

    Attention : cette fonction charge les propriétés en mémoire.
    Pour construire les C-Sets sur de gros volumes, préférer
    extract_class_to_db().
    """
    from collections import defaultdict

    config = CLASSES[class_name]
    target_type = f"<{config['type']}>"
    files = get_class_files(class_name)

    if not files:
        raise FileNotFoundError(
            f"Aucun fichier WDC trouvé pour {class_name}"
        )

    entity_properties = defaultdict(lambda: defaultdict(set))
    all_target_subjects = set()

    print("=" * 70)
    print(f"EXTRACTION : {class_name}")
    print(f"Fichiers : {len(files)}")

    for index, file_path in enumerate(files, start=1):
        print(
            f"[{index}/{len(files)}] {os.path.basename(file_path)}",
            flush=True
        )

        result, target_subjects = extract_file(file_path, target_type)
        all_target_subjects.update(target_subjects)

        for subject, properties in result.items():
            for prop, values in properties.items():
                entity_properties[subject][prop].update(values)

        print(f"Sujets cibles cumulés : {len(all_target_subjects):,}")
        print(
            f"Sujets avec propriétés cumulés : "
            f"{len(entity_properties):,}"
        )

        del result

    print(f"Extraction terminée : {class_name}")
    print(f"Sujets cibles : {len(all_target_subjects):,}")
    print(f"Sujets avec propriétés : {len(entity_properties):,}")

    return {
        subject: {
            prop: sorted(values)
            for prop, values in properties.items()
        }
        for subject, properties in entity_properties.items()
    }


STATE_DB_NAME = "extraction_state.sqlite"
BATCH_SIZE = 100_000


def get_state_db_path(class_name):
    return os.path.join(CLASSES[class_name]["results_dir"], STATE_DB_NAME)


def normalize_domain(graph):
    """Hôte (minuscules, sans port ni 'www.') du graphe WDC <http://...>."""
    try:
        host = urlsplit(graph.strip("<>")).hostname or ""
    except ValueError:
        return ""

    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def schema_property_name(predicate):
    """Nom court de la propriété Schema.org (http ou https), sinon None."""
    uri = normalize_schema_uri(predicate)

    if uri is None:
        return None

    if "#" in uri:
        return uri.rsplit("#", 1)[-1]

    return uri.rsplit("/", 1)[-1]


def open_state_db(class_name, target_type, reset=False):
    """
    Ouvre (ou crée) la base d'état de l'extraction.

    Tables :
      subject(subject, domain, source) : sujets de la classe cible (passe 1)
      entity_property(subject, property) : couples dédupliqués (passe 2)
      progress(pass, file) : fichiers dont les résultats sont validés
    """
    path = get_state_db_path(class_name)
    os.makedirs(os.path.dirname(path), exist_ok=True)

    if reset and os.path.exists(path):
        os.remove(path)

    conn = sqlite3.connect(path)
    conn.execute("PRAGMA synchronous = NORMAL")

    conn.executescript("""
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS subject (
            subject TEXT PRIMARY KEY,
            domain TEXT NOT NULL,
            source TEXT NOT NULL
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS entity_property (
            subject TEXT NOT NULL,
            property TEXT NOT NULL,
            PRIMARY KEY (subject, property)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS progress (
            pass INTEGER NOT NULL,
            file TEXT NOT NULL,
            PRIMARY KEY (pass, file)
        ) WITHOUT ROWID;
    """)

    row = conn.execute(
        "SELECT value FROM meta WHERE key = 'target_type'"
    ).fetchone()

    if row is None:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('target_type', ?)",
            (target_type,)
        )
        conn.commit()
    elif row[0] != target_type:
        conn.close()
        raise RuntimeError(
            f"{path} a été créé pour {row[0]}, pas {target_type}. "
            "Relancez avec reset=True / --reset."
        )

    return conn


def completed_files(conn, pass_number):
    return {
        name
        for (name,) in conn.execute(
            "SELECT file FROM progress WHERE pass = ?",
            (pass_number,)
        )
    }


def run_pass1(conn, files, target_type_normalized):
    """
    Passe 1 : sujets dont le rdf:type est la classe cible.
    On garde pour chacun son domaine et le fichier WDC d'origine.
    """
    done = completed_files(conn, 1)
    insert_sql = (
        "INSERT OR IGNORE INTO subject (subject, domain, source) "
        "VALUES (?, ?, ?)"
    )

    for index, file_path in enumerate(files, start=1):
        name = os.path.basename(file_path)

        if name in done:
            print(f"[1/2] {index}/{len(files)} : {name} (déjà fait)", flush=True)
            continue

        print(f"[1/2] {index}/{len(files)} : {name}", flush=True)
        batch = []

        with gzip.open(file_path, "rt", encoding="utf-8") as f:
            for line in f:
                parsed = parse_line(line)

                if parsed is None:
                    continue

                subject, predicate, obj, graph = parsed

                if (
                    predicate in RDF_TYPE_TOKENS
                    and normalize_schema_uri(obj) == target_type_normalized
                ):
                    batch.append((subject, normalize_domain(graph), name))

                    if len(batch) >= BATCH_SIZE:
                        conn.executemany(insert_sql, batch)
                        batch.clear()

        if batch:
            conn.executemany(insert_sql, batch)

        # Le fichier n'est marqué terminé que si tout a été écrit.
        conn.execute(
            "INSERT OR IGNORE INTO progress (pass, file) VALUES (1, ?)",
            (name,)
        )
        conn.commit()


def run_pass2(conn, files):
    """
    Passe 2 : propriétés Schema.org (nom seul, sans valeur) des sujets
    identifiés en passe 1, quel que soit le fichier où elles apparaissent.
    """
    done = completed_files(conn, 2)

    if len(done) == len(files):
        for index, file_path in enumerate(files, start=1):
            print(
                f"[2/2] {index}/{len(files)} : "
                f"{os.path.basename(file_path)} (déjà fait)",
                flush=True
            )
        return

    target_subjects = {
        subject for (subject,) in conn.execute("SELECT subject FROM subject")
    }

    insert_sql = (
        "INSERT OR IGNORE INTO entity_property (subject, property) "
        "VALUES (?, ?)"
    )

    for index, file_path in enumerate(files, start=1):
        name = os.path.basename(file_path)

        if name in done:
            print(f"[2/2] {index}/{len(files)} : {name} (déjà fait)", flush=True)
            continue

        print(f"[2/2] {index}/{len(files)} : {name}", flush=True)

        # Déduplication locale avant SQLite : on ne garde que les couples.
        pairs = set()

        with gzip.open(file_path, "rt", encoding="utf-8") as f:
            for line in f:
                parsed = parse_line(line)

                if parsed is None:
                    continue

                subject, predicate, obj, graph = parsed

                if subject not in target_subjects:
                    continue

                # Le type identifie le sujet, ce n'est pas une propriété.
                if predicate in RDF_TYPE_TOKENS:
                    continue

                prop = schema_property_name(predicate)

                if prop is None:
                    continue

                pairs.add((subject, prop))

                if len(pairs) >= BATCH_SIZE:
                    conn.executemany(insert_sql, pairs)
                    pairs.clear()

        if pairs:
            conn.executemany(insert_sql, pairs)

        conn.execute(
            "INSERT OR IGNORE INTO progress (pass, file) VALUES (2, ?)",
            (name,)
        )
        conn.commit()


def extract_class_to_db(class_name, reset=False):
    """
    Extraction en deux passes, reprenable après interruption.

    Retourne le chemin de la base SQLite contenant les tables
    subject et entity_property. Les fichiers déjà terminés (par passe)
    ne sont pas relus lors d'une reprise ; reset=True repart de zéro.
    """
    config = CLASSES[class_name]
    target_type = f"<{config['type']}>"
    target_type_normalized = normalize_schema_uri(target_type)

    files = get_class_files(class_name)

    if not files:
        raise FileNotFoundError(
            f"Aucun fichier WDC trouvé pour {class_name}"
        )

    print("=" * 70)
    print(f"EXTRACTION : {class_name}")
    print(f"Nombre de fichiers : {len(files)}", flush=True)

    conn = open_state_db(class_name, target_type, reset=reset)

    try:
        start = time.perf_counter()
        print("Passe 1/2 : identification des sujets cibles", flush=True)
        run_pass1(conn, files, target_type_normalized)

        subject_count = conn.execute(
            "SELECT COUNT(*) FROM subject"
        ).fetchone()[0]
        print(
            f"Sujets cibles : {subject_count:,} "
            f"({time.perf_counter() - start:.1f} s)",
            flush=True
        )

        start = time.perf_counter()
        print("Passe 2/2 : propriétés Schema.org", flush=True)
        run_pass2(conn, files)

        pair_count = conn.execute(
            "SELECT COUNT(*) FROM entity_property"
        ).fetchone()[0]
        print(
            f"Couples sujet-propriété : {pair_count:,} "
            f"({time.perf_counter() - start:.1f} s)",
            flush=True
        )
    finally:
        conn.close()

    return get_state_db_path(class_name)


def extract_classes(class_names):
    """
    Ancienne interface : extraction en mémoire de plusieurs classes.
    """
    return {
        class_name: extract_class(class_name)
        for class_name in class_names
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Extraction WDC pour les classes Schema.org"
    )

    parser.add_argument(
        "--classes",
        nargs="+",
        required=True
    )

    parser.add_argument(
        "--db",
        action="store_true",
        help="Extraction en deux passes reprenable (base SQLite d'état)"
    )

    parser.add_argument(
        "--reset",
        action="store_true",
        help="Avec --db : ignorer l'état existant et repartir de zéro"
    )

    args = parser.parse_args()

    if len(args.classes) == 1 and args.classes[0].lower() == "all":
        selected_classes = list(CLASSES.keys())
    else:
        selected_classes = args.classes

    unknown = set(selected_classes) - set(CLASSES)

    if unknown:
        parser.error(
            f"Classes inconnues : {', '.join(sorted(unknown))}"
        )

    for class_name in selected_classes:
        if args.db:
            extract_class_to_db(class_name, reset=args.reset)
        else:
            extract_class(class_name)
