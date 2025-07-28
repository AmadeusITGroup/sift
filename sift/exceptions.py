"""
SIFT Custom Exceptions
=====================

Custom exception classes for SIFT (Smart Intelligent Finding Triaging) tool.
"""


class SIFTError(Exception):
    """Base exception for SIFT errors"""
    pass


class OllamaConnectionError(SIFTError):
    """Ollama server connection error"""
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
