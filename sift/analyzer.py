"""
SIFT Ollama Analyzer
==================

Core analyzer class for SIFT (Smart Intelligent Finding Triaging) tool.
Handles interactions with Ollama LLM for security analysis.
"""

import os
import json
import requests
import logging
from typing import Dict, List, Protocol, Set

from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    stop_after_delay,
    wait_exponential_jitter,
)

from .exceptions import (
    ConfigurationError, 
    OllamaConnectionError, 
    ModelNotFoundError, 
    PromptProcessingError
)

logger = logging.getLogger('sift.analyzer')

PACKAGE_PROMPTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "prompts")

LLM_MAX_TRIES = 3
LLM_MAX_RETRY_TIME = 300
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _is_retryable(exc: BaseException) -> bool:
    """Retry network failures and transient HTTP errors, not client errors."""
    if isinstance(exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)):
        return True
    return (
        isinstance(exc, requests.exceptions.HTTPError)
        and exc.response is not None
        and exc.response.status_code in RETRYABLE_STATUS_CODES
    )


def _log_retry(retry_state) -> None:
    logger.warning(
        f"LLM call failed (attempt {retry_state.attempt_number}/{LLM_MAX_TRIES}), "
        f"retrying in {retry_state.next_action.sleep:.1f}s: {retry_state.outcome.exception()}"
    )


@retry(
    retry=retry_if_exception(_is_retryable),
    stop=stop_after_attempt(LLM_MAX_TRIES) | stop_after_delay(LLM_MAX_RETRY_TIME),
    wait=wait_exponential_jitter(initial=1, jitter=1),
    before_sleep=_log_retry,
    reraise=True,
)
def _post_chat(url: str, payload: Dict, timeout) -> requests.Response:
    """POST a chat request to Ollama, retrying transient failures."""
    response = requests.post(url, json=payload, timeout=timeout)
    response.raise_for_status()
    return response


class OllamaAnalyzer:
    """Class to handle Ollama API interactions for secret analysis."""
    
    def __init__(self, config: Dict):
        """
        Initialize the Ollama analyzer with configuration.
        
        Args:
            config (Dict): Configuration dictionary
        
        Raises:
            ConfigurationError: If configuration is invalid
        """
        self.config = self._validate_analyzer_config(config)
        self.ollama_url = config["ollama"]["url"].rstrip('/')
        self.timeout = config["ollama"]["timeout"]
        self.analysis_mode = config["analysis_mode"]
        
        logger.info(f"Initializing SIFT analyzer in '{self.analysis_mode}' mode")
        logger.debug(f"Ollama URL: {self.ollama_url}, Timeout: {self.timeout}s")
        
        # Load system prompts
        self.system_prompts = {}
        self._load_system_prompts()
    
    def _validate_analyzer_config(self, config: Dict) -> Dict:
        """Validate analyzer configuration.
        
        Args:
            config (Dict): Configuration dictionary
            
        Returns:
            Dict: Validated configuration
            
        Raises:
            ConfigurationError: If configuration is invalid
        """
        required_keys = ["ollama", "analysis_mode"]
        for key in required_keys:
            if key not in config:
                raise ConfigurationError(f"Missing required configuration key: {key}")
        
        # Validate analysis mode
        if config["analysis_mode"] not in ["single", "multi"]:
            raise ConfigurationError(f"Invalid analysis_mode: {config['analysis_mode']}. Must be 'single' or 'multi'")
        
        # Validate mode-specific configuration
        if config["analysis_mode"] == "single":
            if "single_llm" not in config:
                raise ConfigurationError("Missing 'single_llm' configuration for single mode")
            if "model" not in config["single_llm"]:
                raise ConfigurationError("Missing 'model' in single_llm configuration")
        else:
            if "multi_llm" not in config:
                raise ConfigurationError("Missing 'multi_llm' configuration for multi mode")
            if "analyzers" not in config["multi_llm"] or "reviewer" not in config["multi_llm"]:
                raise ConfigurationError("Missing 'analyzers' or 'reviewer' in multi_llm configuration")
        
        # Validate Ollama configuration
        if "url" not in config["ollama"]:
            raise ConfigurationError("Missing 'url' in ollama configuration")
        
        logger.debug("Configuration validation passed")
        return config
    
    @property
    def model_name(self) -> str:
        """Get the primary model name based on analysis mode."""
        if self.analysis_mode == "single":
            return self.config["single_llm"]["model"]
        else:
            return self.config["multi_llm"]["analyzers"][0]["model"]
    
    def _load_system_prompts(self):
        """Load all system prompts used by the analyzer.
        
        Raises:
            PromptProcessingError: If system prompts cannot be loaded
        """
        try:
            if self.analysis_mode == "single":
                prompt_file = self.config["single_llm"]["system_prompt_file"]
                self.system_prompts[prompt_file] = self._load_system_prompt(prompt_file)
                logger.info(f"Loaded system prompt for single mode: {prompt_file}")
            else:
                # Load analyzer prompts
                loaded_prompts = set()
                for i, analyzer in enumerate(self.config["multi_llm"]["analyzers"]):
                    prompt_file = analyzer["system_prompt_file"]
                    if prompt_file not in self.system_prompts:
                        self.system_prompts[prompt_file] = self._load_system_prompt(prompt_file)
                        loaded_prompts.add(prompt_file)
                
                # Load reviewer prompt
                reviewer_prompt = self.config["multi_llm"]["reviewer"]["system_prompt_file"]
                if reviewer_prompt not in self.system_prompts:
                    self.system_prompts[reviewer_prompt] = self._load_system_prompt(reviewer_prompt)
                    loaded_prompts.add(reviewer_prompt)
                
                logger.info(f"Loaded {len(loaded_prompts)} unique system prompts for multi mode: {', '.join(loaded_prompts)}")
            
            logger.debug(f"Total system prompts loaded: {len(self.system_prompts)}")
        except Exception as e:
            logger.error(f"Failed to load system prompts: {e}")
            raise PromptProcessingError(f"Could not load required system prompts: {e}")
    
    def _load_system_prompt(self, prompt_file: str) -> str:
        """Load a system prompt from file.
        
        Args:
            prompt_file (str): Path to the system prompt file
            
        Returns:
            str: Content of the system prompt
            
        Raises:
            PromptProcessingError: If the prompt file cannot be loaded
        """
        if not prompt_file:
            raise PromptProcessingError("System prompt file path is empty")
    
        # Try different possible locations for the prompt files
        prompt_paths = [
            os.path.join("sift", "config", "prompts", prompt_file),  # New standard location
            os.path.join("prompts", prompt_file),  # Legacy location for backward compatibility
            prompt_file,  # Original path as fallback
            # Handle path containing only the filename without directory (for tests)
            os.path.basename(prompt_file),  # Just the filename part for better test compatibility
            os.path.join(PACKAGE_PROMPTS_DIR, os.path.basename(prompt_file)),  # Prompts shipped with the installed package
        ]
        
        logger.debug(f"Searching for prompt file '{prompt_file}' in multiple possible locations")
        for path in prompt_paths:
            logger.debug(f"Checking path: {path}")
            if os.path.exists(path) and os.path.isfile(path):
                logger.debug(f"Found prompt file at: {path}")
                break
    
        # Find the first valid path
        valid_path = None
        for path in prompt_paths:
            if os.path.exists(path) and os.path.isfile(path):
                valid_path = path
                break
    
        if not valid_path:
            paths_checked = ', '.join([f"'{p}'" for p in prompt_paths])
            raise PromptProcessingError(f"System prompt file not found: {prompt_file} (checked paths: {paths_checked})")
            
        logger.debug(f"Using prompt file path: {valid_path}")
        
        try:
            with open(valid_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    raise PromptProcessingError(f"System prompt file is empty: {prompt_file}")
                logger.debug(f"Loaded system prompt from {prompt_file} ({len(content)} characters)")
                return content
        except UnicodeDecodeError as e:
            raise PromptProcessingError(f"Cannot decode system prompt file {prompt_file}: {e}")
        except Exception as e:
            raise PromptProcessingError(f"Error reading system prompt file {prompt_file}: {e}")
    
    def check_ollama_connection(self) -> bool:
        """Check if Ollama server is available and all required models are loaded.
        
        Returns:
            bool: True if connection is successful and all required models are available
            
        Raises:
            OllamaConnectionError: If connection fails or models are missing
        """
        logger.info(f"Checking Ollama connection to {self.ollama_url}")
        
        try:
            # Use configurable timeout for connection
            connect_timeout = min(10, self.timeout // 2)
            response = requests.get(
                f"{self.ollama_url}/api/tags", 
                timeout=(connect_timeout, self.timeout)
            )
            response.raise_for_status()
            
            models_data = response.json()
            available_models = [model["name"] for model in models_data.get("models", [])]
            logger.debug(f"Available models: {available_models}")
            
            # Collect required models based on analysis mode
            required_models = self._get_required_models()
            logger.debug(f"Required models: {list(required_models)}")
            
            # Check for missing models
            missing_models = []
            for model in required_models:
                if not any(model in available_model for available_model in available_models):
                    missing_models.append(model)
            
            if missing_models:
                error_msg = f"Missing required models: {missing_models}. Available models: {available_models}"
                logger.error(error_msg)
                return False
            
            logger.info(f"[OK] Ollama connection successful. All {len(required_models)} required models are available")
            return True
            
        except requests.exceptions.ConnectionError as e:
            error_msg = f"Cannot connect to Ollama server at {self.ollama_url}: {e}"
            logger.error(error_msg)
            raise OllamaConnectionError(error_msg)
        except requests.exceptions.Timeout as e:
            error_msg = f"Timeout connecting to Ollama server (timeout: {self.timeout}s): {e}"
            logger.error(error_msg)
            raise OllamaConnectionError(error_msg)
        except requests.exceptions.RequestException as e:
            error_msg = f"HTTP error connecting to Ollama server: {e}"
            logger.error(error_msg)
            raise OllamaConnectionError(error_msg)
        except Exception as e:
            error_msg = f"Unexpected error checking Ollama connection: {e}"
            logger.error(error_msg)
            raise OllamaConnectionError(error_msg)

    def check_connection(self) -> bool:
        """Check the configured LLM backend while preserving the legacy method."""
        return self.check_ollama_connection()

    @property
    def engine_name(self) -> str:
        return "llm"

    @property
    def backend_name(self) -> str:
        return "ollama"
    
    def _get_required_models(self) -> Set[str]:
        """Get the set of required models based on the analysis mode."""
        required_models = set()
        if self.analysis_mode == "single":
            required_models.add(self.config["single_llm"]["model"])
        else:
            for analyzer in self.config["multi_llm"]["analyzers"]:
                required_models.add(analyzer["model"])
            required_models.add(self.config["multi_llm"]["reviewer"]["model"])
        return required_models
    
    def analyze_prompt(self, user_prompt: str) -> Dict:
        """
        Analyze a prompt using either single or multi-LLM mode.
        
        Args:
            user_prompt (str): The user prompt to analyze
            
        Returns:
            dict: Analysis result with success status and response
        """
        if self.analysis_mode == "single":
            return self._single_llm_analysis(user_prompt)
        else:
            return self._multi_llm_analysis(user_prompt)
    
    def _single_llm_analysis(self, user_prompt: str) -> Dict:
        """Perform single LLM analysis."""
        model_name = self.config["single_llm"]["model"]
        prompt_file = self.config["single_llm"]["system_prompt_file"]
        temperature = self.config["single_llm"].get("temperature", 0.1)
        
        result = self._call_llm(model_name, prompt_file, user_prompt, temperature)
        
        if result["success"]:
            return {
                "success": True,
                "analysis": result["analysis"],
                "analysis_mode": "single",
                "model_name": model_name,
                "model_used": model_name,  # Pour compatibilité avec les tests
                "raw_response": result.get("raw_response", ""),
                "warning": result.get("warning", None)
            }
        else:
            return {
                "success": False,
                "error": result["error"],
                "analysis_mode": "single"
            }
    
    def _multi_llm_analysis(self, user_prompt: str) -> Dict:
        """Perform multi-LLM analysis with reviewer."""
        # Step 1: Get analyses from first two LLMs
        analyzer_results = []
        
        for i, analyzer_config in enumerate(self.config["multi_llm"]["analyzers"]):
            model_name = analyzer_config["model"]
            prompt_file = analyzer_config["system_prompt_file"]
            temperature = analyzer_config.get("temperature", 0.1)
            
            logger.info(f"Getting analysis from LLM {i+1}/{len(self.config['multi_llm']['analyzers'])} ({model_name})...")
            
            result = self._call_llm(model_name, prompt_file, user_prompt, temperature)
            if not result["success"]:
                return {
                    "success": False,
                    "error": f"Analysis failed for {model_name}: {result['error']}",
                    "analysis_mode": "multi"
                }
            
            # Préparer le résultat individuel sans inclure raw_response par défaut
            individual_result = {
                "model": model_name,
                "analysis": result["analysis"]
            }
            
            # Ajouter raw_response seulement si la configuration le demande
            if self.config.get("output", {}).get("include_raw_responses", False):
                individual_result["raw_response"] = result.get("raw_response", "")
                
            analyzer_results.append(individual_result)
        
        # Step 2: Send both analyses to reviewer LLM
        logger.info(f"Getting final review from reviewer LLM...")
        
        reviewer_config = self.config["multi_llm"]["reviewer"]
        reviewer_prompt = self._create_reviewer_prompt(analyzer_results, user_prompt)
        reviewer_temperature = reviewer_config.get("temperature", 0.1)
        
        reviewer_result = self._call_llm(
            reviewer_config["model"], 
            reviewer_config["system_prompt_file"], 
            reviewer_prompt,
            reviewer_temperature
        )
        
        if not reviewer_result["success"]:
            return {
                "success": False,
                "error": f"Reviewer analysis failed: {reviewer_result['error']}",
                "analysis_mode": "multi"
            }
        
        # Build final result
        final_result = {
            "success": True,
            "analysis": reviewer_result["analysis"],
            "analysis_mode": "multi",
            "reviewer_model": reviewer_config["model"],
            "individual_analyses": analyzer_results,
            "analyzer_models": [analyzer["model"] for analyzer in analyzer_results] 
        }
        
        # Add optional fields based on config
        if self.config.get("output", {}).get("include_raw_responses", False):
            final_result["reviewer_raw_response"] = reviewer_result.get("raw_response", "")
            if "warning" in reviewer_result:
                final_result["warning"] = reviewer_result["warning"]
        
        return final_result
    
    def _create_reviewer_prompt(self, analyzer_results: List[Dict], original_prompt: str) -> str:
        """Create the prompt for the reviewer LLM."""
        # Include model names and analyses
        model1 = analyzer_results[0]["model"]
        model2 = analyzer_results[1]["model"]
        analysis1 = json.dumps(analyzer_results[0]["analysis"], indent=2)
        analysis2 = json.dumps(analyzer_results[1]["analysis"], indent=2)
        
        # Note: The reviewer.prompt template expects {analysis1} and {analysis2} placeholders
        reviewer_system_prompt = self.system_prompts[self.config["multi_llm"]["reviewer"]["system_prompt_file"]]
        
        # Replace placeholders in the reviewer prompt
        reviewer_prompt = reviewer_system_prompt.replace("{analysis1}", analysis1)
        reviewer_prompt = reviewer_prompt.replace("{analysis2}", analysis2)
        
        # Include model names in the prompt
        return f"Original security alert to analyze:\n{original_prompt}\n\nAnalysis from {model1}:\n{analysis1}\n\nAnalysis from {model2}:\n{analysis2}\n\n{reviewer_prompt}"
    
    def _call_llm(self, model_name: str, prompt_file: str, user_prompt: str, temperature: float = 0.1) -> Dict:
        """
        Make a call to a specific LLM with retry logic and backoff.
        
        Args:
            model_name (str): Name of the model to use
            prompt_file (str): System prompt file to use
            user_prompt (str): User prompt to analyze
            temperature (float): Temperature for response randomness (0.0-1.0)
            
        Returns:
            dict: Analysis result with success status and response
            
        Raises:
            PromptProcessingError: If all retry attempts fail
        """
        if not user_prompt or not user_prompt.strip():
            raise PromptProcessingError("User prompt cannot be empty")
            
        # Normalize prompt_file path to support both old and new formats
        # Try with the original path first, then try with just the filename
        prompt_key = prompt_file
        if prompt_file not in self.system_prompts:
            # Try with just the filename as fallback
            basename = os.path.basename(prompt_file)
            if basename in self.system_prompts:
                prompt_key = basename
                logger.debug(f"Using basename '{basename}' instead of full path '{prompt_file}'")
            else:
                # Check if any key in self.system_prompts ends with the basename
                matching_keys = [k for k in self.system_prompts.keys() if k.endswith('/' + basename)]
                if matching_keys:
                    prompt_key = matching_keys[0]
                    logger.debug(f"Found matching key '{prompt_key}' for prompt file '{prompt_file}'")
                else:
                    raise PromptProcessingError(f"System prompt file '{prompt_file}' not loaded")
        
        logger.debug(f"Calling LLM {model_name} with temperature {temperature}")
        
        try:
            system_prompt = self.system_prompts[prompt_file]
            
            # Prepare the request payload
            payload = {
                "model": model_name,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "stream": False,
                "format": "json",  # Request JSON response
                "options": {
                    "temperature": temperature
                }
            }
            
            # Send request to Ollama with configurable timeouts
            connect_timeout = min(30, self.timeout // 2)
            response = _post_chat(
                f"{self.ollama_url}/api/chat",
                payload,
                (connect_timeout, self.timeout),
            )
            
            # Parse response
            result = response.json()
            
            if 'message' not in result or 'content' not in result['message']:
                logger.error(f"Invalid response format from Ollama for model {model_name}")
                return {
                    "success": False,
                    "error": "Invalid response format from Ollama"
                }
            
            # Try to parse the LLM response as JSON
            llm_response = result['message']['content']
            logger.debug(f"LLM {model_name} response length: {len(llm_response)} characters")
            
            try:
                # The LLM should return JSON, but let's be defensive
                cleaned_response = llm_response
                if llm_response.startswith('```json'):
                    # Remove markdown formatting
                    cleaned_response = llm_response.replace('```json', '').replace('```', '').strip()
                elif llm_response.startswith('```'):
                    # Remove any markdown formatting
                    cleaned_response = llm_response.replace('```', '').strip()
                
                analysis_result = json.loads(cleaned_response)
                
                logger.info(f"[OK] LLM {model_name} call successful")
                return {
                    "success": True,
                    "analysis": analysis_result,
                    "raw_response": llm_response
                }
                
            except json.JSONDecodeError as e:
                # If JSON parsing fails, return the raw response
                logger.warning(f"LLM {model_name} returned invalid JSON: {e}")
                return {
                    "success": True,
                    "analysis": {
                        "result": "unknown",
                        "reasons": llm_response,
                        "confidence": 0
                    },
                    "raw_response": llm_response,
                    "warning": "LLM response was not valid JSON"
                }
                
        except requests.exceptions.Timeout as e:
            logger.error(f"Timeout calling LLM {model_name} (timeout: {self.timeout}s): {e}")
            # Pour les tests, retourner une erreur au lieu de relancer l'exception
            return {
                "success": False,
                "error": f"Timeout calling LLM {model_name}: {e}"
            }
        except requests.exceptions.RequestException as e:
            logger.error(f"Request error calling LLM {model_name}: {e}")
            # Pour les tests, retourner une erreur au lieu de relancer l'exception
            return {
                "success": False,
                "error": f"Request error calling LLM {model_name}: {e}"
            }
        except Exception as e:
            logger.error(f"Unexpected error calling LLM {model_name}: {e}")
            return {
                "success": False,
                "error": f"Unexpected error calling LLM {model_name}: {e}"
            }


class Analyzer(Protocol):
    """Common interface used by the CLI for all analysis engines."""

    @property
    def model_name(self) -> str:
        ...

    @property
    def engine_name(self) -> str:
        ...

    @property
    def backend_name(self) -> str:
        ...

    def check_connection(self) -> bool:
        ...

    def analyze_prompt(self, user_prompt: str) -> Dict:
        ...


def create_analyzer(config: Dict) -> Analyzer:
    """Create the analyzer selected by the engine configuration."""
    engine = config.get("engine", "llm")
    if engine == "llm":
        return OllamaAnalyzer(config)
    if engine == "decision":
        from .decision import DecisionAnalyzer
        return DecisionAnalyzer(config)
    raise ConfigurationError(f"Unsupported analysis engine: {engine}")
