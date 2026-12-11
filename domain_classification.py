"""Essai non abouti de classification des domaines avec l'API Gemini.

Son utilisation dépend du modèle choisi et des crédits, quotas et limites
disponibles pour le compte API.
"""

import argparse
import getpass
import json
import os
import random
import sys
import time

os.environ.pop("SSLKEYLOGFILE", None)

import httpx
import pandas as pd
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from config import CLASSES, get_class_config, temporarily_disable_ssl_keylogfile
from download import download_domain_stats


MODEL = "gemini-3.8-flash"
REQUEST_TIMEOUT_MS = 180_000
MAX_RETRIES = 8

def generate_with_retry(client, **kwargs):
    """Relance les appels Gemini après une erreur temporaire."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return client.models.generate_content(**kwargs)

        except (genai_errors.APIError, httpx.TimeoutException) as exc:
            code = getattr(exc, "code", None)

            retryable = (
                isinstance(exc, httpx.TimeoutException)
                or code in (429, 500, 503, 504)
            )

            # Quota journalier épuisé : relancer ne sert à rien et consomme du quota
            if "PerDay" in str(exc):
                print(
                    "Quota journalier Gemini épuisé : réessayez plus tard "
                    "(le message d'erreur indique le délai) ou changez de "
                    "clé/projet, ou activez la facturation.",
                    flush=True
                )
                raise

            if not retryable or attempt == MAX_RETRIES:
                print(
                    f"Échec Gemini après {attempt} tentative(s) : {exc}",
                    flush=True
                )
                raise

            wait = min(10 * 2 ** (attempt - 1), 120)
            wait += random.uniform(0, 3)

            print(
                f"Gemini indisponible ({code}), "
                f"tentative {attempt}/{MAX_RETRIES}, "
                f"nouvel essai dans {wait:.1f} s...",
                flush=True
            )

            time.sleep(wait)

SAMPLE_SIZE = 300
BATCH_SIZE = 300
SINGLE_REQUEST_MAX_DOMAINS = 0


def get_client():
    api_key = (
        os.environ.get("GEMINI_API_KEY")
        or os.environ.get("GOOGLE_API_KEY")
    )

    if not api_key:
        if not sys.stdin.isatty():
            raise RuntimeError(
                "Clé API Gemini absente. Définissez GEMINI_API_KEY "
                "ou lancez le script dans un terminal interactif "
                "pour saisir la clé."
            )

        api_key = getpass.getpass(
            "Clé API Gemini (saisie masquée) : "
        ).strip()

    if not api_key:
        raise ValueError(
            "La clé API Gemini ne peut pas être vide."
        )

    with temporarily_disable_ssl_keylogfile():
        return genai.Client(
            api_key=api_key,
            http_options=genai_types.HttpOptions(
                timeout=REQUEST_TIMEOUT_MS
            )
        )


def get_domain_stats_path(class_name):
    config = get_class_config(class_name)

    candidates = [
        os.path.join(
            config["data_dir"],
            f"{class_name}_domain_stats.csv"
        ),
        os.path.join(
            config["data_dir"],
            "domain_stats.csv"
        )
    ]

    for path in candidates:
        if os.path.exists(path):
            return path

    download_domain_stats(class_name)

    downloaded_path = candidates[0]
    if not os.path.exists(downloaded_path):
        raise FileNotFoundError(
            f"domain_stats.csv absent pour {class_name} "
            f"après téléchargement : {downloaded_path}"
        )

    return downloaded_path


def get_taxonomy_path(class_name):
    return os.path.join(
        get_class_config(class_name)["results_dir"],
        "taxonomy.json"
    )


def get_classified_path(class_name):
    return os.path.join(
        get_class_config(class_name)["results_dir"],
        "domain_stats_classified.csv"
    )


def load_domains(class_name):
    path = get_domain_stats_path(class_name)
    df = pd.read_csv(path, sep="\t")

    if "Domain" not in df.columns:
        raise ValueError(
            f"Colonne 'Domain' absente dans {path}"
        )

    df = df.dropna(
        subset=["Domain"]
    ).copy()

    df["Domain"] = (
        df["Domain"]
        .astype(str)
        .str.strip()
    )

    df = df[
        df["Domain"] != ""
    ]

    return df


def sample_domains(df, sample_size):
    domains = (
        df["Domain"]
        .drop_duplicates()
        .tolist()
    )

    if len(domains) <= sample_size:
        return domains

    random.seed(42)

    return random.sample(
        domains,
        sample_size
    )


def generate_taxonomy(
    client,
    class_name,
    domains
):
    domain_text = "\n".join(
        f"- {domain}"
        for domain in domains
    )

    prompt = f"""
You are designing a taxonomy of website-domain families
for a research study about Schema.org data.

The Schema.org class being analyzed is: {class_name}.

Below is a sample of website domains associated with this class.

IMPORTANT:
- Analyze ONLY the domain names.
- Do NOT infer categories from traffic, entity counts,
  number of quads, RDF properties, or any other statistics.
- The taxonomy must describe the semantic nature of the websites
  represented by the domains.
- Create approximately 8 to 15 meaningful families.
- Families should be specific to the Schema.org class.
- Avoid excessively generic categories.
- Include a fallback family named exactly:
  "Autres & Non spécialisés"
- Families must be mutually understandable and reasonably distinct.
- Do not create a family for every individual website.

Domains:

{domain_text}
"""

    print(
        f"Appel Gemini ({MODEL}) pour la taxonomie, "
        f"délai max {REQUEST_TIMEOUT_MS // 1000} s...",
        flush=True
    )

    response = generate_with_retry(
        client,
        model=MODEL,
        contents=prompt,
        config={
            "response_mime_type": "application/json",
            "response_schema": {
                "type": "object",
                "properties": {
                    "families": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {
                                    "type": "string"
                                },
                                "description": {
                                    "type": "string"
                                }
                            },
                            "required": [
                                "name",
                                "description"
                            ]
                        }
                    }
                },
                "required": [
                    "families"
                ]
            }
        }
    )

    result = json.loads(
        response.text
    )

    return result["families"]


def save_taxonomy(
    class_name,
    families
):
    output_path = get_taxonomy_path(
        class_name
    )

    os.makedirs(
        os.path.dirname(output_path),
        exist_ok=True
    )

    taxonomy = {
        "class": class_name,
        "families": families
    }

    with open(
        output_path,
        "w",
        encoding="utf-8"
    ) as f:
        json.dump(
            taxonomy,
            f,
            ensure_ascii=False,
            indent=2
        )

    print(
        f"Taxonomie sauvegardée : {output_path}"
    )


def load_taxonomy(class_name):
    path = get_taxonomy_path(
        class_name
    )

    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Taxonomie absente : {path}"
        )

    with open(
        path,
        "r",
        encoding="utf-8"
    ) as f:
        taxonomy = json.load(f)

    return taxonomy["families"]


def classify_batch(
    client,
    class_name,
    domains,
    families
):
    family_text = "\n".join(
        f"- {family['name']}: "
        f"{family['description']}"
        for family in families
    )

    domain_text = "\n".join(
        f"- {domain}"
        for domain in domains
    )

    family_names = [
        family["name"]
        for family in families
    ]

    prompt = f"""
Classify website domains for the Schema.org class:
{class_name}

Use ONLY the domain names to determine the classification.

Do NOT use:
- traffic or popularity
- entity counts
- RDF statistics
- number of quads
- Schema.org property density
- any information other than the domain name itself

You MUST assign exactly one family to each domain.

Available families:

{family_text}

Allowed family names:
{family_names}

Domains:

{domain_text}
"""

    response = generate_with_retry(
        client,
        model=MODEL,
        contents=prompt,
        config={
            "response_mime_type": "application/json",
            "response_schema": {
                "type": "object",
                "properties": {
                    "classifications": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "domain": {
                                    "type": "string"
                                },
                                "family": {
                                    "type": "string",
                                    "enum": family_names
                                }
                            },
                            "required": [
                                "domain",
                                "family"
                            ]
                        }
                    }
                },
                "required": [
                    "classifications"
                ]
            }
        }
    )

    return json.loads(
        response.text
    )["classifications"]


def classify_domains(
    class_name
):
    client = get_client()
    source_path = get_domain_stats_path(class_name)
    df = load_domains(class_name)
    domains = df["Domain"].drop_duplicates().tolist()
    domain_set = set(domains)
    classifications = {}

    if len(domains) <= SINGLE_REQUEST_MAX_DOMAINS:
        print(
            f"Envoi du fichier complet à Gemini pour une classification unique "
            f"({len(domains):,} domaines, modèle {MODEL})...",
            flush=True
        )

        with open(source_path, "r", encoding="utf-8") as f:
            source_content = f.read()

        prompt = f"""
For the Schema.org class {class_name}, create a taxonomy of approximately
8 to 15 meaningful website-domain families, then classify every distinct
website domain in the complete domain statistics file provided below.

Base the taxonomy and each classification ONLY on the value in the Domain
column. Ignore all other columns and values, including entity counts, quad
counts, and Properties and Density. Assign exactly one generated family to
every distinct domain and return each domain exactly as it appears in the file.
Include a fallback family named exactly "Autres & Non spécialisés".

Complete domain statistics file (tab-separated):
```text
{source_content}
```
"""
        response = generate_with_retry(
            client,
            model=MODEL,
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "response_schema": {
                    "type": "object",
                    "properties": {
                        "families": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string"},
                                    "description": {"type": "string"}
                                },
                                "required": ["name", "description"]
                            }
                        },
                        "classifications": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "domain": {"type": "string"},
                                    "family": {"type": "string"}
                                },
                                "required": ["domain", "family"]
                            }
                        }
                    },
                    "required": ["families", "classifications"]
                }
            }
        )

        result = json.loads(response.text)
        families = result["families"]
        family_names = {family["name"] for family in families}
        fallback = "Autres & Non spécialisés"
        if fallback not in family_names:
            raise ValueError(
                f"La taxonomie Gemini ne contient pas la famille de repli "
                f"obligatoire : {fallback}"
            )

        for item in result["classifications"]:
            domain = item["domain"]
            family = item["family"]
            if domain not in domain_set:
                raise ValueError(
                    f"Gemini a renvoyé un domaine absent du fichier : {domain}"
                )
            if domain in classifications:
                raise ValueError(
                    f"Gemini a classé plusieurs fois le domaine : {domain}"
                )
            if family not in family_names:
                raise ValueError(
                    f"Gemini a utilisé une famille absente de sa taxonomie : "
                    f"{family}"
                )
            classifications[domain] = family

        save_taxonomy(class_name, families)
    else:
        print(
            f"{len(domains):,} domaines : classification par lots de "
            f"{BATCH_SIZE} pour respecter les limites de requête Gemini.",
            flush=True
        )

        taxonomy_path = get_taxonomy_path(class_name)
        if os.path.exists(taxonomy_path):
            families = load_taxonomy(class_name)
        else:
            sample = sample_domains(df, SAMPLE_SIZE)
            print(
                f"Taxonomie absente : génération à partir de "
                f"{len(sample):,} domaines échantillonnés...",
                flush=True
            )
            families = generate_taxonomy(
                client,
                class_name,
                sample
            )
            save_taxonomy(class_name, families)

        for start in range(0, len(domains), BATCH_SIZE):
            batch = domains[start:start + BATCH_SIZE]
            print(
                f"[{start + 1}/{len(domains)}] "
                f"Classification des domaines (lot de {len(batch)}, "
                f"délai max {REQUEST_TIMEOUT_MS // 1000} s)...",
                flush=True
            )

            t0 = time.time()
            result = classify_batch(
                client,
                class_name,
                batch,
                families
            )
            print(f"    réponse reçue en {time.time() - t0:.0f} s", flush=True)

            for item in result:
                domain = item["domain"]
                family = item["family"]
                if domain in batch:
                    classifications[domain] = family

    missing = domain_set - classifications.keys()
    if missing:
        print(
            f"Attention : Gemini n'a pas renvoyé {len(missing):,} domaine(s). "
            "Ils sont affectés à la famille de repli.",
            flush=True
        )

    classified = df.copy()
    classified["Famille"] = classified["Domain"].map(classifications)
    classified["Famille"] = classified["Famille"].fillna(
        "Autres & Non spécialisés"
    )

    output_path = get_classified_path(class_name)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    classified.to_csv(output_path, index=False)

    print(f"Classification sauvegardée : {output_path}")
    print(f"Domaines : {len(domains):,}")
    print(f"Familles : {classified['Famille'].nunique()}")

def build_taxonomy(
    class_name,
    sample_size
):
    client = get_client()

    df = load_domains(
        class_name
    )

    domains = sample_domains(
        df,
        sample_size
    )

    print(
        f"Domaines disponibles : "
        f"{df['Domain'].nunique():,}"
    )

    print(
        f"Échantillon envoyé à Gemini : "
        f"{len(domains):,}"
    )

    families = generate_taxonomy(
        client,
        class_name,
        domains
    )

    print(
        "\nTaxonomie proposée :"
    )

    for family in families:
        print(
            f"- {family['name']} : "
            f"{family['description']}"
        )

    save_taxonomy(
        class_name,
        families
    )


def process_classes(
    class_names,
    mode,
    sample_size
):
    for class_name in class_names:
        print("=" * 70)
        print(
            f"{class_name}"
        )

        if mode == "taxonomy":
            build_taxonomy(
                class_name,
                sample_size
            )

        elif mode == "classify":
            classify_domains(
                class_name
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--classes",
        nargs="+",
        required=True
    )

    parser.add_argument(
        "--mode",
        choices=[
            "taxonomy",
            "classify"
        ],
        required=True
    )

    parser.add_argument(
        "--sample-size",
        type=int,
        default=SAMPLE_SIZE
    )

    parser.add_argument(
        "--model",
        default=MODEL,
        help="Modèle Gemini à utiliser"
    )

    args = parser.parse_args()

    MODEL = args.model

    if (
        len(args.classes) == 1
        and args.classes[0].lower() == "all"
    ):
        selected_classes = list(
            CLASSES.keys()
        )
    else:
        selected_classes = args.classes

    process_classes(
        selected_classes,
        args.mode,
        args.sample_size
    )