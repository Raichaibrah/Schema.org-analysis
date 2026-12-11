"""Fonctions partagées pour lire les fichiers WDC et gérer les entrées."""

import gzip
import os
from urllib.parse import urlsplit

import pandas as pd

from config import CLASSES, normalize_schema_uri


RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDF_TYPE_HTTPS = "https://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDF_TYPE_TOKENS = {
    f"<{RDF_TYPE}>",
    f"<{RDF_TYPE_HTTPS}>",
}
STATE_DB_NAME = "extraction_state.sqlite"


def parse_line(line):
    """Extrait les termes sujet, prédicat, objet et graphe d'un quad N-Quads."""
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


def get_class_files(class_name, require_all=False, excluded_parts=()):
    """Retourne les fichiers WDC référencés dans le lookup de la classe."""
    config = CLASSES[class_name]
    lookup = pd.read_csv(config["lookup_path"])

    files = []
    missing = []

    for filename in lookup["file_lookup"].dropna().unique():
        if filename in excluded_parts:
            continue
        path = os.path.join(config["data_dir"], filename)

        if os.path.exists(path):
            files.append(path)
        elif require_all:
            missing.append(path)

    if missing:
        preview = ", ".join(os.path.basename(path) for path in missing[:10])
        more = f" (+{len(missing) - 10} autres)" if len(missing) > 10 else ""
        raise FileNotFoundError(
            f"{class_name}: {len(missing)} part(s) WDC manquante(s): "
            f"{preview}{more}"
        )

    return files


def purge_class_inputs(class_name):
    """Supprime les parts WDC et bases temporaires après une extraction réussie."""
    config = CLASSES[class_name]
    results_dir = config["results_dir"]
    freed = 0

    targets = list(get_class_files(class_name))
    for base in (f"{class_name}_extraction.db", STATE_DB_NAME):
        for suffix in ("", "-wal", "-shm"):
            targets.append(os.path.join(results_dir, base + suffix))
    targets.append(os.path.join(config["data_dir"], ".download_complete.json"))

    for path in targets:
        try:
            size = os.path.getsize(path)
            os.remove(path)
            freed += size
        except OSError:
            pass

    print(f"🧹 {class_name} : {freed / 1e9:.1f} Go libérés", flush=True)


def get_state_db_path(class_name):
    return os.path.join(CLASSES[class_name]["results_dir"], STATE_DB_NAME)


def normalize_domain(graph):
    """Retourne l'hôte du graphe WDC, en minuscules et sans port ni www."""
    try:
        host = urlsplit(graph.strip("<>")).hostname or ""
    except ValueError:
        return ""

    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def schema_property_name(predicate):
    """Retourne le nom court d'une propriété Schema.org, sinon None."""
    uri = normalize_schema_uri(predicate)

    if uri is None:
        return None

    if "#" in uri:
        return uri.rsplit("#", 1)[-1]

    return uri.rsplit("/", 1)[-1]
