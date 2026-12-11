"""Marqueurs de cache : permettent de ne pas refaire une étape déjà terminée."""

import hashlib
import json
import os
from datetime import datetime


def fingerprint(paths, extra=""):
    """Empreinte (chemin, taille, mtime) d'un ensemble de fichiers.

    Retourne None si un fichier manque : l'étape ne doit alors pas être sautée.
    """
    digest = hashlib.sha256(extra.encode("utf-8"))

    for path in sorted(paths):
        try:
            stat = os.stat(path)
        except OSError:
            return None
        digest.update(f"{path}|{stat.st_size}|{stat.st_mtime_ns}\n".encode("utf-8"))

    return digest.hexdigest()


def is_fresh(marker_path, current_fingerprint):
    """Vrai si le marqueur existe et correspond à l'empreinte courante."""
    if current_fingerprint is None or not os.path.isfile(marker_path):
        return False

    try:
        with open(marker_path, encoding="utf-8") as f:
            return json.load(f).get("fingerprint") == current_fingerprint
    except (OSError, ValueError):
        return False


def mark_done(marker_path, current_fingerprint, **info):
    """Écrit le marqueur de manière atomique."""
    if current_fingerprint is None:
        return

    os.makedirs(os.path.dirname(marker_path) or ".", exist_ok=True)
    payload = {
        "fingerprint": current_fingerprint,
        "completed_at": datetime.now().isoformat(timespec="seconds"),
        **info,
    }
    tmp_path = marker_path + ".tmp"

    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    os.replace(tmp_path, marker_path)
