"""Définit les classes, les lots, les chemins et les paramètres communs du projet."""

from contextlib import contextmanager
import os
import re

STAGE_ROOT = r"."


PROJECT_ROOT = os.path.dirname(
    os.path.abspath(__file__)
)

WDC_ANALYSIS_DIR = os.path.join(
    PROJECT_ROOT,
    "WDC_Analysis"
)

DATA_DIR = os.path.join(
    WDC_ANALYSIS_DIR,
    "data"
)

RESULTS_DIR = os.path.abspath(os.environ.get(
    "WDC_RESULTS_ROOT",
    os.path.join(WDC_ANALYSIS_DIR, "results"),
))

WDC_BASE_URL = (
    "https://data.dws.informatik.uni-mannheim.de/"
    "structureddata/2024-12/quads/classspecific/"
)

SCHEMA_HTTP = "http://schema.org/"
SCHEMA_HTTPS = "https://schema.org/"


def normalize_schema_uri(uri):
    if isinstance(uri, dict):
        uri = uri.get("@id")

    if not isinstance(uri, str) or not uri:
        return None

    if uri.startswith("<") and uri.endswith(">"):
        uri = uri[1:-1]

    for prefix in (SCHEMA_HTTP, SCHEMA_HTTPS):
        if uri.startswith(prefix):
            return f"{SCHEMA_HTTP}{uri[len(prefix):]}"

    # Forme compactée du JSON-LD Schema.org
    if uri.startswith("schema:"):
        return f"{SCHEMA_HTTP}{uri[len('schema:'):]}"

    return None


@contextmanager
def temporarily_disable_ssl_keylogfile():
    ssl_keylogfile = os.environ.pop("SSLKEYLOGFILE", None)
    try:
        yield
    finally:
        if ssl_keylogfile is not None:
            os.environ["SSLKEYLOGFILE"] = ssl_keylogfile


SCHEMA_FILE = os.path.join(
    PROJECT_ROOT,
    "schemaorg-current-https.jsonld"
)

# Toutes les classes Schema.org disponibles dans WDC 2024-12
WDC_CLASSES = [
    "AdministrativeArea", "Airport", "Answer", "Book", "City", "ClaimReview",
    "CollegeOrUniversity", "Continent", "Country", "CreativeWork", "Dataset",
    "EducationalOrganization", "Event", "FAQPage", "GeoCoordinates",
    "GovernmentOrganization", "Hospital", "Hotel", "JobPosting",
    "LakeBodyOfWater", "LandmarksOrHistoricalBuildings", "Language", "Library",
    "LocalBusiness", "Mountain", "Movie", "Museum", "MusicAlbum",
    "MusicRecording", "Organization", "Painting", "Park", "Person", "Place",
    "Product", "QAPage", "Question", "RadioStation", "Recipe", "Restaurant",
    "RiverBodyOfWater", "School", "SearchAction", "ShoppingCenter", "SkiResort",
    "SportsEvent", "SportsTeam", "StadiumOrArena", "TVEpisode",
    "TelevisionStation"
]

# Classes très volumineuses : traitées une par une, avec purge de leurs
# fichiers (parts WDC + bases SQLite) dès l'extraction terminée.
HEAVY_CLASSES = [
    "Answer", "CreativeWork", "Event", "FAQPage", "GeoCoordinates",
    "LocalBusiness", "Organization", "Person", "Product", "Question",
    "SearchAction", "Country", "Place", "Language",
]

# Traiter par batch pour économiser l'espace disque
BATCH_SIZE = 10
_LIGHT_CLASSES = [c for c in WDC_CLASSES if c not in HEAVY_CLASSES]
WDC_CLASSES_BATCHES = [
    _LIGHT_CLASSES[i:i+BATCH_SIZE]
    for i in range(0, len(_LIGHT_CLASSES), BATCH_SIZE)
] + [[c] for c in WDC_CLASSES if c in HEAVY_CLASSES]

# Générer les configs automatiquement (seulement pour le batch actif)
# Voir CURRENT_BATCH en bas du fichier
CLASSES = {
    class_name: {
        "type": f"{SCHEMA_HTTP}{class_name}",
        "lookup": f"{class_name}_lookup.csv",
        "wdc_folder": class_name
    }
    for class_name in WDC_CLASSES
}

def get_class_config(class_name):
    """Return config for known classes or derive standard WDC paths."""
    if class_name in CLASSES:
        return CLASSES[class_name]

    if not isinstance(class_name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", class_name):
        raise ValueError(f"Nom de classe Schema.org invalide : {class_name!r}")

    config = {
        "type": f"{SCHEMA_HTTP}{class_name}",
        "lookup": f"{class_name}_lookup.csv",
        "wdc_folder": class_name,
        "data_dir": os.path.join(DATA_DIR, class_name),
        "results_dir": os.path.join(RESULTS_DIR, class_name),
    }
    config["lookup_path"] = os.path.join(config["data_dir"], config["lookup"])
    config["wdc_url"] = WDC_BASE_URL + class_name + "/"
    CLASSES[class_name] = config
    return config

for class_name, config in CLASSES.items():
    config["data_dir"] = os.path.join(DATA_DIR, class_name)
    config["results_dir"] = os.path.join(RESULTS_DIR, class_name)
    config["lookup_path"] = os.path.join(
        config["data_dir"],
        config["lookup"]
    )
    config["wdc_url"] = WDC_BASE_URL + config["wdc_folder"] + "/"

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(RESULTS_DIR, exist_ok=True)