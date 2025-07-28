"""
Pytest configuration for SIFT tests.
"""
import os
import sys
import json
import pytest
from unittest.mock import Mock, patch

# Add project root to path to ensure modules can be imported in tests
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Mock responses for Ollama API
@pytest.fixture
def mock_ollama_tags_response():
    """Mock response for Ollama /api/tags endpoint."""
    return {
        "models": [
            {"name": "mistral-small:latest"},
            {"name": "codellama:13b"},
            {"name": "gemma2:9b"},
        ]
    }

@pytest.fixture
def mock_ollama_generation_response():
    """Mock response for Ollama /api/generate endpoint."""
    return {
        "model": "mistral-small:latest",
        "response": json.dumps({
            "result": "true",
            "reasons": "This appears to be a real AWS access key based on the format and location.",
            "confidence": 90
        }),
        "done": True,
    }

@pytest.fixture
def mock_ollama_error_response():
    """Mock error response from Ollama API."""
    mock_response = Mock()
    mock_response.status_code = 500
    mock_response.json.return_value = {"error": "Internal server error"}
    return mock_response

@pytest.fixture
def sample_config():
    """Sample configuration for testing."""
    return {
        "analysis_mode": "single",
        "ollama": {
            "url": "http://test-ollama-url:11434",
            "timeout": 30
        },
        "single_llm": {
            "model": "test-model",
            "system_prompt_file": "sift/config/prompts/system.prompt",
            "temperature": 0.1
        },
        "multi_llm": {
            "analyzers": [
                {"model": "test-model-1", "system_prompt_file": "sift/config/prompts/system.prompt", "temperature": 0.1},
                {"model": "test-model-2", "system_prompt_file": "sift/config/prompts/system.prompt", "temperature": 0.3}
            ],
            "reviewer": {
                "model": "test-model-review",
                "system_prompt_file": "sift/config/prompts/reviewer.prompt",
                "temperature": 0.2
            }
        },
        "output": {
            "include_raw_responses": False,
            "include_individual_analyses": True
        }
    }

@pytest.fixture
def sample_prompt():
    """Sample prompt content for testing."""
    return """
# Security Finding Analysis Request

## Finding Information
- Rule ID: aws-access-token
- Secret: AKIAIOSFODNN7EXAMPLE
- Path: config/production.env
- Line: 12

## File Context (3 lines before and after)
```
10: # AWS Configuration
11: # Production credentials
12: AWS_ACCESS_KEY=AKIAIOSFODNN7EXAMPLE
13: AWS_SECRET=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
14: AWS_REGION=us-west-2
```
"""
