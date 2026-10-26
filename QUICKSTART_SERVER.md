# QuickStart - Serveur

## Option 1: Docker (5 min)

```bash
# 1. Prérequis: Docker installed
docker --version

# 2. Build & Run
git clone <repo> && cd <repo>
docker-compose up -d

# 3. Monitor
docker-compose logs -f
```

**Résultats dans:** `WDC_Analysis/results/ANALYSIS/`

---

## Option 2: Linux Natif (10 min)

```bash
# 1. Setup
bash server_setup.sh

# 2. Configuration optionnelle
nano server_config.json

# 3. Lancer
python launch_pipeline.py &

# 4. Détacher de la session
disown
```

**Logs:** `WDC_Analysis/logs/pipeline.log`

---

## Option 3: SystemD Service (Linux)

```bash
# 1. Setup
bash server_setup.sh

# 2. Install service
sudo cp wdc-pipeline.service /etc/systemd/system/
sudo systemctl daemon-reload

# 3. Start
sudo systemctl start wdc-pipeline
sudo systemctl enable wdc-pipeline  # Auto-start

# 4. Monitor
sudo journalctl -u wdc-pipeline -f
```

---

## Vérifier le Status

```bash
# CPU/Memory
top -b -n 1 | grep python

# Disk
df -h WDC_Analysis/

# Logs
tail -f WDC_Analysis/logs/pipeline.log
```

---

## Arrêter/Reprendre

```bash
# Docker
docker-compose stop     # Pause (données sauvegardées)
docker-compose restart  # Reprend

# Native
pkill -f launch_pipeline
python launch_pipeline.py  # Reprend depuis le dernier checkpoint
```

---

## Configuration Ressources

Éditer `server_config.json`:

```json
{
  "workers": 4,        # Augmenter pour paralléliser
  "batch_size": 100000 # Réduire si RAM insuffisant
}
```

---

## Résultats Finaux

```
WDC_Analysis/results/ANALYSIS/
├─ analysis_report.json     # Formules + stats
├─ metrics.csv              # Tableau détaillé
└─ SUMMARY.txt              # Résumé 1 page
```

---

⏱️ **Durée totale:** ~24-48 heures (dépend serveur)
