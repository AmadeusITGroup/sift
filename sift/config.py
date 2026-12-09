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
                    logger.warning(
                        f"Config file '{config_file}' is empty, using defaults"
                    )
                    return ConfigLoader._get_default_config()
                logger.info(f"Successfully loaded configuration from '{config_file}'")
                return ConfigLoader.validate_config(config)
        except yaml.YAMLError as e:
            logger.error(f"YAML parsing error in config file '{config_file}': {e}")
            raise ConfigurationError(f"Invalid YAML in config file: {e}")
        except ConfigurationError:
            raise
        except Exception as e:
            logger.error(f"Error reading config file '{config_file}': {e}")
            logger.info("Falling back to default configuration")
            return ConfigLoader._get_default_config()
    
    @staticmethod
    def _get_default_config() -> Dict:
        """Get default configuration."""
        return {
            "engine": "llm",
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
            "decision": {
                "backend": "local",
                "model": "",
                "system_prompt_file": "sift/config/prompts/system.prompt",
                "include_reason": True,
                "min_probability": 0.6,
                "timeout": 300,
                "local": {
                    "url": "http://localhost:11434",
                    "endpoint_path": "/v1/systemone",
                    "keep_alive": "30m"
                },
                "remote": {
                    "endpoint": "",
                    "endpoint_env": "FOUNDRY_ENDPOINT",
                    "deployment_env": "FOUNDRY_DEPLOYMENT",
                    "auth_scheme": "",
                    "auth_scheme_env": "FOUNDRY_AUTH_SCHEME",
                    "api_key_env": "FOUNDRY_API_KEY",
                    "bearer_token_env": "FOUNDRY_BEARER_TOKEN",
                    "max_retries": 5
                }
            },
            "output": {
                "include_raw_responses": False,
                "include_individual_analyses": False
            }
        }
    
    @staticmethod
    def validate_config(config: Dict) -> Dict:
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
        
        merged = recursive_update(default_config, config)
        engine = merged.get("engine")
        if engine not in {"llm", "decision"}:
            raise ConfigurationError(f"Invalid engine: {engine}. Must be 'llm' or 'decision'")

        if engine == "decision":
            decision = merged.get("decision")
            if not isinstance(decision, dict):
                raise ConfigurationError("Missing 'decision' configuration for decision engine")
            backend = decision.get("backend")
            if backend not in {"local", "foundry"}:
                raise ConfigurationError(
                    f"Invalid decision backend: {backend}. Must be 'local' or 'foundry'"
                )
            if not decision.get("system_prompt_file"):
                raise ConfigurationError("Missing 'system_prompt_file' in decision configuration")
            probability = decision.get("min_probability")
            if not isinstance(probability, (int, float)) or not 0 <= probability <= 1:
                raise ConfigurationError("decision.min_probability must be between 0 and 1")
            timeout = decision.get("timeout")
            if not isinstance(timeout, (int, float)) or timeout <= 0:
                raise ConfigurationError("decision.timeout must be greater than 0")
            if not isinstance(decision.get("include_reason"), bool):
                raise ConfigurationError("decision.include_reason must be true or false")
            if backend == "local" and not str(decision.get("model", "")).strip():
                raise ConfigurationError("decision.model is required for the local decision backend")

            auth_scheme = str(decision.get("remote", {}).get("auth_scheme", "")).strip().lower()
            if auth_scheme and auth_scheme not in {"api-key", "bearer"}:
                raise ConfigurationError(
                    "decision.remote.auth_scheme must be 'api-key' or 'bearer'"
                )
            max_retries = decision.get("remote", {}).get("max_retries")
            if not isinstance(max_retries, int) or max_retries < 0:
                raise ConfigurationError(
                    "decision.remote.max_retries must be a non-negative integer"
                )

        return merged
