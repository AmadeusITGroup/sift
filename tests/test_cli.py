"""
Tests for the command line interface and processing logic.
"""
import json
import os
import pytest
from unittest.mock import patch, MagicMock, mock_open

from sift.cli import setup_logging, process_prompts_directory, create_argument_parser, main

class TestCLI:
    """Tests for the CLI module."""
    
    def test_argument_parser(self):
        """Test the argument parser creation."""
        # Test the parser creation
        parser = create_argument_parser()
        
        # Test with minimum required arguments
        with patch('sys.argv', ['sift.py', 'prompt_dir']):
            args = parser.parse_args(['prompt_dir'])
            assert args.prompts_directory == 'prompt_dir'
            assert args.config == 'config.yaml'
            assert args.output_dir == './analysis_results'
            assert args.engine is None
            assert args.analysis_mode is None
            assert args.decision_backend is None
            assert not args.verbose
        
        # Test with all arguments
        args = parser.parse_args(['prompt_dir', '--config', 'custom.yaml', 
                                '--output-dir', 'output', '--engine', 'decision',
                                '--decision-backend', 'foundry', '--analysis-mode', 'multi',
                                '--verbose'])
        assert args.prompts_directory == 'prompt_dir'
        assert args.config == 'custom.yaml'
        assert args.output_dir == 'output'
        assert args.engine == 'decision'
        assert args.analysis_mode == 'multi'
        assert args.decision_backend == 'foundry'
        assert args.verbose
    
    @patch('logging.FileHandler')
    @patch('logging.StreamHandler')
    def test_setup_logging(self, mock_stream_handler, mock_file_handler):
        """Test logging setup with different verbosity levels."""
        # Test normal logging
        setup_logging(verbose=False)
        mock_file_handler.assert_called_once()
        
        # Reset mocks
        mock_stream_handler.reset_mock()
        mock_file_handler.reset_mock()
        
        # Test verbose logging
        setup_logging(verbose=True)
        mock_file_handler.assert_called_once()
        
    @patch('os.makedirs')
    @patch('os.path.exists', return_value=True)
    @patch('os.path.isdir', return_value=True)
    def test_process_prompts_directory_checks(self, mock_isdir, mock_exists, mock_makedirs):
        """Test additional process_prompts_directory behaviors"""
        # Mock necessary components for successful execution
        with patch('sift.cli.process_prompts_directory') as mock_process:
            # Important: set errors=0 to make main() return 0 and include true/false positive counts
            mock_process.return_value = {
                'total': 5,
                'success': 5,
                'errors': 0,
                'true_positives': 2,
                'false_positives': 3,
                'unknown': 0,
            }
            with patch('sift.cli.ConfigLoader.load_config') as mock_config:
                mock_config.return_value = {
                    'engine': 'llm',
                    'analysis_mode': 'single',
                    'ollama': {'url': 'http://test-url:11434', 'timeout': 30},
                    'single_llm': {'model': 'test-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
                }
                with patch('sift.cli.create_analyzer') as mock_analyzer_factory:
                    mock_instance = MagicMock()
                    mock_instance.check_connection.return_value = True
                    mock_instance.model_name = 'test-model'
                    mock_analyzer_factory.return_value = mock_instance
                    with patch('sift.cli.create_argument_parser') as mock_create_parser:
                        mock_parser = MagicMock()
                        mock_args = MagicMock()
                        mock_args.prompts_directory = 'test_dir'
                        mock_args.config = 'config.yaml'
                        mock_args.output_dir = 'output'
                        mock_args.engine = None
                        mock_args.analysis_mode = None
                        mock_args.decision_backend = None
                        mock_args.verbose = False
                        mock_parser.parse_args.return_value = mock_args
                        mock_create_parser.return_value = mock_parser
                        
                        # Run the main function
                        result = main()
                        
                        # Verify it returns success
                        assert result == 0

    def test_process_prompts_directory_counts_unknown(self, tmp_path):
        prompts = tmp_path / "prompts"
        output = tmp_path / "output"
        prompts.mkdir()
        (prompts / "finding.prompt").write_text("scanner finding", encoding="utf-8")

        analyzer = MagicMock()
        analyzer.engine_name = "decision"
        analyzer.backend_name = "local"
        analyzer.model_name = "test-decision-model"
        analyzer.analyze_prompt.return_value = {
            "success": True,
            "analysis": {
                "result": "unknown",
                "reasons": "Low confidence",
                "confidence": 55,
                "verdict_probabilities": {
                    "true": 0.45,
                    "false": 0.20,
                    "unknown": 0.35,
                },
            },
            "analysis_mode": "single",
            "engine": "decision",
            "backend": "local",
            "model_name": "test-decision-model",
        }

        results = process_prompts_directory(str(prompts), str(output), analyzer)

        assert results["unknown"] == 1
        assert results["success"] == 1
        saved = json.loads((output / "finding.json").read_text(encoding="utf-8"))
        assert saved["engine"] == "decision"
        assert saved["backend"] == "local"
        assert saved["analysis"]["result"] == "unknown"
