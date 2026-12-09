"""
SIFT Custom Exceptions
=====================

Custom exception classes for SIFT (Smart Intelligent Finding Triaging) tool.
"""


class SIFTError(Exception):
    """Base exception for SIFT errors"""
    pass


class AnalyzerConnectionError(SIFTError):
    """Analyzer backend connection error"""
    pass


class OllamaConnectionError(AnalyzerConnectionError):
    """Ollama server connection error"""
    pass


class DecisionConnectionError(AnalyzerConnectionError):
    """Decision model backend connection error"""
    pass


class ModelNotFoundError(SIFTError):
    """Required model not found"""
    pass


class ConfigurationError(SIFTError):
    """Configuration validation error"""
    pass


class PromptProcessingError(SIFTError):
    """Error during prompt processing"""
    pass
