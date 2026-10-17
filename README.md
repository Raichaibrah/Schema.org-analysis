# Analyse Schema.org / WDC

Ce projet contient les scripts Python utilisés pour analyser les données WebDataCommons (WDC) selon les classes Schema.org.

Le pipeline permet de télécharger les données, de construire les C-Sets, de calculer les métriques (coverage, AvP, etc.), de générer les UpSet plots, de calculer la complétude imbriquée et d'analyser les domaines par familles à l'aide de Gemini.

## Prérequis

- Python 3.10 ou supérieur (testé avec Anaconda).
- Les dépendances du projet :

```powershell
pip install -r requirements.txt
```

Pour la classification des domaines, une clé API Gemini est nécessaire. Elle peut être définie dans PowerShell :

```powershell
$env:GEMINI_API_KEY = "VOTRE_CLE_API"
```

Le script utilise `GEMINI_API_KEY`, ou `GOOGLE_API_KEY` si la première variable n'est pas définie.

## Lancer le pipeline

Les commandes sont à exécuter depuis le dossier contenant `main.py`.

**Toutes les classes :**

```powershell
python main.py --classes all
```

**Une seule classe :**

```powershell
python main.py --classes Airport
```

**Téléchargement et classification uniquement :**

```powershell
python main.py --classes ClaimReview --skip-csets --skip-metrics --skip-upset --skip-nested-completeness --skip-families --skip-aqs
```

**Refaire l'analyse par familles sans relancer les étapes précédentes :**

```powershell
python main.py --classes all --skip-download --skip-csets --skip-metrics --skip-upset --skip-nested-completeness --skip-classification --skip-aqs
```

**Générer uniquement les UpSet plots :**

```powershell
python main.py --classes all --skip-download --skip-csets --skip-metrics --skip-nested-completeness --skip-classification --skip-families --skip-aqs
```

Pour enregistrer une copie des figures dans un autre dossier :

```powershell
$env:UPSET_EXPORT_DIR = "C:\path\to\UpSet_plots"
python main.py --classes Airport --skip-download --skip-csets --skip-metrics --skip-nested-completeness --skip-classification --skip-families --skip-aqs
```

## Résultats

Les fichiers sont enregistrés dans les dossiers suivants :

- `WDC_Analysis/data/` : données téléchargées et fichiers intermédiaires.
- `WDC_Analysis/results/` : résultats par classe.
- `WDC_Analysis/results/global/` : résultats globaux.