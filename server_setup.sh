#!/bin/bash
# Server Setup Script for WDC Pipeline
# Usage: bash server_setup.sh

set -e

echo "========================================"
echo "WDC Pipeline - Server Setup"
echo "========================================"

# 1. Check Python version
echo ""
echo "[1/6] Checking Python version..."
python --version || { echo "❌ Python not found"; exit 1; }

# 2. Create directories
echo "[2/6] Creating directories..."
mkdir -p WDC_Analysis/{data,results,logs}
mkdir -p WDC_Analysis/results/{Airport,Hotel,Restaurant,ALL_TYPES,ANALYSIS}
echo "✅ Directories created"

# 3. Install dependencies
echo "[3/6] Installing dependencies..."
pip install --upgrade pip
pip install -r requirements.txt
echo "✅ Dependencies installed"

# 4. Test imports
echo "[4/6] Testing imports..."
python -c "
import pandas as pd
import requests
print('✅ All imports OK')
"

# 5. Check disk space
echo "[5/6] Checking disk space..."
DISK_USAGE=$(df -h WDC_Analysis | awk 'NR==2 {print $4}')
echo "Available space: $DISK_USAGE"

# 6. Create config
echo "[6/6] Creating server config..."
cat > server_config.json << 'JSON'
{
  "server": true,
  "parallel": true,
  "workers": 4,
  "max_retries": 3,
  "timeout": 300,
  "batch_size": 100000,
  "log_level": "INFO",
  "log_file": "WDC_Analysis/logs/pipeline.log"
}
JSON
echo "✅ Server config created"

echo ""
echo "========================================"
echo "✅ Setup Complete!"
echo "========================================"
echo ""
echo "Next steps:"
echo "  1. Configure server_config.json if needed"
echo "  2. Run: python launch_pipeline.py"
echo ""
