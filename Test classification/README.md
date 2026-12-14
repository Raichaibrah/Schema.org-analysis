# Test de classification de domaines

Ce dossier regroupe les données utilisées pour l'étude de classification de domaines, les résultats obtenus et les scripts Python associés.

## Données et résultats

- `Classification book gemini meta.csv` : classifications des domaines du corpus Book produites par Gemini et Meta.
- `Museum_lookup_classification_personnelle.csv` : classifications des domaines du corpus Museum, avec la colonne de référence et les prédictions de Gemini, Meta et Claude.
- `domains_scraped.csv` : résultats du scraping de domaines, avec les informations extraites des pages web.
- `Airport scrapped domains.xlsx` : résultats de scraping concernant les domaines de la catégorie Airport.
- `comparaison airport claude gemini meta.xlsx` : comparaison de classifications pour les domaines Airport.
- `Rapport_classification.pdf` : rapport de synthèse de l'étude de classification.

Le dossier `Resultats analyse Book` contient les résultats de la comparaison Gemini/Meta :

- domaines en accord et en désaccord ;
- fréquences des catégories ;
- principaux couples de désaccord ;
- désaccords directionnels ;
- matrice de comparaison ;
- analyse complète des désaccords.

## Scripts Python

- `domain_scrapping.py` : visite les domaines fournis en entrée, extrait le contenu de la page d'accueil et de quelques pages internes, puis exporte les résultats par domaine et par page.
- `script_etude_classification_book.py` : compare les classifications Gemini et Meta du corpus Book et génère les fichiers du dossier `Resultats analyse Book`.
- `results_classification_museum.py` : compare les classifications Gemini, Meta et Claude à une classification de référence et calcule les métriques, les matrices de confusion et les taux de conformité.
- `requirements.txt` : liste les bibliothèques Python nécessaires.

Les scripts acceptent les chemins des fichiers en arguments. Pour connaître les options disponibles :

```powershell
python .\domain_scrapping.py --help
python .\script_etude_classification_book.py --help
python .\results_classification_museum.py --help
```
