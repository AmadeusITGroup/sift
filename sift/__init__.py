"""
SIFT - Smart Intelligent Finding Triaging
==========================================

A tool for analyzing GitLeaks SARIF findings using LLMs or decision models.

This package provides modular components for:
- Configuration management
- LLM-based security analysis (single and multi-LLM modes)
- Local and remote decision-model analysis
- Command line interface
- Custom exceptions and error handling

Usage:
    from sift import ConfigLoader, DecisionAnalyzer, OllamaAnalyzer
    from sift.cli import main
"""

from importlib.metadata import PackageNotFoundError, version

from .config import ConfigLoader
from .analyzer import OllamaAnalyzer, create_analyzer
from .decision import DecisionAnalyzer
from .exceptions import (
    AnalyzerConnectionError,
    DecisionConnectionError,
    SIFTError,
    OllamaConnectionError,
    ModelNotFoundError,
    ConfigurationError,
    PromptProcessingError
)

try:
    __version__ = version("amadeus-sift")
except PackageNotFoundError:
    __version__ = "0+unknown"
__author__ = "Mickael Bridard (Amadeus SAS)"
__description__ = "Smart Intelligent Finding Triaging - AI-powered security analysis tool"

# Public API
__all__ = [
    # Core classes
    "ConfigLoader",
    "DecisionAnalyzer",
    "OllamaAnalyzer",
    "create_analyzer",
    
    # Exceptions
    "AnalyzerConnectionError",
    "DecisionConnectionError",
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
