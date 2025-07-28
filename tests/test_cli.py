"""
Tests for the command line interface and processing logic.
"""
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
            assert args.analysis_mode is None
            assert not args.verbose
        
        # Test with all arguments
        args = parser.parse_args(['prompt_dir', '--config', 'custom.yaml', 
                                '--output-dir', 'output', '--analysis-mode', 'multi', '--verbose'])
        assert args.prompts_directory == 'prompt_dir'
        assert args.config == 'custom.yaml'
        assert args.output_dir == 'output'
        assert args.analysis_mode == 'multi'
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
            mock_process.return_value = {'total': 5, 'success': 5, 'errors': 0, 'true_positives': 2, 'false_positives': 3}
            with patch('sift.cli.ConfigLoader.load_config') as mock_config:
                mock_config.return_value = {
                    'analysis_mode': 'single',
                    'ollama': {'url': 'http://test-url:11434', 'timeout': 30},
                    'single_llm': {'model': 'test-model', 'system_prompt_file': 'sift/config/prompts/system.prompt', 'temperature': 0.1}
                }
                with patch('sift.cli.OllamaAnalyzer') as mock_analyzer_class:
                    mock_instance = MagicMock()
                    # Important: make check_ollama_connection return True
                    mock_instance.check_ollama_connection.return_value = True
                    mock_analyzer_class.return_value = mock_instance
                    with patch('sift.cli.create_argument_parser') as mock_create_parser:
                        mock_parser = MagicMock()
                        mock_args = MagicMock()
                        mock_args.prompts_directory = 'test_dir'
                        mock_args.config = 'config.yaml'
                        mock_args.output_dir = 'output'
                        mock_args.analysis_mode = None
                        mock_args.verbose = False
                        mock_parser.parse_args.return_value = mock_args
                        mock_create_parser.return_value = mock_parser
                        
                        # Run the main function
                        result = main()
                        
                        # Verify it returns success
                        assert result == 0
