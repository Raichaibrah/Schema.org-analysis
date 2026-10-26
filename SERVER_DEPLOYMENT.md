# Déploiement Serveur - Pipeline WDC Analysis

## 🚀 Déploiement Option 1: Docker (Recommandé)

### Prérequis
- Docker 20.10+
- Docker Compose 1.29+
- 32GB RAM (minimum)
- 500GB disque disponible (minimum)

### Installation

```bash
# 1. Cloner le repo sur le serveur
git clone <repo> /opt/wdc-pipeline
cd /opt/wdc-pipeline

# 2. Construire l'image Docker
docker build -t wdc-pipeline:latest .

# 3. Configurer les ressources
# Éditer docker-compose.yml :
# - mem_limit: adapter à la RAM disponible
# - cpus: adapter au nombre de CPU

# 4. Lancer la pipeline
docker-compose up -d

# 5. Suivre les logs
docker-compose logs -f wdc-pipeline
```

### Gestion du Serveur Docker

```bash
# Voir le statut
docker-compose ps

# Arrêter la pipeline (elle reprendra)
docker-compose stop

# Redémarrer
docker-compose restart

# Voir les logs récents
docker-compose logs --tail=100

# Arrêter et nettoyer
docker-compose down
```

---

## 🚀 Déploiement Option 2: Native (Linux/Mac/Windows WSL)

### Prérequis
- Python 3.10+
- 32GB RAM
- 500GB disque

### Installation

```bash
# 1. Cloner le repo
git clone <repo> /opt/wdc-pipeline
cd /opt/wdc-pipeline

# 2. Setup
chmod +x server_setup.sh
bash server_setup.sh

# 3. Vérifier la config
cat server_config.json

# 4. Lancer
python launch_pipeline.py

# 5. Détacher (screen ou tmux)
screen -S wdc-pipeline
# Puis Ctrl+A+D pour détacher

# Pour réattacher plus tard:
screen -r wdc-pipeline
```

### Monitoring

```bash
# Voir les logs en temps réel
tail -f WDC_Analysis/logs/pipeline.log

# Voir l'espace disque
df -h WDC_Analysis/

# Voir l'utilisation RAM
free -h

# Voir les processus Python
ps aux | grep python
```

---

## ⚙️ Configuration Serveur

### `server_config.json`

```json
{
  "server": true,
  "parallel": true,
  "workers": 8,              # Nombre de workers parallèles
  "max_retries": 3,           # Tentatives avant abandon
  "timeout": 300,             # Timeout par étape (secondes)
  "batch_size": 100000,       # Taille des batchs SQLite
  "log_level": "INFO",        # DEBUG, INFO, WARNING
  "log_file": "WDC_Analysis/logs/pipeline.log"
}
```

### Ajustement des Ressources

**Configuration Légère (8 cores, 16GB RAM)**
```json
{
  "workers": 2,
  "batch_size": 50000,
  "timeout": 600
}
```

**Configuration Moyenne (16 cores, 32GB RAM)**
```json
{
  "workers": 4,
  "batch_size": 100000,
  "timeout": 300
}
```

**Configuration Lourde (32+ cores, 64GB+ RAM)**
```json
{
  "workers": 8,
  "batch_size": 200000,
  "timeout": 180
}
```

---

## 📊 Performance Attendue

| Étape | Durée | Notes |
|-------|-------|-------|
| Discovery | 5-10 min | Scrape WDC |
| Download | 2-6 heures | Dépend bande passante |
| Extraction | 12-24 heures | Peut être parallelisé |
| Merge | 30-60 min | Pas parallelisable |
| Analysis | 10-20 min | Rapide |
| **TOTAL** | **24-48 heures** | Estimation avec 8 workers |

---

## 🔧 Troubleshooting

### "Out of Memory"
```bash
# Réduire workers dans server_config.json
"workers": 2  # Au lieu de 8
```

### "Connection timeout"
```bash
# Augmenter timeout
"timeout": 600  # Au lieu de 300
```

### "Disk full"
```bash
# Vérifier l'espace
df -h WDC_Analysis/

# Nettoyer les downloads interrompus
find WDC_Analysis/data -name "*.part" -delete

# Vérifier les logs
du -sh WDC_Analysis/logs/
```

### "Pipeline interruption"
```bash
# launch_pipeline.py reprend automatiquement
# Les C-sets sont sauvegardés dans:
# - WDC_Analysis/results/*/extraction_state.sqlite

# Pour recommencer de zéro:
rm WDC_Analysis/results/*/extraction_state.sqlite
python launch_pipeline.py
```

---

## 📈 Monitoring en Production

### Alertes Recommandées

```yaml
# Prometheus/Alertmanager
- alert: PipelineRunning
  threshold: >8 hours
  
- alert: DiskSpaceLow
  threshold: <50GB free
  
- alert: MemoryUsage
  threshold: >90%
  
- alert: PipelineError
  threshold: Any ERROR in logs
```

### Métriques à Tracker

```bash
# CPU usage
top -b -n 1 | grep "Cpu(s)"

# Memory usage
free -h | grep Mem

# Disk I/O
iostat -x 1

# Network I/O
nethogs -b | grep python
```

---

## 🔐 Configuration de Sécurité

### Firewall
```bash
# Ouvrir port SSH uniquement
sudo ufw allow 22/tcp
sudo ufw enable
```

### Logs
```bash
# Archiver les logs (logrotate)
cat > /etc/logrotate.d/wdc-pipeline << 'ROTATE'
/opt/wdc-pipeline/WDC_Analysis/logs/*.log {
    daily
    rotate 30
    compress
    delaycompress
    notifempty
}
ROTATE
```

### Sauvegardes
```bash
# Backup quotidien des résultats
0 2 * * * rsync -av /opt/wdc-pipeline/WDC_Analysis/results/ /backup/wdc/results/
```

---

## 📞 Support

- Logs: `WDC_Analysis/logs/pipeline.log`
- Docs: `PIPELINE_COMPLETE.md`, `INDEX.md`
- Contact: [your contact info]

---

**Dernière mise à jour:** 2026-10-26
