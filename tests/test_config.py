"""
Tests for the configuration loading and validation functionality.
"""
import os
import tempfile
import yaml
import pytest
from unittest.mock import patch, mock_open

from sift.config import ConfigLoader, ConfigurationError

class TestConfigLoader:
    """Tests for the ConfigLoader class."""
    
    def test_load_config_file_not_found(self):
        """Test loading config when file is not found."""
        with patch('os.path.exists', return_value=False):
            config = ConfigLoader.load_config('nonexistent.yaml')
            # Should return default config
            assert config['engine'] == 'llm'
            assert config['analysis_mode'] == 'single'
            assert 'ollama' in config
            assert 'single_llm' in config
            assert 'multi_llm' in config
    
    def test_load_config_invalid_yaml(self):
        """Test loading config with invalid YAML."""
        with patch('os.path.exists', return_value=True), \
             patch('builtins.open', mock_open(read_data='invalid: yaml: content:')):
            with pytest.raises(ConfigurationError):
                ConfigLoader.load_config('invalid.yaml')
    
    def test_load_config_empty_file(self):
        """Test loading config with an empty file."""
        with patch('os.path.exists', return_value=True), \
             patch('builtins.open', mock_open(read_data='')):
            config = ConfigLoader.load_config('empty.yaml')
            # Should return default config
            assert config['analysis_mode'] == 'single'
    
    def test_load_config_valid_file(self, sample_config):
        """Test loading a valid config file."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as temp:
            yaml.dump(sample_config, temp)
        
        try:
            # Test with the actual file
            config = ConfigLoader.load_config(temp.name)
            assert config['analysis_mode'] == 'single'
            assert config['ollama']['url'] == 'http://test-ollama-url:11434'
            assert config['single_llm']['model'] == 'test-model'
        finally:
            # Clean up
            os.unlink(temp.name)
    
    def test_config_validation_and_defaults(self):
        """Test that config validation fills in missing values with defaults."""
        partial_config = {
            'analysis_mode': 'multi',
            'ollama': {
                'url': 'http://custom:11434'
            }
        }
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as temp:
            yaml.dump(partial_config, temp)
        
        try:
            # Test with the actual file
            config = ConfigLoader.load_config(temp.name)
            # Check the value we provided
            assert config['analysis_mode'] == 'multi'
            assert config['ollama']['url'] == 'http://custom:11434'
            # Check defaults were filled in
            assert 'timeout' in config['ollama']
            assert 'single_llm' in config
            assert 'multi_llm' in config
            assert 'output' in config
        finally:
            # Clean up
            os.unlink(temp.name)

    def test_decision_local_config_requires_model(self):
        with pytest.raises(ConfigurationError, match="decision.model"):
            ConfigLoader.validate_config({
                "engine": "decision",
                "decision": {"backend": "local"},
            })

    def test_decision_local_config(self):
        config = ConfigLoader.validate_config({
            "engine": "decision",
            "decision": {
                "backend": "local",
                "model": "test-decision-model",
                "min_probability": 0.7,
            },
        })

        assert config["engine"] == "decision"
        assert config["decision"]["model"] == "test-decision-model"
        assert config["decision"]["local"]["endpoint_path"] == "/v1/systemone"
        assert config["decision"]["min_probability"] == 0.7

    def test_decision_probability_validation(self):
        with pytest.raises(ConfigurationError, match="min_probability"):
            ConfigLoader.validate_config({
                "engine": "decision",
                "decision": {
                    "backend": "local",
                    "model": "test-decision-model",
                    "min_probability": 1.5,
                },
            })

    def test_decision_retry_validation(self):
        with pytest.raises(ConfigurationError, match="max_retries"):
            ConfigLoader.validate_config({
                "engine": "decision",
                "decision": {
                    "backend": "local",
                    "model": "test-decision-model",
                    "remote": {"max_retries": -1},
                },
            })
