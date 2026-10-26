"""
Server Launch Script - Parallel Pipeline Execution
"""

import os
import json
import logging
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime


# Setup logging
LOG_DIR = "WDC_Analysis/logs"
os.makedirs(LOG_DIR, exist_ok=True)

log_file = os.path.join(LOG_DIR, "pipeline.log")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def load_config():
    """Load server configuration"""
    config_path = "server_config.json"
    
    if not os.path.exists(config_path):
        logger.warning("No server_config.json found, using defaults")
        return {
            "server": True,
            "parallel": True,
            "workers": 4,
            "max_retries": 3,
            "timeout": 300,
            "batch_size": 100000,
            "log_level": "INFO"
        }
    
    with open(config_path) as f:
        return json.load(f)


def run_step(step_name, cmd, max_retries=3):
    """Execute a pipeline step with retries"""
    for attempt in range(1, max_retries + 1):
        logger.info(f"[{step_name}] Attempt {attempt}/{max_retries}")
        
        try:
            result = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=3600  # 1 hour timeout
            )
            
            if result.returncode == 0:
                logger.info(f"✅ {step_name} - Success")
                return True
            else:
                logger.error(f"❌ {step_name} - Error: {result.stderr}")
                
        except subprocess.TimeoutExpired:
            logger.error(f"❌ {step_name} - Timeout")
        except Exception as e:
            logger.error(f"❌ {step_name} - Exception: {e}")
        
        if attempt < max_retries:
            wait_time = 60 * attempt
            logger.info(f"Retrying in {wait_time}s...")
            time.sleep(wait_time)
    
    logger.error(f"❌ {step_name} - Failed after {max_retries} attempts")
    return False


def run_extraction_parallel(config, classes):
    """Run extraction for multiple classes in parallel"""
    logger.info(f"Starting parallel extraction for {len(classes)} classes")
    logger.info(f"Workers: {config['workers']}")
    
    results = {}
    
    with ProcessPoolExecutor(max_workers=config['workers']) as executor:
        futures = {}
        
        for class_name in classes:
            cmd = f"python extraction.py --classes {class_name} --nested --db"
            future = executor.submit(run_step, f"Extraction-{class_name}", cmd, config['max_retries'])
            futures[future] = class_name
        
        for future in as_completed(futures):
            class_name = futures[future]
            try:
                success = future.result()
                results[class_name] = "✅" if success else "❌"
                logger.info(f"Extraction-{class_name}: {results[class_name]}")
            except Exception as e:
                results[class_name] = "❌"
                logger.error(f"Extraction-{class_name}: Exception - {e}")
    
    return results


def main():
    """Main pipeline orchestration"""
    logger.info("="*70)
    logger.info("WDC PIPELINE - SERVER EXECUTION")
    logger.info("="*70)
    
    config = load_config()
    logger.info(f"Config: {json.dumps(config, indent=2)}")
    
    start_time = datetime.now()
    logger.info(f"Start time: {start_time}")
    
    # Step 0: Discovery
    logger.info("\n" + "="*70)
    logger.info("STEP 0: Discovery")
    logger.info("="*70)
    if not run_step("Discovery", "python discover_wdc_classes.py", config['max_retries']):
        logger.error("❌ Discovery failed - aborting")
        return False
    
    # Step 1: Download
    logger.info("\n" + "="*70)
    logger.info("STEP 1: Download")
    logger.info("="*70)
    if not run_step("Download", "python download.py --classes all", config['max_retries']):
        logger.warning("⚠️ Download had issues - continuing")
    
    # Step 2: Extraction (Parallel)
    logger.info("\n" + "="*70)
    logger.info("STEP 2: Extraction (Parallel)")
    logger.info("="*70)
    
    from config import CLASSES
    classes = list(CLASSES.keys())
    
    if config['parallel']:
        extraction_results = run_extraction_parallel(config, classes)
    else:
        extraction_results = {}
        for class_name in classes:
            cmd = f"python extraction.py --classes {class_name} --nested --db"
            success = run_step(f"Extraction-{class_name}", cmd, config['max_retries'])
            extraction_results[class_name] = "✅" if success else "❌"
    
    # Step 3: Merge
    logger.info("\n" + "="*70)
    logger.info("STEP 3: Merge Nested Types")
    logger.info("="*70)
    if not run_step("Merge", "python merge_nested_types.py", config['max_retries']):
        logger.warning("⚠️ Merge had issues")
    
    # Step 4: Analysis
    logger.info("\n" + "="*70)
    logger.info("STEP 4: Analysis (C-Sets)")
    logger.info("="*70)
    if not run_step("Analysis", "python main.py", config['max_retries']):
        logger.warning("⚠️ Analysis had issues")
    
    # Summary
    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds() / 3600
    
    logger.info("\n" + "="*70)
    logger.info("PIPELINE SUMMARY")
    logger.info("="*70)
    logger.info(f"Start: {start_time}")
    logger.info(f"End: {end_time}")
    logger.info(f"Duration: {duration:.1f} hours")
    logger.info(f"Extraction results: {extraction_results}")
    logger.info(f"Results: WDC_Analysis/results/ANALYSIS/")
    logger.info("="*70)
    
    return True


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
