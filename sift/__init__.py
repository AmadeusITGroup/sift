"""
SIFT - Smart Intelligent Finding Triaging
==========================================

A tool for analyzing GitLeaks SARIF findings using Large Language Models.

This package provides modular components for:
- Configuration management
- LLM-based security analysis (single and multi-LLM modes)
- Command line interface
- Custom exceptions and error handling

Usage:
    from sift import ConfigLoader, OllamaAnalyzer
    from sift.cli import main
    
Version: 1.0.0
"""

from .config import ConfigLoader
from .analyzer import OllamaAnalyzer
from .exceptions import (
    SIFTError,
    OllamaConnectionError,
    ModelNotFoundError,
    ConfigurationError,
    PromptProcessingError
)

__version__ = "1.0.0"
__author__ = "Mickael Bridard (Amadeus SAS)"
__description__ = "Smart Intelligent Finding Triaging - AI-powered security analysis tool"

# Public API
__all__ = [
    # Core classes
    "ConfigLoader",
    "OllamaAnalyzer",
    
    # Exceptions
    "SIFTError",
    "OllamaConnectionError", 
    "ModelNotFoundError",
    "ConfigurationError",
    "PromptProcessingError",
    
    # Package metadata
    "__version__",
    "__author__",
    "__description__"
]
