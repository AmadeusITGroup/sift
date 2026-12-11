"""
Tests for the GitLeaks SARIF parser.
"""
import os
import json
import tempfile
import pytest
from unittest.mock import patch, mock_open

from sift import parse_gitleaks_sarif

class TestParseGitleaksSarif:
    """Tests for the SARIF parser functionality."""
    
    # Note: le module ne contient pas de fonction extract_context_lines
    # nous utilisons generate_prompt à la place pour tester la génération de prompts
    def test_generate_prompt(self):
        """Test generating a prompt from finding information."""
        finding = {
            'id': 'test-finding-id',
            'secret': 'AKIAIOSFODNN7EXAMPLE',
            'filename': 'test/path/file.txt',
            'secretLine': 'AWS_KEY=AKIAIOSFODNN7EXAMPLE',
            'rule': 'aws-access-token'
        }
        
        with tempfile.TemporaryDirectory() as tmp_dir:
            output_file = parse_gitleaks_sarif.generate_prompt(finding, tmp_dir)
            
            # Vérifier que le fichier a été créé
            assert os.path.exists(output_file)
            
            # Vérifier le contenu du fichier
            with open(output_file, 'r') as f:
                content = f.read()
                assert finding['secret'] in content
                assert finding['filename'] in content
                assert finding['secretLine'] in content
                assert finding['rule'] in content
    
    @pytest.mark.skipif(os.name == "nt", reason="POSIX file permissions")
    def test_generate_prompt_is_readable_by_owner_only(self, tmp_path):
        """Prompt files contain the secret, so other users must not be able to read them."""
        finding = {
            'id': 'test-finding-id',
            'secret': 'AKIAIOSFODNN7EXAMPLE',
            'filename': 'test/path/file.txt',
            'secretLine': 'AWS_KEY=AKIAIOSFODNN7EXAMPLE',
            'rule': 'aws-access-token'
        }
        existing = tmp_path / 'test-finding-id.prompt'
        existing.write_text('left by an earlier run')
        existing.chmod(0o644)

        output_file = parse_gitleaks_sarif.generate_prompt(finding, str(tmp_path))

        assert os.stat(output_file).st_mode & 0o777 == 0o600
        with open(output_file) as f:
            assert finding['secret'] in f.read()

    def test_extract_secret_from_sarif(self):
        """Test extracting secret information from SARIF data."""
        test_sarif = {
            "$schema": "https://schemastore.azurewebsites.net/schemas/json/sarif-2.1.0.json",
            "version": "2.1.0",
            "runs": [{
                "tool": {
                    "driver": {
                        "name": "gitleaks",
                        "rules": [
                            {"id": "aws-access-token", "name": "AWS Access Key"}
                        ]
                    }
                },
                "results": [
                    {
                        "ruleId": "aws-access-token",
                        "message": {"text": "Secret: AKIAIOSFODNN7EXAMPLE"},
                        "locations": [{
                            "physicalLocation": {
                                "artifactLocation": {"uri": "config/production.env"},
                                "region": {"startLine": 3},
                                "snippet": {"text": "AWS_KEY=AKIAIOSFODNN7EXAMPLE"}
                            }
                        }]
                    }
                ]
            }]
        }
        
        findings = parse_gitleaks_sarif.extract_secret_from_sarif(test_sarif)
        
        assert len(findings) == 1
        assert findings[0]['rule'] == "AWS Access Key"
        assert findings[0]['secret'] == "AKIAIOSFODNN7EXAMPLE"
        assert findings[0]['filename'] == "config/production.env"
        # Le snippet est ignoré pour secretLine dans l'implémentation actuelle
        assert findings[0]['secretLine'] == "Line content not available in SARIF"
    
    def test_extract_secret_from_sarif_no_runs(self):
        """Test extracting secrets from SARIF with no runs."""
        test_sarif = {
            "$schema": "https://schemastore.azurewebsites.net/schemas/json/sarif-2.1.0.json",
            "version": "2.1.0"
            # No runs section
        }
        
        findings = parse_gitleaks_sarif.extract_secret_from_sarif(test_sarif)
        assert len(findings) == 0
        
    def test_extract_secret_from_sarif_no_results(self):
        """Test extracting secrets from SARIF with no results."""
        test_sarif = {
            "$schema": "https://schemastore.azurewebsites.net/schemas/json/sarif-2.1.0.json",
            "version": "2.1.0",
            "runs": [{
                "tool": {
                    "driver": {
                        "name": "gitleaks",
                        "rules": []
                    }
                }
                # No results section
            }]
        }
        
        findings = parse_gitleaks_sarif.extract_secret_from_sarif(test_sarif)
        assert len(findings) == 0
    
    @patch('sift.parse_gitleaks_sarif.generate_prompt')
    @patch('sift.parse_gitleaks_sarif.extract_secret_from_sarif')
    def test_main_function_success(self, mock_extract, mock_generate):
        """Test the main function with successful extraction."""
        # Configure mocks
        mock_extract.return_value = [
            {'id': 'test1', 'secret': 'secret1', 'filename': 'file1.txt', 'secretLine': 'line1', 'rule': 'rule1'},
            {'id': 'test2', 'secret': 'secret2', 'filename': 'file2.txt', 'secretLine': 'line2', 'rule': 'rule2'}
        ]
        mock_generate.return_value = '/tmp/output.prompt'
        
        # Create a temporary SARIF file
        with tempfile.NamedTemporaryFile(mode='w+', suffix='.json', delete=False) as temp:
            json.dump({"runs": [{"results": [{}]}]}, temp)
            temp_path = temp.name
        
        try:
            # Test with mocked command line arguments
            with patch('sys.argv', ['parse_gitleaks_sarif.py', temp_path, '--output-dir', 'test_output']):
                result = parse_gitleaks_sarif.main()
                assert result == 0  # Success exit code
                assert mock_extract.call_count == 1
                assert mock_generate.call_count == 2  # Called for each finding
        finally:
            os.unlink(temp_path)
    
    def test_main_function_json_error(self):
        """Test the main function with invalid JSON."""
        # Create a temporary file with invalid JSON
        with tempfile.NamedTemporaryFile(mode='w+', suffix='.json', delete=False) as temp:
            temp.write("This is not valid JSON")
            temp_path = temp.name
        
        try:
            # Test with mocked command line arguments
            with patch('sys.argv', ['parse_gitleaks_sarif.py', temp_path]):
                result = parse_gitleaks_sarif.main()
                assert result == 1  # Error exit code expected for invalid JSON
        finally:
            os.unlink(temp_path)
    
    def test_main_function_no_findings(self):
        """Test the main function when no findings are found."""
        # Create a temporary SARIF file with no findings
        with tempfile.NamedTemporaryFile(mode='w+', suffix='.json', delete=False) as temp:
            json.dump({"runs": [{"results": []}]}, temp)
            temp_path = temp.name
        
        try:
            # Configure mock to return empty findings list
            with patch('sift.parse_gitleaks_sarif.extract_secret_from_sarif', return_value=[]):
                # Test with mocked command line arguments
                with patch('sys.argv', ['parse_gitleaks_sarif.py', temp_path]):
                    result = parse_gitleaks_sarif.main()
                    assert result == 0  # Success but with no findings
        finally:
            os.unlink(temp_path)
    
    def test_main_function_file_not_found(self):
        """Test the main function with non-existent file."""
        with patch('sys.argv', ['parse_gitleaks_sarif.py', 'nonexistent.sarif']):
            result = parse_gitleaks_sarif.main()
            assert result == 1  # Error exit code expected

    def test_template_path_points_to_bundled_template(self, capsys):
        """--template-path prints the template shipped inside the package, then exits."""
        with patch('sys.argv', ['sift-parse-sarif', '--template-path']):
            with pytest.raises(SystemExit) as exc:
                parse_gitleaks_sarif.main()
        assert exc.value.code == 0
        printed = capsys.readouterr().out.strip()
        assert printed == str(parse_gitleaks_sarif.TEMPLATE_PATH)
        assert parse_gitleaks_sarif.TEMPLATE_PATH.is_file()
