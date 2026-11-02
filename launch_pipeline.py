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


def load_batch_state():
    """Load current batch number"""
    state_file = "WDC_Analysis/batch_state.json"
    if os.path.exists(state_file):
        with open(state_file) as f:
            return json.load(f).get("current_batch", 0)
    return 0


def save_batch_state(batch_num):
    """Save current batch number"""
    os.makedirs("WDC_Analysis", exist_ok=True)
    state_file = "WDC_Analysis/batch_state.json"
    with open(state_file, "w") as f:
        json.dump({"current_batch": batch_num}, f)


def clean_batch_data():
    """Clean intermediate files but KEEP extracted CSVs"""
    logger.info("Cleaning batch intermediate files...")
    try:
        # Remove incomplete downloads
        subprocess.run(
            "find WDC_Analysis/data -name '*.part' -delete",
            shell=True, check=False
        )
        # Remove temporary SQLite files
        subprocess.run(
            "find WDC_Analysis/data -name '*.db' -delete",
            shell=True, check=False
        )
        # KEEP all CSVs from EXTRACTION/ for final merge
        logger.info("✅ Cleanup complete (CSVs preserved for final merge)")
    except Exception as e:
        logger.warning(f"Cleanup error: {e}")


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
    """Main pipeline orchestration - process by batch"""
    logger.info("="*70)
    logger.info("WDC PIPELINE - SERVER EXECUTION (BATCH MODE)")
    logger.info("="*70)

    config = load_config()
    logger.info(f"Config: {json.dumps(config, indent=2)}")

    # Load batch state
    from config import WDC_CLASSES_BATCHES, CLASSES
    current_batch = load_batch_state()
    total_batches = len(WDC_CLASSES_BATCHES)

    logger.info(f"Batch {current_batch+1}/{total_batches}")

    if current_batch >= total_batches:
        logger.info("="*70)
        logger.info("FINAL MERGE & ANALYSIS (All Batches Complete)")
        logger.info("="*70)

        # Final merge of all batches
        logger.info("\nSTEP: Final Merge")
        if not run_step("FinalMerge", "python merge_nested_types.py", config['max_retries']):
            logger.warning("⚠️ Final merge had issues")

        # Final analysis
        logger.info("\nSTEP: Final Analysis")
        if not run_step("FinalAnalysis", "python main.py", config['max_retries']):
            logger.warning("⚠️ Final analysis had issues")

        logger.info("\n" + "="*70)
        logger.info("✅ ALL BATCHES & FINAL ANALYSIS COMPLETE!")
        logger.info(f"Results: WDC_Analysis/results/ANALYSIS/")
        logger.info("="*70)
        return True

    batch_classes = WDC_CLASSES_BATCHES[current_batch]
    logger.info(f"Processing batch: {batch_classes}")

    start_time = datetime.now()
    logger.info(f"Start time: {start_time}")

    # Step 0: Discovery
    logger.info("\n" + "="*70)
    logger.info("STEP 0: Discovery")
    logger.info("="*70)
    if not run_step("Discovery", "python discover_wdc_classes.py", config['max_retries']):
        logger.error("❌ Discovery failed - aborting")
        return False

    # Step 1: Download (for current batch only)
    logger.info("\n" + "="*70)
    logger.info(f"STEP 1: Download (Batch {current_batch+1}/{total_batches})")
    logger.info("="*70)
    classes_arg = " ".join(batch_classes)
    if not run_step("Download", f"python download.py --classes {classes_arg}", config['max_retries']):
        logger.warning("⚠️ Download had issues - continuing")

    # Step 2: Extraction (Parallel)
    logger.info("\n" + "="*70)
    logger.info("STEP 2: Extraction (Parallel)")
    logger.info("="*70)

    if config['parallel']:
        extraction_results = run_extraction_parallel(config, batch_classes)
    else:
        extraction_results = {}
        for class_name in batch_classes:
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

    # Clean batch data
    clean_batch_data()

    # Save next batch
    save_batch_state(current_batch + 1)

    # Summary
    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds() / 3600

    logger.info("\n" + "="*70)
    logger.info("BATCH SUMMARY")
    logger.info("="*70)
    logger.info(f"Batch {current_batch+1}/{total_batches}: Complete")
    logger.info(f"Extraction results: {extraction_results}")
    logger.info(f"Results: WDC_Analysis/results/ANALYSIS/")
    logger.info(f"Duration: {duration:.1f} hours")

    if current_batch + 1 < total_batches:
        logger.info(f"\n⏳ Batch {current_batch+2}/{total_batches} will run next")
        logger.info("Relaunch the pipeline to process the next batch")
    else:
        logger.info("\n✅ ALL BATCHES COMPLETED!")

    logger.info("="*70)

    return True


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
