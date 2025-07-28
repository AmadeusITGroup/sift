"""
SIFT Configuration Management
============================

Configuration file loading and validation for SIFT (Smart Intelligent Finding Triaging) tool.
"""

import os
import yaml
import logging
from typing import Dict

from .exceptions import ConfigurationError

logger = logging.getLogger('sift.config')


class ConfigLoader:
    """Class to handle configuration file loading and validation."""
    
    @staticmethod
    def load_config(config_file: str = "config.yaml") -> Dict:
        """Load and validate configuration file."""
        if not os.path.exists(config_file):
            logger.warning(f"Config file '{config_file}' not found, using defaults")
            return ConfigLoader._get_default_config()
        
        try:
            with open(config_file, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f)
                if config is None:
                    raise ConfigurationError(f"Config file '{config_file}' is empty or invalid")
                logger.info(f"Successfully loaded configuration from '{config_file}'")
                return ConfigLoader._validate_config(config)
        except yaml.YAMLError as e:
            logger.error(f"YAML parsing error in config file '{config_file}': {e}")
            raise ConfigurationError(f"Invalid YAML in config file: {e}")
        except Exception as e:
            logger.error(f"Error reading config file '{config_file}': {e}")
            logger.info("Falling back to default configuration")
            return ConfigLoader._get_default_config()
    
    @staticmethod
    def _get_default_config() -> Dict:
        """Get default configuration."""
        return {
            "analysis_mode": "single",
            "ollama": {
                "url": "http://localhost:11434",
                "timeout": 120
            },
            "single_llm": {
                "model": "mistral-small",
                "system_prompt_file": "sift/config/prompts/system.prompt",
                "temperature": 0.1
            },
            "multi_llm": {
                "analyzers": [
                    {"model": "mistral-small", "system_prompt_file": "sift/config/prompts/system.prompt", "temperature": 0.1},
                    {"model": "llama3.1:8b", "system_prompt_file": "sift/config/prompts/system.prompt", "temperature": 0.3}
                ],
                "reviewer": {
                    "model": "qwen2.5:14b",
                    "system_prompt_file": "sift/config/prompts/reviewer.prompt",
                    "temperature": 0.2
                }
            },
            "output": {
                "include_raw_responses": False,
                "include_individual_analyses": False
            }
        }
    
    @staticmethod
    def _validate_config(config: Dict) -> Dict:
        """Validate and fill missing configuration values."""
        default_config = ConfigLoader._get_default_config()
        
        # Use recursive update to fill missing values
        def recursive_update(base: Dict, update: Dict) -> Dict:
            for key, value in update.items():
                if isinstance(value, dict) and key in base:
                    base[key] = recursive_update(base[key], value)
                else:
                    base[key] = value
            return base
        
        return recursive_update(default_config, config)
