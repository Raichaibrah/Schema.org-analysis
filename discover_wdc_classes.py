"""
Découverte automatique des classes WDC disponibles.
Scrape la page stats de Web Data Commons et génère la config.
"""

import re
import requests
import pandas as pd
from config import WDC_BASE_URL


def fetch_wdc_classes():
    """
    Scrape la page stats WDC pour récupérer toutes les classes disponibles.
    https://webdatacommons.org/structureddata/2024-12/stats/schema_org_subsets.html
    """
    url = "https://webdatacommons.org/structureddata/2024-12/stats/schema_org_subsets.html"

    print(f"Récupération de {url}...")
    response = requests.get(url, timeout=30)
    response.raise_for_status()

    # Chercher les liens des lookups dans le HTML
    # Format typique : <a href=".../Airport_lookup.csv">
    pattern = r'href="[^"]*?/([A-Za-z][A-Za-z0-9]+)_lookup\.csv"'

    classes = set()
    for match in re.finditer(pattern, response.text):
        class_name = match.group(1)
        classes.add(class_name)

    return sorted(classes)


def test_class_availability(class_name):
    """
    Teste si une classe est réellement disponible en WDC.
    Vérifie que le lookup_csv existe.
    """
    lookup_url = f"{WDC_BASE_URL}{class_name}/{class_name}_lookup.csv"

    try:
        response = requests.head(lookup_url, timeout=10)
        return response.status_code == 200
    except requests.RequestException:
        return False


def generate_config_dict(classes):
    """
    Génère un dictionnaire de config pour toutes les classes.
    À copier/coller dans config.py
    """
    config = "CLASSES = {\n"

    for class_name in classes:
        config += f'''    "{class_name}": {{
        "type": "http://schema.org/{class_name}",
        "lookup": "{class_name}_lookup.csv",
        "wdc_folder": "{class_name}"
    }},
'''

    config += "}\n"
    return config


def main():
    print("=" * 70)
    print("DÉCOUVERTE DES CLASSES WDC")
    print("=" * 70)

    # Récupérer les classes
    try:
        classes = fetch_wdc_classes()
        print(f"\n✅ {len(classes)} classes trouvées\n")

        for i, cls in enumerate(classes, 1):
            print(f"[{i}/{len(classes)}] {cls}")
    except Exception as e:
        print(f"❌ Erreur lors du scraping : {e}")
        print("\nTentative avec une liste manuelle...")

        # Fallback : liste connue
        classes = [
            "Airport", "Book", "City", "CollegeOrUniversity", "Country",
            "Event", "Hotel", "Hospital", "LocalBusiness", "Movie",
            "NewsArticle", "Organization", "Person", "Place", "Product",
            "Restaurant", "SportsEvent", "WebPage"
        ]

    # Tester les classes (optionnel, lent)
    print("\n" + "=" * 70)
    print("Optionnel : test de disponibilité des classes")
    print("=" * 70)

    available = []
    for i, cls in enumerate(classes, 1):
        status = "✓" if test_class_availability(cls) else "✗"
        print(f"[{i}/{len(classes)}] {status} {cls}")
        if test_class_availability(cls):
            available.append(cls)

    print(f"\n✅ {len(available)}/{len(classes)} classes disponibles en WDC")

    # Générer config
    print("\n" + "=" * 70)
    print("Config à ajouter dans config.py :")
    print("=" * 70)

    config_str = generate_config_dict(available)
    print(config_str)

    # Sauvegarder dans un fichier
    with open("config_all_classes.py", "w") as f:
        f.write(config_str)

    print(f"\n✅ Config complète sauvegardée dans config_all_classes.py")

    return available


if __name__ == "__main__":
    classes = main()
    print(f"\n📊 Résumé : {len(classes)} classes prêtes pour l'extraction")
