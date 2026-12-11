"""Lecture des CSV classiques ou compressés et écriture des CSV compressés."""

import gzip
import os
from pathlib import Path
import tempfile


def compressed_csv(path):
    path = Path(path)
    if path.suffix != ".csv":
        raise ValueError(f"Nom CSV attendu : {path}")
    return path.with_name(path.name + ".gz")


def find_csv(path):
    """Résout un CSV logique en refusant deux versions concurrentes."""
    path = Path(path)
    compressed = compressed_csv(path)
    existing = [candidate for candidate in (path, compressed) if candidate.is_file()]
    if len(existing) > 1:
        raise ValueError(f"Versions CSV concurrentes : {path} et {compressed}")
    return existing[0] if existing else None


def require_csv(path):
    resolved = find_csv(path)
    if resolved is None:
        raise FileNotFoundError(f"CSV introuvable : {path} ou {compressed_csv(path)}")
    return resolved


def open_csv(path, mode="r", encoding="utf-8-sig", newline=""):
    """Ouvre le fichier existant, ou écrit une nouvelle version gzip."""
    if mode == "r":
        resolved = require_csv(path)
    elif mode in ("w", "a"):
        resolved = compressed_csv(path)
    else:
        raise ValueError(f"Mode CSV non pris en charge : {mode}")
    if resolved.suffix == ".gz":
        return gzip.open(resolved, mode + "t", compresslevel=1, encoding=encoding, newline=newline)
    return resolved.open(mode, encoding=encoding, newline=newline)


def csv_names(directory, pattern="*.csv"):
    """Liste les noms logiques CSV d'un répertoire, sans doublons ambigus."""
    directory = Path(directory)
    names = {path.name for path in directory.glob(pattern)}
    names.update(path.name[:-3] for path in directory.glob(pattern + ".gz"))
    for name in names:
        require_csv(directory / name)
    return sorted(names)


def write_dataframe(frame, path, **kwargs):
    """Publie un CSV gzip une fois son écriture terminée."""
    path = Path(path)
    target = compressed_csv(path)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".csv-", suffix=".gz", delete=False
    ) as stream:
        temporary = Path(stream.name)
    try:
        frame.to_csv(temporary, compression={"method": "gzip", "compresslevel": 1}, **kwargs)
        os.replace(temporary, target)
        if path.exists():
            path.unlink()
    finally:
        if temporary.exists():
            temporary.unlink()
    return target
