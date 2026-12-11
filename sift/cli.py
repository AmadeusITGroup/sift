"""
SIFT Command Line Interface
==========================

CLI module for SIFT (Smart Intelligent Finding Triaging) tool.
"""

import os
import json
import argparse
import logging
import time
from pathlib import Path
from statistics import median
from typing import Dict, List

from . import __version__
from .config import ConfigLoader
from .analyzer import Analyzer, create_analyzer
from .exceptions import AnalyzerConnectionError, ConfigurationError, SIFTError

logger = logging.getLogger('sift.cli')


def process_prompts_directory(
    prompts_dir: str,
    output_dir: str,
    analyzer: Analyzer,
    verbose: bool = False,
) -> Dict:
    """
    Process all prompt files in a directory.
    
    Args:
        prompts_dir (str): Directory containing .prompt files
        output_dir (str): Directory to save analysis results
        analyzer (Analyzer): Analyzer instance
        verbose (bool): Whether to show verbose output
        
    Returns:
        dict: Summary of processing results including true/false positives counts
    """
    # Ensure output directory exists
    os.makedirs(output_dir, exist_ok=True)
    
    # Find all prompt files
    prompt_files = []
    for file in os.listdir(prompts_dir):
        if file.endswith('.prompt'):
            prompt_files.append(file)
    
    if not prompt_files:
        logger.warning(f"No .prompt files found in directory: {prompts_dir}")
        return {
            "total": 0,
            "success": 0,
            "errors": 0,
            "true_positives": 0,
            "false_positives": 0,
            "unknown": 0,
        }
    
    logger.info(f"Found {len(prompt_files)} prompt files to process")
    
    results = {
        "total": len(prompt_files),
        "success": 0,
        "errors": 0,
        "true_positives": 0,
        "false_positives": 0,
        "unknown": 0,
        # Performance metrics (collected for every successful analysis so the
        # LLM and decision engines can be compared on equal footing).
        "engine": analyzer.engine_name,
        "backend": analyzer.backend_name,
        "model_name": analyzer.model_name,
        "durations": [],  # type: List[float]
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
    }
    
    for i, prompt_file in enumerate(prompt_files, 1):
        try:
            logger.info(f"Processing [{i}/{len(prompt_files)}]: {prompt_file}")
            
            # Read prompt content
            prompt_path = os.path.join(prompts_dir, prompt_file)
            with open(prompt_path, "r", encoding="utf-8") as f:
                prompt_content = f.read().strip()
            
            if verbose:
                preview = prompt_content[:100] + "..." if len(prompt_content) > 100 else prompt_content
                logger.info(f"  Prompt content preview: {preview}")
            
            # Analyze prompt
            if verbose:
                logger.info(
                    f"  Sending to {analyzer.engine_name} model '{analyzer.model_name}'..."
                )
            
            analysis_start = time.monotonic()
            analysis_result = analyzer.analyze_prompt(prompt_content)
            elapsed_seconds = time.monotonic() - analysis_start
            
            # Prepare output data
            output_data = {
                "prompt_file": prompt_file,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
                "analysis_mode": analysis_result.get("analysis_mode", "unknown"),
                "engine": analysis_result.get("engine", analyzer.engine_name),
                "backend": analysis_result.get("backend", analyzer.backend_name),
                "elapsed_seconds": round(elapsed_seconds, 3),
            }
            
            if analysis_result["success"]:
                output_data["analysis"] = analysis_result["analysis"]
                output_data["model_name"] = analysis_result.get("model_name", analyzer.model_name)
                
                # Add optional fields based on analysis mode and config
                if "individual_analyses" in analysis_result:
                    output_data["individual_analyses"] = analysis_result["individual_analyses"]
                if "reviewer_model" in analysis_result:
                    output_data["reviewer_model"] = analysis_result["reviewer_model"]
                if verbose and "raw_response" in analysis_result:
                    output_data["raw_response"] = analysis_result["raw_response"]
                if verbose and "reviewer_raw_response" in analysis_result:
                    output_data["reviewer_raw_response"] = analysis_result["reviewer_raw_response"]
                
                # Track true/false positives based on analysis result
                analysis_data = analysis_result["analysis"]
                if isinstance(analysis_data, dict) and "result" in analysis_data:
                    result_value = analysis_data["result"]
                    
                    # Handle both string and boolean values
                    if isinstance(result_value, str):
                        if result_value.lower() == "true":
                            results["true_positives"] += 1
                            logger.info(f"  -> TRUE POSITIVE detected in {prompt_file}")
                        elif result_value.lower() == "false":
                            results["false_positives"] += 1
                            logger.info(f"  -> FALSE POSITIVE detected in {prompt_file}")
                        elif result_value.lower() == "unknown":
                            results["unknown"] += 1
                            logger.info(f"  -> HUMAN REVIEW needed for {prompt_file}")
                    elif isinstance(result_value, bool):
                        if result_value is True:
                            results["true_positives"] += 1
                            logger.info(f"  -> TRUE POSITIVE detected in {prompt_file}")
                        elif result_value is False:
                            results["false_positives"] += 1
                            logger.info(f"  -> FALSE POSITIVE detected in {prompt_file}")
                
                results["success"] += 1
                logger.info(f"[OK] Analysis complete for {prompt_file}")

                # Collect performance metrics for the run-level summary.
                results["durations"].append(elapsed_seconds)
                usage = analysis_data.get("usage") if isinstance(analysis_data, dict) else None
                if isinstance(usage, dict):
                    input_tokens = usage.get("input_tokens", 0)
                    output_tokens = usage.get("output_tokens", 0)
                    if isinstance(input_tokens, (int, float)):
                        results["input_tokens"] += input_tokens
                        results["total_tokens"] += input_tokens
                    if isinstance(output_tokens, (int, float)):
                        results["output_tokens"] += output_tokens
                        results["total_tokens"] += output_tokens
            else:
                output_data["error"] = analysis_result["error"]
                results["errors"] += 1
                logger.error(f"[ERROR] Analysis failed for {prompt_file}: {analysis_result['error']}")
            
            # Save result to JSON file
            output_file = os.path.join(output_dir, prompt_file.replace('.prompt', '.json'))
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(output_data, f, indent=2, ensure_ascii=False)
            
            if verbose:
                logger.info(f"Saved result to: {output_file}")
            
            # Small delay to be nice to the LLM server
            if analyzer.engine_name == "llm":
                time.sleep(0.5)
            
        except Exception as e:
            logger.error(f"❌ Error processing {prompt_file}: {e}")
            results["errors"] += 1
    
    return results


def format_performance_summary(results: Dict) -> List[str]:
    """Build the per-run performance/timing lines for the CLI summary.

    Returns a list of printable strings so the LLM and decision engines can be
    compared on identical metrics (per-prompt latency, throughput, tokens).
    """
    durations = results.get("durations", [])
    lines = ["", "⏱️  Performance Metrics:"]
    lines.append(f"- Engine: {results.get('engine', 'unknown')} "
                 f"(backend: {results.get('backend', 'unknown')}, "
                 f"model: {results.get('model_name', 'unknown')})")

    if not durations:
        lines.append("- No successful analyses to measure")
        return lines

    total = sum(durations)
    count = len(durations)
    mean = total / count
    throughput = count / total * 60 if total > 0 else 0.0

    lines.append(f"- Analyses timed: {count}")
    lines.append(f"- Total analysis time: {total:.2f}s")
    lines.append(f"- Average per prompt: {mean:.2f}s")
    lines.append(f"- Median per prompt: {median(durations):.2f}s")
    lines.append(f"- Fastest / slowest: {min(durations):.2f}s / {max(durations):.2f}s")
    lines.append(f"- Throughput: {throughput:.1f} prompts/min")

    total_tokens = results.get("total_tokens", 0)
    if total_tokens:
        input_tokens = results.get("input_tokens", 0)
        output_tokens = results.get("output_tokens", 0)
        avg_tokens = total_tokens / count if count else 0
        lines.append(
            f"- Tokens: {total_tokens} total "
            f"({input_tokens} in / {output_tokens} out, {avg_tokens:.0f} avg/prompt)"
        )
    else:
        lines.append("- Tokens: not reported by this engine")

    return lines


def setup_logging(verbose: bool = False):
    """Setup logging configuration for SIFT."""
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)  # Capture all logs at debug level
    
    # Remove any existing handlers to avoid duplication
    for handler in root_logger.handlers[:]: 
        root_logger.removeHandler(handler)
    
    # Create formatters
    console_formatter = logging.Formatter('%(message)s')  # Clean console output
    file_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')  # Detailed file output
    
    # Console handler - only show important messages unless verbose
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(console_formatter)
    console_handler.setLevel(logging.INFO if not verbose else logging.DEBUG)
    
    # Add a filter to replace Unicode emojis with ASCII equivalents
    class EmojiFilter(logging.Filter):
        def filter(self, record):
            if hasattr(record, 'msg'):
                # Replace Unicode emojis with ASCII versions
                record.msg = record.msg.replace('✅', '[OK]')
                record.msg = record.msg.replace('❌', '[ERROR]')
                record.msg = record.msg.replace('⚠️', '[WARNING]')
            return True
    
    console_handler.addFilter(EmojiFilter())
    
    # In non-verbose mode, filter out initialization messages
    if not verbose:
        class ProgressFilter(logging.Filter):
            def filter(self, record):
                # Only allow progress updates, specific success/error messages and warnings
                msg = record.getMessage()
                
                # Skip LLM success messages
                if "[OK] LLM" in msg and "call successful" in msg:
                    return False
                
                return (
                    record.levelno >= logging.WARNING or
                    "[OK]" in msg or
                    "[ERROR]" in msg or
                    "Processing [" in msg or
                    "Found " in msg and "prompt files" in msg
                )
        
        console_handler.addFilter(ProgressFilter())
    
    # File handler - record everything to logs directory
    # Create logs directory if it doesn't exist
    os.makedirs('logs', exist_ok=True)
    file_handler = logging.FileHandler(os.path.join('logs', 'sift.log'), mode='a')
    file_handler.setFormatter(file_formatter)
    file_handler.setLevel(logging.DEBUG)  # Always debug level for the file
    
    # Add handlers
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)


def create_argument_parser() -> argparse.ArgumentParser:
    """Create and configure the argument parser."""
    parser = argparse.ArgumentParser(
        description="Analyze secret prompts with an LLM or decision model"
    )
    parser.add_argument("prompts_directory", help="Directory containing .prompt files")
    parser.add_argument(
        "--config", 
        default="config.yaml", 
        help="Configuration file path (default: config.yaml)"
    )
    parser.add_argument(
        "--output-dir", 
        default="./analysis_results", 
        help="Output directory for analysis JSON files (default: ./analysis_results)"
    )
    parser.add_argument(
        "--engine",
        choices=["llm", "decision"],
        help="Override analysis engine from config (llm or decision)",
    )
    parser.add_argument(
        "--analysis-mode", 
        choices=["single", "multi"],
        help="Override LLM analysis mode from config (single or multi)"
    )
    parser.add_argument(
        "--decision-backend",
        choices=["local", "foundry"],
        help="Override decision backend from config (local or foundry)",
    )
    parser.add_argument(
        "--verbose", 
        action="store_true", 
        help="Show verbose output"
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    
    return parser


def main() -> int:
    """Main function to process prompts and generate analysis results."""
    parser = create_argument_parser()
    args = parser.parse_args()
    
    # Setup logging first
    setup_logging(args.verbose)
    logger = logging.getLogger('sift')
    
    try:
        # Validate input directory
        if not os.path.exists(args.prompts_directory):
            logger.error(f"Prompts directory '{args.prompts_directory}' not found")
            return 1
        
        if not os.path.isdir(args.prompts_directory):
            logger.error(f"'{args.prompts_directory}' is not a directory")
            return 1
        
        # Load configuration
        logger.info(f"Loading configuration from: {args.config}")
        config = ConfigLoader.load_config(args.config)
        
        # Handle command line overrides
        if args.engine:
            config["engine"] = args.engine
            logger.info(f"Analysis engine overridden to: {args.engine}")
        if args.analysis_mode:
            config["analysis_mode"] = args.analysis_mode
            logger.info(f"Analysis mode overridden to: {args.analysis_mode}")
        if args.decision_backend:
            config["decision"]["backend"] = args.decision_backend
            logger.info(f"Decision backend overridden to: {args.decision_backend}")
        if args.analysis_mode and config.get("engine") == "decision":
            raise ConfigurationError("--analysis-mode can only be used with the LLM engine")
        if args.decision_backend and config.get("engine") != "decision":
            raise ConfigurationError(
                "--decision-backend requires the decision engine"
            )
        config = ConfigLoader.validate_config(config)
        
        # Initialize analyzer
        logger.info("Initializing SIFT analyzer...")
        logger.info(f"- Engine: {config['engine']}")

        if config["engine"] == "llm":
            logger.info(f"- Server URL: {config['ollama']['url']}")
            logger.info(f"- Analysis mode: {config['analysis_mode']}")
            if config['analysis_mode'] == 'single':
                logger.info(f"- Model: {config['single_llm']['model']}")
            else:
                analyzer_models = [a['model'] for a in config['multi_llm']['analyzers']]
                reviewer_model = config['multi_llm']['reviewer']['model']
                logger.info(f"- Analyzer models: {analyzer_models}")
                logger.info(f"- Reviewer model: {reviewer_model}")
        else:
            logger.info(f"- Backend: {config['decision']['backend']}")
        
        analyzer = create_analyzer(config)
        logger.info(f"- Model: {analyzer.model_name}")
        
        # Check connection
        logger.info("Checking analyzer connection...")
        if not analyzer.check_connection():
            logger.error("Failed to connect to the analyzer backend or model is unavailable")
            return 1
        
        # Process prompts
        logger.info(f"Processing prompts from: {args.prompts_directory}")
        logger.info(f"Output directory: {args.output_dir}")
        
        start_time = time.time()
        results = process_prompts_directory(
            args.prompts_directory, 
            args.output_dir, 
            analyzer, 
            args.verbose
        )
        end_time = time.time()
        
        # Print summary using regular print for final output
        print(f"\n📊 Processing Summary:")
        print(f"- Total prompts: {results['total']}")
        print(f"- Successful analyses: {results['success']}")
        print(f"- Errors: {results['errors']}")
        
        # Calculate percentages safely (avoid division by zero)
        if results['success'] > 0:
            true_positive_pct = results['true_positives'] / results['success'] * 100
            false_positive_pct = results['false_positives'] / results['success'] * 100
            unknown_pct = results['unknown'] / results['success'] * 100
            print(f"- TRUE positives: {results['true_positives']} ({true_positive_pct:.1f}% of successful analyses)")
            print(f"- FALSE positives: {results['false_positives']} ({false_positive_pct:.1f}% of successful analyses)")
            print(f"- Needs human review: {results['unknown']} ({unknown_pct:.1f}% of successful analyses)")
        else:
            print(f"- TRUE positives: {results['true_positives']}")
            print(f"- FALSE positives: {results['false_positives']}")
            print(f"- Needs human review: {results['unknown']}")
        print(f"- Processing time: {end_time - start_time:.1f} seconds")
        print(f"- Output directory: {args.output_dir}")

        # Performance metrics for engine comparison (LLM vs decision)
        for line in format_performance_summary(results):
            print(line)

        return 0 if results['errors'] == 0 else 1
        
    except ConfigurationError as e:
        logger.error(f"Configuration error: {e}")
        return 1
    except AnalyzerConnectionError as e:
        logger.error(f"Analyzer connection error: {e}")
        return 1
    except SIFTError as e:
        logger.error(f"SIFT error: {e}")
        return 1
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        if args.verbose:
            import traceback
            logger.error(traceback.format_exc())
        return 1
