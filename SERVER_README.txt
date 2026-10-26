================================================================================
WDC PIPELINE - DEPLOYMENT SERVER
================================================================================

FICHIERS DE DEPLOYMENT:

1. requirements.txt         - Dépendances Python
2. Dockerfile              - Image Docker
3. docker-compose.yml      - Orchestration Docker
4. server_setup.sh         - Setup natif (Linux/Mac)
5. launch_pipeline.py      - Orchestrateur principal avec logs
6. server_config.json      - Configuration serveur
7. wdc-pipeline.service    - Service SystemD (Linux)
8. SERVER_DEPLOYMENT.md    - Guide complet deployment
9. QUICKSTART_SERVER.md    - Guide rapide (5-10 min)

================================================================================
LANCEMENT RAPIDE (3 OPTIONS)
================================================================================

OPTION 1: Docker (Recommandé)
------------------------------
docker-compose up -d
docker-compose logs -f

OPTION 2: Linux Natif
---------------------
bash server_setup.sh
python launch_pipeline.py &

OPTION 3: SystemD Service
-------------------------
bash server_setup.sh
sudo cp wdc-pipeline.service /etc/systemd/system/
sudo systemctl start wdc-pipeline

================================================================================
RESSOURCES MINIMUMS
================================================================================

CPU:        8+ cores
RAM:        32GB minimum
DISK:       500GB SSD
NETWORK:    1Mbps stable (pour downloads)
PYTHON:     3.10+

================================================================================
PIPELINE STEPS (Auto-Executées)
================================================================================

Step 0: Discovery             (~5-10 min)  - Scrape WDC classes
Step 1: Download              (~2-6 hours) - Fetch WDC files
Step 2: Extraction (Parallel) (~12-24 hrs) - Extract types & properties
Step 3: Merge                 (~30-60 min) - Consolidate types
Step 4: Analysis              (~10-20 min) - Compute coherence

TOTAL: ~24-48 hours

================================================================================
MONITORING
================================================================================

Docker:
  docker-compose logs -f
  docker-compose ps
  docker stats

Native:
  tail -f WDC_Analysis/logs/pipeline.log
  top -b -n 1 | grep python
  df -h WDC_Analysis/

SystemD:
  sudo journalctl -u wdc-pipeline -f
  sudo systemctl status wdc-pipeline

================================================================================
CONFIGURATION SERVEUR
================================================================================

server_config.json:
  - workers: Nombre de classes paralleles (default: 4)
  - batch_size: Taille batches SQLite (default: 100000)
  - timeout: Timeout par step (default: 300s)
  - max_retries: Tentatives avant echec (default: 3)

Adapter a votre serveur:
  8GB RAM:   workers=2, batch_size=50000
  16GB RAM:  workers=2, batch_size=75000
  32GB RAM:  workers=4, batch_size=100000
  64GB RAM:  workers=8, batch_size=200000

================================================================================
RESULTATS FINALS
================================================================================

WDC_Analysis/results/ANALYSIS/
  ├─ analysis_report.json      (Complete analysis + formulas)
  ├─ metrics.csv               (Detailed metrics table)
  └─ SUMMARY.txt               (1-page summary)

Contains:
  - Coherence: CH(T, D) ∈ [0, 1]
  - Coverage: CV(T, D) for each type
  - Weights: WT(T) for each type
  - Cross-domain types
  - Top entities by type

================================================================================
TROUBLESHOOTING
================================================================================

Out of Memory:
  → Reduce workers in server_config.json
  → Reduce batch_size

Connection Timeout:
  → Increase timeout in server_config.json
  → Check network connectivity

Disk Full:
  → find WDC_Analysis/data -name "*.part" -delete
  → df -h WDC_Analysis/

Pipeline Interrupted:
  → launch_pipeline.py reprend automatiquement
  → Les checkpoints sont dans extraction_state.sqlite

================================================================================
DOCUMENTATION
================================================================================

README:
  - README_PIPELINE.md          General overview
  - PIPELINE_COMPLETE.md        Complete formalism + implementation
  - ARCHITECTURE.md             6-step architecture
  - FORMALISM.md                Mathematical definitions
  - INDEX.md                    Complete index

Server:
  - SERVER_DEPLOYMENT.md        Detailed deployment guide
  - QUICKSTART_SERVER.md        5-10 min quick start
  - This file:                  SERVER_README.txt

================================================================================
SUPPORT
================================================================================

Logs:              WDC_Analysis/logs/pipeline.log
Config:            server_config.json
Docs:              See DOCUMENTATION section above
Status:            docker-compose ps / systemctl status

================================================================================
VERSION: 1.0 - 2026-10-26
================================================================================
