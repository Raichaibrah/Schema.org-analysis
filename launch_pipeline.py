"""
Orchestre les lots, les extractions et les analyses finales de la pipeline WDC.
"""

import os
import json
import logging
import signal
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime

# Pas de timeout : les classes lourdes (Person, CreativeWork...) peuvent durer
# plusieurs jours. Mettre un nombre de secondes pour réactiver la limite.
STEP_TIMEOUT = None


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


def clean_data_directory_intermediates():
    """Clean intermediate files across the data directory, keeping extracted CSVs."""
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
            if cmd.startswith("python "):
                cmd = f'"{sys.executable}" ' + cmd[len("python "):]
            # Nouveau groupe de processus : au timeout, on tue le shell ET son
            # enfant Python, sinon l'orphelin garde les bases SQLite verrouillées.
            popen_kwargs = {"start_new_session": True} if os.name != "nt" else {}
            proc = subprocess.Popen(
                cmd,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                **popen_kwargs
            )

            try:
                _, stderr = proc.communicate(timeout=STEP_TIMEOUT)
            except subprocess.TimeoutExpired:
                if os.name != "nt":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
                proc.communicate()
                raise

            if proc.returncode == 0:
                logger.info(f"✅ {step_name} - Success")
                return True
            else:
                logger.error(f"❌ {step_name} - Error: {stderr}")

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


def run_extraction_parallel(config, classes, extra_args=""):
    """Run extraction for multiple classes in parallel"""
    logger.info(f"Starting parallel extraction for {len(classes)} classes")
    logger.info(f"Workers: {config['workers']}")
    
    results = {}
    
    with ProcessPoolExecutor(max_workers=config['workers']) as executor:
        futures = {}
        
        for class_name in classes:
            cmd = (
                f"python independent_file_extraction.py "
                f"--class-name {class_name}{extra_args}"
            )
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
    """Main pipeline orchestration - process ALL batches in sequence"""
    os.environ.setdefault(
        "WDC_RESULTS_ROOT",
        os.path.abspath(os.path.join("WDC_Analysis", "results", "independent")),
    )
    logger.info("="*70)
    logger.info("WDC PIPELINE - PER-FILE INDEPENDENT EXTRACTION")
    logger.info(f"Results root: {os.environ['WDC_RESULTS_ROOT']}")
    logger.info("="*70)

    config = load_config()
    logger.info(f"Config: {json.dumps(config, indent=2)}")

    from config import WDC_CLASSES_BATCHES, CLASSES, HEAVY_CLASSES
    from independent_file_extraction import is_extraction_done
    total_batches = len(WDC_CLASSES_BATCHES)

    logger.info(f"Total batches: {total_batches}")
    failed_extractions = []

    for current_batch in range(total_batches):
        batch_classes = WDC_CLASSES_BATCHES[current_batch]
        logger.info(f"\n{'='*70}")
        logger.info(f"BATCH {current_batch+1}/{total_batches}: {batch_classes}")
        logger.info(f"{'='*70}")

        start_time = datetime.now()
        logger.info(f"Start time: {start_time}")

        # Step 0: Discovery (une seule fois au premier batch)
        if current_batch == 0:
            logger.info("\n" + "="*70)
            logger.info("STEP 0: Discovery")
            logger.info("="*70)
            if not run_step("Discovery", "python discover_wdc_classes.py", config['max_retries']):
                logger.error("❌ Discovery failed - aborting")
                return False

        # Classes déjà extraites (cache) : ni téléchargement ni extraction
        pending_classes = [c for c in batch_classes if not is_extraction_done(c)]
        cached_classes = [c for c in batch_classes if c not in pending_classes]
        if cached_classes:
            logger.info(f"⏭️  Déjà extraites (cache) : {cached_classes}")

        logger.info("\n" + "="*70)
        logger.info(f"STEP 1: Download (Batch {current_batch+1}/{total_batches})")
        logger.info("="*70)
        classes_arg = " ".join(pending_classes)
        download_succeeded = not pending_classes or run_step(
            "Download",
            f"python download.py --classes {classes_arg}",
            config["max_retries"],
        )
        if pending_classes and not download_succeeded:
            logger.error(
                "❌ Download failed - skipping extraction to avoid publishing "
                "incomplete class results"
            )

        logger.info("\n" + "="*70)
        logger.info("STEP 2: Extraction (Parallel)")
        logger.info("="*70)

        purge = all(c in HEAVY_CLASSES for c in batch_classes)
        purge_arg = " --purge" if purge else ""
        extraction_results = {c: "✅" for c in cached_classes}

        if not pending_classes:
            pass
        elif not download_succeeded:
            extraction_results.update({c: "❌" for c in pending_classes})
        elif config['parallel']:
            extraction_results.update(
                run_extraction_parallel(config, pending_classes, purge_arg)
            )
        else:
            for class_name in pending_classes:
                cmd = (
                    f"python independent_file_extraction.py "
                    f"--class-name {class_name}{purge_arg}"
                )
                success = run_step(f"Extraction-{class_name}", cmd, config['max_retries'])
                extraction_results[class_name] = "✅" if success else "❌"

        for class_name, status in extraction_results.items():
            if status != "✅":
                continue
            marker = os.path.join(
                CLASSES[class_name]["results_dir"], ".independent_extraction_done.json"
            )
            if os.path.isfile(marker):
                with open(marker, encoding="utf-8") as stream:
                    skipped = json.load(stream).get("skipped_parts", [])
                if skipped:
                    logger.warning(
                        "%s : résultats incomplets, fichiers ignorés : %s",
                        class_name, ", ".join(skipped),
                    )

        failed_extractions.extend(
            name for name, status in extraction_results.items() if status != "✅"
        )

        # Fusion une seule fois, après le dernier batch : elle relit tous les
        # CSV, la refaire à chaque batch serait très coûteux.
        if current_batch == total_batches - 1:
            logger.info("\n" + "="*70)
            logger.info("STEP 3: Merge")
            logger.info("="*70)
            if not run_step(
                "MergeNestedTypes",
                "python aggregate_nested_pipeline.py",
                config['max_retries'],
            ):
                logger.error("❌ Nested type aggregation failed - aborting")
                return False

        clean_data_directory_intermediates()

        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds() / 3600

        logger.info("\n" + "="*70)
        logger.info(f"BATCH {current_batch+1} SUMMARY")
        logger.info("="*70)
        logger.info(f"Extraction results: {extraction_results}")
        logger.info(f"Duration: {duration:.1f} hours")
        logger.info("="*70)

    # Final Analysis (après tous les batches)
    if failed_extractions:
        logger.error(
            f"❌ Extractions échouées : {failed_extractions} - "
            "analyse finale annulée (relancer le pipeline : l'extraction reprend)"
        )
        return False

    logger.info("\n" + "="*70)
    logger.info("STEP 4: FINAL ANALYSIS (All Classes)")
    logger.info("="*70)
    if not run_step("FinalAnalysis", "python analyze_global_types.py", config['max_retries']):
        logger.error("❌ Final analysis failed - aborting")
        return False

    analysis_steps = [
        (
            "NestedCompleteness",
            "python nested_completeness.py --classes all --nested-types",
        ),
        (
            "AvPAndCoverage",
            "python metrics.py --classes all --k 15 --nested-types",
        ),
        (
            "AQS",
            "python aqs.py --classes all --nested-types",
        ),
    ]

    for step_name, command in analysis_steps:
        logger.info("\n" + "="*70)
        logger.info(f"STEP: {step_name}")
        logger.info("="*70)
        if not run_step(step_name, command, config['max_retries']):
            logger.error(f"❌ {step_name} failed - aborting final analysis")
            return False

    logger.info("\n" + "="*70)
    logger.info("✅ ALL BATCHES & METRICS COMPLETE!")
    logger.info("Global metrics: WDC_Analysis/results/global/")
    logger.info("="*70)

    return True


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
