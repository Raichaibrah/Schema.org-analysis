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

RESULTS_DIR = os.path.join(
    WDC_ANALYSIS_DIR,
    "results"
)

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

CLASSES = {
    "Airport": {
        "type": "http://schema.org/Airport",
        "lookup": "Airport_lookup.csv",
        "wdc_folder": "Airport"
    },
    "Hotel": {
        "type": "http://schema.org/Hotel",
        "lookup": "Hotel_lookup.csv",
        "wdc_folder": "Hotel"
    },
    "Book": {
        "type": "http://schema.org/Book",
        "lookup": "Book_lookup.csv",
        "wdc_folder": "Book"
    },
    "City": {
        "type": "http://schema.org/City",
        "lookup": "City_lookup.csv",
        "wdc_folder": "City"
    },
    "CollegeOrUniversity": {
        "type": "http://schema.org/CollegeOrUniversity",
        "lookup": "CollegeOrUniversity_lookup.csv",
        "wdc_folder": "CollegeOrUniversity"
    },
    "Country": {
        "type": "http://schema.org/Country",
        "lookup": "Country_lookup.csv",
        "wdc_folder": "Country"
    },
    "Hospital": {
        "type": "http://schema.org/Hospital",
        "lookup": "Hospital_lookup.csv",
        "wdc_folder": "Hospital"
    },
    "Restaurant": {
        "type": "http://schema.org/Restaurant",
        "lookup": "Restaurant_lookup.csv",
        "wdc_folder": "Restaurant"
    },
    "SportsEvent": {
        "type": "http://schema.org/SportsEvent",
        "lookup": "SportsEvent_lookup.csv",
        "wdc_folder": "SportsEvent"
    },
    "Movie": {
        "type": "http://schema.org/Movie",
        "lookup": "Movie_lookup.csv",
        "wdc_folder": "Movie"
    },
  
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