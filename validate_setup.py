#!/usr/bin/env python3
"""
Setup Validation Script
========================
This script validates that all prerequisites are properly configured.
"""

import os
import sys
import json
import platform
import importlib
import subprocess
import requests

# Import ConfigLoader from sift module
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from sift.config import ConfigLoader
from pathlib import Path


def check_python_version():
    """Check Python version is 3.8+"""
    version = sys.version_info
    if version.major == 3 and version.minor >= 8:
        print(f"✅ Python {version.major}.{version.minor}.{version.micro}")
        return True
    else:
        print(f"❌ Python {version.major}.{version.minor}.{version.micro} - Requires Python 3.8+")
        return False


def check_uv_installation():
    """Check if UV is installed and working"""
    try:
        result = subprocess.run(['uv', '--version'], capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            version = result.stdout.strip()
            print(f"✅ UV {version}")
            return True
        else:
            print("❌ UV is installed but not working properly")
            return False
    except FileNotFoundError:
        print("❌ UV not found - Install with: curl -LsSf https://astral.sh/uv/install.sh | sh")
        return False
    except subprocess.TimeoutExpired:
        print("❌ UV command timed out")
        return False


def check_ollama_server():
    """Check if Ollama server is accessible"""
    # Charger la configuration pour récupérer l'URL d'Ollama
    config = load_config()
    ollama_url = config.get("ollama", {}).get("url", "http://localhost:11434")
    api_endpoint = f"{ollama_url}/api/tags"
    
    try:
        print(f"Connecting to Ollama server at {ollama_url}...")
        response = requests.get(api_endpoint, timeout=5)
        if response.status_code == 200:
            print("✅ Ollama server is running")
            return True, response.json()
        else:
            print(f"❌ Ollama server returned status {response.status_code}")
            return False, None
    except requests.exceptions.ConnectionError:
        print(f"❌ Cannot connect to Ollama server at {ollama_url}")
        print("   Start with: ollama serve")
        return False, None
    except requests.exceptions.Timeout:
        print(f"❌ Ollama server connection timed out (URL: {ollama_url})")
        return False, None


def load_config():
    """Load configuration using ConfigLoader"""
    try:
        # Use the same ConfigLoader as the main application
        return ConfigLoader.load_config()
    except Exception as e:
        print(f"⚠️ Error loading config.yaml: {e}")
        return None


def check_ollama_models(tags_data):
    """Check if configured models are available"""
    if not tags_data or 'models' not in tags_data:
        print("❌ Cannot retrieve model list from Ollama")
        return False
    
    # Get available models from Ollama
    available_models = [model['name'] for model in tags_data['models']]
    
    # Load config to get configured models
    config = load_config()
    configured_models = []
    
    if config:
        # Get single LLM model
        if 'single_llm' in config and 'model' in config['single_llm']:
            configured_models.append(config['single_llm']['model'])
        
        # Get multi LLM models
        if 'multi_llm' in config:
            # Add analyzer models
            if 'analyzers' in config['multi_llm']:
                for analyzer in config['multi_llm']['analyzers']:
                    if 'model' in analyzer:
                        configured_models.append(analyzer['model'])
            
            # Add reviewer model
            if 'reviewer' in config['multi_llm'] and 'model' in config['multi_llm']['reviewer']:
                configured_models.append(config['multi_llm']['reviewer']['model'])
    
    # If no configured models found, use recommended defaults
    if not configured_models:
        print("⚠️ No models found in config.yaml, checking for recommended models")
        recommended_models = ['mistral-small', 'llama3.1:8b', 'mistral:7b']
        configured_models = recommended_models
    
    # Remove duplicates
    configured_models = list(set(configured_models))
    
    # Check which configured models are available
    available_configured = [model for model in configured_models if model in available_models]
    missing_models = [model for model in configured_models if model not in available_models]
    
    if not missing_models:
        print(f"✅ All {len(configured_models)} required models are available: {', '.join(configured_models)}")
        return True
    elif available_configured:
        print(f"⚠️ Some configured models are missing")
        print(f"   Available configured models: {', '.join(available_configured)}")
        print(f"   Missing models: {', '.join(missing_models)}")
        for model in missing_models:
            print(f"   Install with: ollama pull {model}")
        return False
    else:
        print(f"❌ No configured models found in Ollama")
        print(f"   Available models: {', '.join(available_models)}")
        print(f"   Required models: {', '.join(configured_models)}")
        print(f"   Install required models with: ollama pull <model-name>")
        return False


def check_project_files():
    """Check if all required project files exist"""
    required_files = [
        'pyproject.toml',
        'parse_gitleaks_sarif.py',
        'sift.py',
        'sift/__init__.py',
        'sift/analyzer.py',
        'sift/cli.py',
        'sift/config.py',
        'sift/exceptions.py',
        'sift/config/prompts/system.prompt',
        'sift/config/prompts/reviewer.prompt',
    ]
    
    missing_files = []
    for file_path in required_files:
        if not os.path.exists(file_path):
            missing_files.append(file_path)
    
    if not missing_files:
        print("✅ All project files present")
        return True
    else:
        print(f"❌ Missing files: {', '.join(missing_files)}")
        return False


def check_dependencies():
    """Check if Python dependencies can be imported"""
    try:
        import requests
        print("✅ requests module available")
    except ImportError:
        print("❌ requests module not available")
        return False
    
    try:
        # ollama is optional, just check if it's importable
        import ollama
        print("✅ ollama module available (optional)")
    except ImportError:
        print("⚠️ ollama module not available (optional, using requests instead)")
    
    return True


def test_sarif_parsing():
    """Test SARIF parsing with example file"""
    if not os.path.exists('examples/example_gitleaks_sarif.json'):
        print("❌ Example SARIF file not found")
        return False
    
    try:
        with open('examples/example_gitleaks_sarif.json', 'r') as f:
            sarif_data = json.load(f)
        
        # Basic validation
        if 'runs' in sarif_data and len(sarif_data['runs']) > 0:
            print("✅ Example SARIF file is valid")
            return True
        else:
            print("❌ Example SARIF file format is invalid")
            return False
    except json.JSONDecodeError:
        print("❌ Example SARIF file contains invalid JSON")
        return False
    except Exception as e:
        print(f"❌ Error reading example SARIF file: {e}")
        return False


def main():
    """Main validation function"""
    print("[SETUP] GitLeaks LLM Analyzer - Setup Validation")
    print("=" * 50)
    
    checks = []
    
    print("\n[CHECK] Checking Prerequisites...")
    checks.append(("Python Version", check_python_version()))
    checks.append(("UV Installation", check_uv_installation()))
    
    print("\n[CHECK] Checking Ollama Setup...")
    ollama_ok, tags_data = check_ollama_server()
    checks.append(("Ollama Server", ollama_ok))
    
    if ollama_ok:
        checks.append(("Ollama Models", check_ollama_models(tags_data)))
    
    print("\n[CHECK] Checking Project Files...")
    checks.append(("Project Files", check_project_files()))
    checks.append(("Dependencies", check_dependencies()))
    checks.append(("SARIF Example", test_sarif_parsing()))
    
    # Summary
    print("\n" + "=" * 50)
    print("[SUMMARY] Validation Summary:")
    
    passed = 0
    for check_name, result in checks:
        status = "✅" if result else "❌"
        print(f"  {status} {check_name}")
        if result:
            passed += 1
    
    success_rate = (passed / len(checks)) * 100
    print(f"\nOverall: {passed}/{len(checks)} checks passed ({success_rate:.0f}%)")
    
    if success_rate == 100:
        print("\n✅ Setup is complete! You can now run:")
        print("   uv run sift.py ./examples/demo_prompts/ --output-dir results")
    elif success_rate >= 80:
        print("\n⚠️ Setup is mostly complete. Address the failed checks above.")
    else:
        print("\n❌ Setup needs attention. Please fix the issues above.")
        return 1
    
    return 0


if __name__ == "__main__":
    exit(main())
