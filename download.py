"""Télécharge et vérifie les fichiers WDC et les données de domaines par classe."""

import gzip
import json
import os
import time
import zlib

import pandas as pd
import requests

from config import CLASSES, get_class_config, temporarily_disable_ssl_keylogfile
from step_cache import fingerprint, is_fresh, mark_done


IGNORABLE_INVALID_PARTS = {
    "Person": frozenset({"part_1950.gz", "part_1951.gz"}),
}


class InvalidDownloadedFile(ValueError):
    """Un fichier téléchargé a échoué à la validation de son contenu."""


def is_valid_gzip_file(file_path):
    if not os.path.isfile(file_path) or os.path.getsize(file_path) == 0:
        return False

    try:
        with gzip.open(file_path, "rb") as f:
            while f.read(1024 * 1024):
                pass
        return True
    except (OSError, EOFError, zlib.error):
        return False


def is_valid_file(file_path):
    if not os.path.isfile(file_path) or os.path.getsize(file_path) == 0:
        return False

    if file_path.endswith(".gz"):
        return is_valid_gzip_file(file_path)

    return True


def download_file(url, output_path):
    if is_valid_file(output_path):
        print(f"Déjà présent et valide : {os.path.basename(output_path)}")
        return

    if os.path.exists(output_path):
        print(f"Fichier invalide : {os.path.basename(output_path)}")
        os.remove(output_path)

    output_dir = os.path.dirname(output_path)
    os.makedirs(output_dir, exist_ok=True)

    partial_path = output_path + ".part"
    partial_size = (
        os.path.getsize(partial_path) if os.path.exists(partial_path) else 0
    )
    headers = {"Range": f"bytes={partial_size}-"} if partial_size else {}
    filename = os.path.basename(output_path)

    if partial_size:
        print(
            f"Reprise du téléchargement : {filename} à partir de "
            f"{partial_size / (1024 * 1024):.1f} Mo",
            flush=True
        )
    else:
        print(f"Téléchargement en cours : {filename}", flush=True)

    try:
        with temporarily_disable_ssl_keylogfile():
            with requests.get(
                url,
                headers=headers,
                stream=True,
                timeout=60
            ) as response:
                if response.status_code == 416 and partial_size:
                    if (
                        filename.endswith(".gz")
                        and is_valid_gzip_file(partial_path)
                    ):
                        os.replace(partial_path, output_path)
                        print(f"Déjà complet et vérifié : {filename}")
                        return

                    os.remove(partial_path)
                    print(
                        f"Le serveur ne permet pas de reprendre {filename}; "
                        "redémarrage complet.",
                        flush=True
                    )
                    return download_file(url, output_path)

                response.raise_for_status()

                append = response.status_code == 206 and partial_size > 0
                if append:
                    content_range = response.headers.get("Content-Range", "")
                    try:
                        range_spec = content_range.removeprefix("bytes ")
                        byte_range, total_text = range_spec.split("/", 1)
                        start_text, end_text = byte_range.split("-", 1)
                        range_start = int(start_text)
                        range_end = int(end_text)
                        total_size = int(total_text)
                    except (ValueError, TypeError):
                        raise ValueError(
                            f"En-tête Content-Range invalide pour {filename}: "
                            f"{content_range!r}"
                        ) from None

                    if range_start != partial_size:
                        raise ValueError(
                            f"Le serveur a repris {filename} à l'octet "
                            f"{range_start}, attendu {partial_size}."
                        )
                    if range_end + 1 != total_size:
                        raise ValueError(
                            f"La réponse de reprise pour {filename} ne couvre "
                            "pas la fin du fichier."
                        )
                    expected_body_size = range_end - range_start + 1
                    mode = "ab"
                else:
                    if partial_size and response.status_code == 200:
                        print(
                            "Le serveur ignore Range; le fichier sera "
                            "retéléchargé depuis le début.",
                            flush=True
                        )
                    partial_size = 0
                    mode = "wb"
                    expected_body_size = int(
                        response.headers.get("content-length", 0)
                    )
                    total_size = expected_body_size

                received = 0
                next_report_size = partial_size + 10 * 1024 * 1024

                with open(partial_path, mode) as f:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if not chunk:
                            continue

                        f.write(chunk)
                        received += len(chunk)
                        downloaded_size = partial_size + received

                        if downloaded_size >= next_report_size:
                            downloaded_mb = downloaded_size / (1024 * 1024)
                            if total_size:
                                total_mb = total_size / (1024 * 1024)
                                progress = downloaded_size / total_size * 100
                                status = (
                                    f"{downloaded_mb:.0f}/{total_mb:.0f} Mo "
                                    f"({progress:.0f} %)"
                                )
                            else:
                                status = f"{downloaded_mb:.0f} Mo"

                            print(
                                f"\r{filename} : {status}",
                                end="",
                                flush=True
                            )
                            next_report_size += 10 * 1024 * 1024

                if received == 0:
                    raise ValueError(f"Réponse vide pour {filename} : {url}")
                if expected_body_size and received != expected_body_size:
                    raise requests.exceptions.ConnectionError(
                        f"Téléchargement incomplet de {filename} : "
                        f"{received} octets reçus, "
                        f"{expected_body_size} attendus."
                    )

                if total_size and os.path.getsize(partial_path) != total_size:
                    raise requests.exceptions.ConnectionError(
                        f"Taille incomplète pour {filename} : "
                        f"{os.path.getsize(partial_path)} octets sur "
                        f"{total_size}."
                    )

        if filename.endswith(".gz"):
            valid = is_valid_gzip_file(partial_path)
        else:
            valid = os.path.getsize(partial_path) > 0

        if not valid:
            os.remove(partial_path)
            raise InvalidDownloadedFile(f"Fichier téléchargé invalide : {url}")

        os.replace(partial_path, output_path)
        print(f"Téléchargé et vérifié : {filename}")

    except requests.RequestException:
        # Le fichier .part est conservé pour reprendre au prochain lancement.
        raise

def download_lookup(class_name):
    config = get_class_config(class_name)

    os.makedirs(config["data_dir"], exist_ok=True)

    url = config["wdc_url"] + config["lookup"]
    output_path = config["lookup_path"]

    download_file(url, output_path)


def get_class_files(class_name):
    config = get_class_config(class_name)

    if not os.path.exists(config["lookup_path"]):
        raise FileNotFoundError(
            f"Lookup absent pour {class_name} : "
            f"{config['lookup_path']}"
        )

    lookup = pd.read_csv(config["lookup_path"])

    return lookup["file_lookup"].dropna().unique().tolist()


def download_parts(class_name):
    config = get_class_config(class_name)
    files = get_class_files(class_name)
    failures = []
    skipped = []

    for index, filename in enumerate(files, start=1):
        output_path = os.path.join(
            config["data_dir"],
            filename
        )
        url = config["wdc_url"] + filename

        print(f"[{index}/{len(files)}] {filename}")
        invalid_attempts = 0
        for attempt in range(1, 4):
            try:
                download_file(url, output_path)
                break
            except (OSError, ValueError, requests.RequestException) as error:
                if isinstance(error, InvalidDownloadedFile):
                    invalid_attempts += 1
                if attempt < 3:
                    wait_time = 10 * attempt
                    print(
                        f"Échec de {filename} ({error}); nouvelle tentative "
                        f"dans {wait_time}s ({attempt + 1}/3).",
                        flush=True,
                    )
                    time.sleep(wait_time)
                else:
                    if (
                        filename in IGNORABLE_INVALID_PARTS.get(class_name, ())
                        and invalid_attempts == 3
                    ):
                        skipped.append(filename)
                        print(
                            f"ATTENTION : {class_name}/{filename} ignoré après "
                            "3 téléchargements invalides ; résultats incomplets.",
                            flush=True,
                        )
                    else:
                        failures.append((filename, error))
                        print(
                            f"Échec définitif de {filename}: {error}",
                            flush=True,
                        )

    if failures:
        details = "; ".join(
            f"{filename}: {error}" for filename, error in failures
        )
        raise RuntimeError(
            f"{len(failures)} fichier(s) WDC non téléchargé(s) pour "
            f"{class_name}: {details}"
        )
    return skipped


def download_domain_stats(class_name):
    config = get_class_config(class_name)

    filename = f"{class_name}_domain_stats.csv"
    url = config["wdc_url"] + filename
    output_path = os.path.join(
        config["data_dir"],
        filename
    )

    download_file(url, output_path)


def download_marker_path(config):
    return os.path.join(config["data_dir"], ".download_complete.json")


def download_fingerprint(class_name, skipped_parts=()):
    """Empreinte du lookup, de toutes les parts et des stats de domaine."""
    config = get_class_config(class_name)

    if not os.path.exists(config["lookup_path"]):
        return None

    allowed = IGNORABLE_INVALID_PARTS.get(class_name, ())
    skipped = set(skipped_parts)
    if not skipped.issubset(allowed):
        raise ValueError(f"{class_name}: fichiers ignorés non autorisés : {skipped}")
    filenames = get_class_files(class_name)
    if not skipped.issubset(filenames):
        return None
    if any(os.path.exists(os.path.join(config["data_dir"], name)) for name in skipped):
        return None

    paths = [config["lookup_path"]]
    paths += [
        os.path.join(config["data_dir"], filename)
        for filename in filenames if filename not in skipped
    ]
    paths.append(
        os.path.join(config["data_dir"], f"{class_name}_domain_stats.csv")
    )

    extra = json.dumps(sorted(skipped), ensure_ascii=True) if skipped else ""
    return fingerprint(paths, extra=extra)


def validated_skipped_parts(class_name, strict=True):
    """Lit les omissions autorisées uniquement si le téléchargement est validé."""
    config = get_class_config(class_name)
    marker = download_marker_path(config)
    if not os.path.isfile(marker):
        return []
    with open(marker, encoding="utf-8") as stream:
        info = json.load(stream)
    skipped = info.get("skipped_parts", [])
    if not isinstance(skipped, list) or not all(isinstance(name, str) for name in skipped):
        raise ValueError(f"{class_name}: liste de fichiers ignorés invalide")
    if skipped and not is_fresh(marker, download_fingerprint(class_name, skipped)):
        if not strict:
            return []
        raise RuntimeError(f"{class_name}: marqueur de téléchargement partiel invalide")
    return skipped


def download_class(class_name, force=False):
    print("=" * 70)
    print(f"TÉLÉCHARGEMENT : {class_name}")

    config = get_class_config(class_name)
    marker = download_marker_path(config)

    skipped = validated_skipped_parts(class_name, strict=False) if not force else []
    if not force and is_fresh(marker, download_fingerprint(class_name, skipped)):
        print(f"⏭️  {class_name} déjà téléchargé et validé (cache)")
        return

    download_lookup(class_name)
    skipped = download_parts(class_name)
    download_domain_stats(class_name)

    current_fingerprint = download_fingerprint(class_name, skipped)
    if current_fingerprint is None:
        raise RuntimeError(f"{class_name}: téléchargement incomplet ou modifié avant validation")
    mark_done(marker, current_fingerprint, skipped_parts=skipped)
    print(f"✅ {class_name} terminé")


def download_classes(class_names, force=False):
    for class_name in class_names:
        download_class(class_name, force=force)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--classes", nargs="+", required=True)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ignorer le cache et revalider tous les fichiers"
    )
    args = parser.parse_args()

    if len(args.classes) == 1 and args.classes[0].lower() == "all":
        selected_classes = list(CLASSES.keys())
    else:
        selected_classes = args.classes

    download_classes(selected_classes, force=args.force)