"""
Tests for the analyzer module that handles LLM interactions and processing.
"""
import os
import json
import pytest
import requests
from unittest.mock import patch, mock_open, MagicMock

from sift.analyzer import LLM_MAX_TRIES, OllamaAnalyzer, OllamaConnectionError, _post_chat
from sift.exceptions import ConfigurationError

class TestOllamaAnalyzer:
    """Tests for the OllamaAnalyzer class."""
    
    def test_check_ollama_connection_success(self, mock_ollama_tags_response):
        """Test successful Ollama connection."""
        # Configure mock
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_ollama_tags_response
        
        # Initialize analyzer with a valid test config
        analyzer = OllamaAnalyzer({
            'analysis_mode': 'single',
            'ollama': {'url': 'http://test:11434', 'timeout': 30},
            'single_llm': {'model': 'mistral-small:latest', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
        })
        
        # Patch requests.get dans ce contexte uniquement
        with patch('requests.get', return_value=mock_response):
            # Test connection check
            result = analyzer.check_ollama_connection()
            assert result is True
    
    @patch('requests.get')
    def test_check_ollama_connection_failure(self, mock_get):
        """Test failed Ollama connection."""
        # Configure mock to raise ConnectionError
        mock_get.side_effect = OllamaConnectionError("Connection failed")
        
        # Initialize analyzer with a valid test config
        analyzer = OllamaAnalyzer({
            'analysis_mode': 'single',
            'ollama': {'url': 'http://test:11434', 'timeout': 30},
            'single_llm': {'model': 'test-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
        })
        
        # Test connection check raises exception
        with pytest.raises(OllamaConnectionError):
            analyzer.check_ollama_connection()
    
    @patch('requests.get')
    def test_check_ollama_missing_models(self, mock_get):
        """Test check when models are missing."""
        # Configure mock
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"models": [{"name": "model1"}]}
        mock_get.return_value = mock_response
        
        # Initialize analyzer with a test config requiring a missing model
        analyzer = OllamaAnalyzer({
            'analysis_mode': 'single',
            'ollama': {'url': 'http://test:11434', 'timeout': 30},
            'single_llm': {'model': 'missing-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
        })
        
        # Test connection check fails due to missing model
        result = analyzer.check_ollama_connection()
        assert result is False
    
    @patch('os.path.exists')
    def test_load_system_prompt(self, mock_exists):
        """Test loading system prompt."""
        test_prompt = "This is a test system prompt"
        
        # Configuration du mock pour qu'il renvoie True uniquement pour le chemin attendu
        def mock_path_exists(path):
            return path == os.path.join("sift", "config", "prompts", "system.prompt")
        
        mock_exists.side_effect = mock_path_exists
        
        with patch('builtins.open', mock_open(read_data=test_prompt)):
            with patch('sift.analyzer.OllamaAnalyzer._load_system_prompts'):
                analyzer = OllamaAnalyzer({
                    'analysis_mode': 'single',
                    'ollama': {'url': 'http://test:11434', 'timeout': 30},
                    'single_llm': {'model': 'test-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
                })
                
                # Injecter directement un mock du dictionnaire system_prompts
                analyzer.system_prompts = {'system.prompt': test_prompt}
                
                prompt = analyzer._load_system_prompt('system.prompt')
                assert prompt == test_prompt

    def test_loads_packaged_prompts_outside_the_repository(self, tmp_path, monkeypatch):
        """An installed package finds its bundled prompts from any working directory."""
        monkeypatch.chdir(tmp_path)

        analyzer = OllamaAnalyzer({
            'analysis_mode': 'multi',
            'ollama': {'url': 'http://test:11434', 'timeout': 30},
            'multi_llm': {
                'analyzers': [
                    {'model': 'a', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1},
                    {'model': 'b', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.3},
                ],
                'reviewer': {'model': 'c', 'system_prompt_file': 'sift/config/prompts/reviewer.prompt', 'temperature': 0.2},
            },
        })

        assert analyzer.system_prompts['sift/config/prompts/system.prompt']
        assert analyzer.system_prompts['sift/config/prompts/reviewer.prompt']
    
    def test_call_llm_success(self):
        """Test successful LLM call."""
        # Format de réponse pour l'API chat d'Ollama (pas generate)
        chat_api_response = {
            "model": "test-model",
            "message": {
                "role": "assistant",
                "content": '{"result": "true", "reasons": "Test reasons", "confidence": 90}'
            }
        }
        
        # Créer le mock pour requests.post
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = chat_api_response
        
        with patch('requests.post', return_value=mock_response), \
             patch('sift.analyzer.OllamaAnalyzer._load_system_prompt', return_value="Test system prompt"):
            
            # Configurer OllamaAnalyzer
            analyzer = OllamaAnalyzer({
                'analysis_mode': 'single',
                'ollama': {'url': 'http://test:11434', 'timeout': 30},
                'single_llm': {'model': 'test-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
            })
            
            # Injecter directement les system_prompts
            analyzer.system_prompts = {'system.prompt': 'Test system prompt'}
            
            # Appeler la fonction à tester
            result = analyzer._call_llm('test-model', 'system.prompt', 'Test user prompt', 0.1)
            
            # Vérifier le résultat
            assert result['success'] is True
            assert result['analysis']['result'] == 'true'
            assert 'raw_response' in result
    
    @patch('requests.post')
    @patch('sift.analyzer.OllamaAnalyzer._load_system_prompt')
    def test_call_llm_failure(self, mock_load_prompt, mock_post):
        """Test failed LLM call."""
        # Configure mocks
        mock_load_prompt.return_value = "Test system prompt"
        mock_post.side_effect = Exception("API call failed")
        
        analyzer = OllamaAnalyzer({
            'analysis_mode': 'single',
            'ollama': {'url': 'http://test:11434', 'timeout': 30},
            'single_llm': {'model': 'test-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
        })
        
        result = analyzer._call_llm('test-model', 'system.prompt', 'Test user prompt', 0.1)
        assert result['success'] is False
        assert 'error' in result
    
    @patch('sift.analyzer.OllamaAnalyzer._call_llm')
    def test_single_llm_analysis(self, mock_call_llm):
        """Test single LLM analysis flow."""
        # Configure mock to return a successful result
        mock_call_llm.return_value = {
            'success': True, 
            'analysis': {'result': 'true', 'reasons': 'Test reasons', 'confidence': 90},
            'raw_response': 'Raw response'
        }
        
        analyzer = OllamaAnalyzer({
            'analysis_mode': 'single',
            'ollama': {'url': 'http://test:11434', 'timeout': 30},
            'single_llm': {'model': 'test-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
        })
        
        result = analyzer.analyze_prompt("Test prompt")
        assert result['success'] is True
        assert result['analysis']['result'] == 'true'
        assert result['model_name'] == 'test-model'
        assert result['analysis_mode'] == 'single'
    
    @patch('sift.analyzer.OllamaAnalyzer._call_llm')
    def test_multi_llm_analysis(self, mock_call_llm):
        """Test multi-LLM analysis flow."""
        # Configure mock to return successful results for analyzers and reviewer
        mock_call_llm.side_effect = [
            # First analyzer
            {
                'success': True,
                'analysis': {'result': 'true', 'reasons': 'Test reasons 1', 'confidence': 85},
                'raw_response': 'Raw response 1'
            },
            # Second analyzer
            {
                'success': True,
                'analysis': {'result': 'false', 'reasons': 'Test reasons 2', 'confidence': 75},
                'raw_response': 'Raw response 2'
            },
            # Reviewer
            {
                'success': True,
                'analysis': {
                    'result': 'true',
                    'reasons': 'Reviewer reasons',
                    'confidence': 90,
                    'review_summary': 'Review summary'
                },
                'raw_response': 'Reviewer raw response'
            }
        ]
        
        config = {
            'analysis_mode': 'multi',
            'ollama': {'url': 'http://test:11434', 'timeout': 30},
            'multi_llm': {
                'analyzers': [
                    {'model': 'analyzer1', 'system_prompt_file': 'system.prompt', 'temperature': 0.1},
                    {'model': 'analyzer2', 'system_prompt_file': 'system.prompt', 'temperature': 0.3}
                ],
                'reviewer': {
                    'model': 'reviewer-model',
                    'system_prompt_file': 'reviewer.prompt',
                    'temperature': 0.2
                }
            },
            'output': {
                'include_raw_responses': False,
                'include_individual_analyses': True
            }
        }
        
        analyzer = OllamaAnalyzer(config)
        result = analyzer.analyze_prompt("Test prompt")
        
        assert result['success'] is True
        assert result['analysis_mode'] == 'multi'
        assert result['reviewer_model'] == 'reviewer-model'
        assert len(result['individual_analyses']) == 2
        assert 'reviewer_raw_response' not in result  # Should be excluded with include_raw_responses=False
        
    @patch('sift.analyzer.OllamaAnalyzer._call_llm')
    def test_multi_llm_with_raw_responses(self, mock_call_llm):
        """Test multi-LLM analysis with raw responses included."""
        # Configure mock to return successful results
        mock_call_llm.side_effect = [
            {'success': True, 'analysis': {'result': 'true'}, 'raw_response': 'Raw 1'},
            {'success': True, 'analysis': {'result': 'true'}, 'raw_response': 'Raw 2'},
            {'success': True, 'analysis': {'result': 'true'}, 'raw_response': 'Raw reviewer'}
        ]
        
        config = {
            'analysis_mode': 'multi',
            'ollama': {'url': 'http://test:11434', 'timeout': 30},
            'multi_llm': {
                'analyzers': [
                    {'model': 'analyzer1', 'system_prompt_file': 'system.prompt', 'temperature': 0.1},
                    {'model': 'analyzer2', 'system_prompt_file': 'system.prompt', 'temperature': 0.3}
                ],
                'reviewer': {
                    'model': 'reviewer-model',
                    'system_prompt_file': 'reviewer.prompt',
                    'temperature': 0.2
                }
            },
            'output': {
                'include_raw_responses': True,
                'include_individual_analyses': True
            }
        }
        
        analyzer = OllamaAnalyzer(config)
        result = analyzer.analyze_prompt("Test prompt")
        
        assert 'reviewer_raw_response' in result
        assert result['reviewer_raw_response'] == 'Raw reviewer'
        
        # Check individual analyses include raw responses when configured
        for analysis in result['individual_analyses']:
            assert 'raw_response' in analysis


class TestCallLlmRetry:
    """Tests for the retry behavior of LLM calls."""

    @pytest.fixture
    def analyzer(self):
        with patch('sift.analyzer.OllamaAnalyzer._load_system_prompt', return_value="Test system prompt"):
            analyzer = OllamaAnalyzer({
                'analysis_mode': 'single',
                'ollama': {'url': 'http://test:11434', 'timeout': 30},
                'single_llm': {'model': 'test-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
            })
        analyzer.system_prompts = {'system.prompt': 'Test system prompt'}
        return analyzer

    @pytest.fixture(autouse=True)
    def no_sleep(self):
        with patch.object(_post_chat.retry, 'sleep') as mock_sleep:
            yield mock_sleep

    @staticmethod
    def _ok_response():
        response = MagicMock(status_code=200)
        response.json.return_value = {"message": {"content": '{"result": "false", "reasons": "r", "confidence": 90}'}}
        return response

    @staticmethod
    def _http_error_response(status_code):
        response = MagicMock(status_code=status_code)
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(
            f"HTTP {status_code}", response=response
        )
        return response

    @patch('requests.post')
    def test_retries_connection_errors_then_succeeds(self, mock_post, analyzer, no_sleep):
        mock_post.side_effect = [
            requests.exceptions.ConnectionError("down"),
            requests.exceptions.ConnectionError("down"),
            self._ok_response(),
        ]

        result = analyzer._call_llm('test-model', 'system.prompt', 'Test user prompt')

        assert result['success'] is True
        assert mock_post.call_count == 3
        assert no_sleep.call_count == 2

    @patch('requests.post')
    def test_gives_up_after_max_tries(self, mock_post, analyzer):
        mock_post.side_effect = requests.exceptions.Timeout("slow")

        result = analyzer._call_llm('test-model', 'system.prompt', 'Test user prompt')

        assert result['success'] is False
        assert 'Timeout' in result['error']
        assert mock_post.call_count == LLM_MAX_TRIES

    @patch('requests.post')
    def test_retries_server_errors(self, mock_post, analyzer):
        mock_post.side_effect = [self._http_error_response(503), self._ok_response()]

        result = analyzer._call_llm('test-model', 'system.prompt', 'Test user prompt')

        assert result['success'] is True
        assert mock_post.call_count == 2

    @patch('requests.post')
    def test_does_not_retry_client_errors(self, mock_post, analyzer):
        mock_post.return_value = self._http_error_response(404)

        result = analyzer._call_llm('test-model', 'system.prompt', 'Test user prompt')

        assert result['success'] is False
        assert mock_post.call_count == 1
