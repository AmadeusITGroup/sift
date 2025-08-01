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
from typing import Dict

from .config import ConfigLoader
from .analyzer import OllamaAnalyzer
from .exceptions import SIFTError, OllamaConnectionError, ConfigurationError

logger = logging.getLogger('sift.cli')


def process_prompts_directory(prompts_dir: str, output_dir: str, analyzer: OllamaAnalyzer, verbose: bool = False) -> Dict:
    """
    Process all prompt files in a directory.
    
    Args:
        prompts_dir (str): Directory containing .prompt files
        output_dir (str): Directory to save analysis results
        analyzer (OllamaAnalyzer): Analyzer instance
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
        return {"total": 0, "success": 0, "errors": 0, "true_positives": 0, "false_positives": 0}
    
    logger.info(f"Found {len(prompt_files)} prompt files to process")
    
    results = {"total": len(prompt_files), "success": 0, "errors": 0, "true_positives": 0, "false_positives": 0}
    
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
                logger.info(f"  Sending to LLM model '{analyzer.model_name}'...")
            
            analysis_result = analyzer.analyze_prompt(prompt_content)
            
            # Prepare output data
            output_data = {
                "prompt_file": prompt_file,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
                "analysis_mode": analysis_result.get("analysis_mode", "unknown")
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
                    elif isinstance(result_value, bool):
                        if result_value is True:
                            results["true_positives"] += 1
                            logger.info(f"  -> TRUE POSITIVE detected in {prompt_file}")
                        elif result_value is False:
                            results["false_positives"] += 1
                            logger.info(f"  -> FALSE POSITIVE detected in {prompt_file}")
                
                results["success"] += 1
                logger.info(f"[OK] Analysis complete for {prompt_file}")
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
            time.sleep(0.5)
            
        except Exception as e:
            logger.error(f"❌ Error processing {prompt_file}: {e}")
            results["errors"] += 1
    
    return results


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
        description="Analyze secret prompts using Ollama LLM with configurable single or multi-LLM analysis"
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
        "--analysis-mode", 
        choices=["single", "multi"],
        help="Override analysis mode from config (single or multi)"
    )
    parser.add_argument(
        "--verbose", 
        action="store_true", 
        help="Show verbose output"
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
        if args.analysis_mode:
            config["analysis_mode"] = args.analysis_mode
            logger.info(f"Analysis mode overridden to: {args.analysis_mode}")
        
        # Initialize analyzer
        logger.info("Initializing SIFT analyzer...")
        logger.info(f"- Server URL: {config['ollama']['url']}")
        logger.info(f"- Analysis mode: {config['analysis_mode']}")
        
        if config['analysis_mode'] == 'single':
            logger.info(f"- Model: {config['single_llm']['model']}")
        else:
            analyzer_models = [a['model'] for a in config['multi_llm']['analyzers']]
            reviewer_model = config['multi_llm']['reviewer']['model']
            logger.info(f"- Analyzer models: {analyzer_models}")
            logger.info(f"- Reviewer model: {reviewer_model}")
        
        analyzer = OllamaAnalyzer(config)
        
        # Check connection
        logger.info("Checking Ollama connection...")
        if not analyzer.check_ollama_connection():
            logger.error("Failed to connect to Ollama or models not available")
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
            print(f"- TRUE positives: {results['true_positives']} ({true_positive_pct:.1f}% of successful analyses)")
            print(f"- FALSE positives: {results['false_positives']} ({false_positive_pct:.1f}% of successful analyses)")
        else:
            print(f"- TRUE positives: {results['true_positives']}")
            print(f"- FALSE positives: {results['false_positives']}")
        print(f"- Processing time: {end_time - start_time:.1f} seconds")
        print(f"- Output directory: {args.output_dir}")
        
        return 0 if results['errors'] == 0 else 1
        
    except ConfigurationError as e:
        logger.error(f"Configuration error: {e}")
        return 1
    except OllamaConnectionError as e:
        logger.error(f"Ollama connection error: {e}")
        logger.error("Make sure Ollama is running and all required models are available")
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
