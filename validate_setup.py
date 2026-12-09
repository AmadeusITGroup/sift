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


def check_ollama_server(config):
    """Check if Ollama server is accessible"""
    if config.get("engine", "llm") == "decision":
        ollama_url = config.get("decision", {}).get("local", {}).get(
            "url", "http://localhost:11434"
        )
    else:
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


def check_ollama_models(tags_data, config):
    """Check if configured models are available"""
    if not tags_data or 'models' not in tags_data:
        print("❌ Cannot retrieve model list from Ollama")
        return False
    
    # Get available models from Ollama
    available_models = [model['name'] for model in tags_data['models']]
    
    configured_models = []
    
    if config:
        if config.get("engine", "llm") == "decision":
            model = config.get("decision", {}).get("model")
            if model:
                configured_models.append(model)
        else:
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
    def _is_available(model):
        # Same rule as LocalDecisionClient: an explicit tag must match exactly,
        # an untagged name only matches its implicit ":latest" tag.
        if ":" in model:
            return model in available_models
        return model in available_models or f"{model}:latest" in available_models

    available_configured = [model for model in configured_models if _is_available(model)]
    missing_models = [model for model in configured_models if model not in available_configured]
    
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


def check_foundry_config(config):
    """Check required remote decision settings without making a billable request."""
    decision = config.get("decision", {})
    remote = decision.get("remote", {})
    endpoint = remote.get("endpoint") or os.environ.get(
        remote.get("endpoint_env", "FOUNDRY_ENDPOINT"), ""
    )
    deployment = decision.get("model") or os.environ.get(
        remote.get("deployment_env", "FOUNDRY_DEPLOYMENT"), ""
    )
    # Normalize exactly like FoundryDecisionClient so validation matches runtime.
    auth_scheme = str(remote.get("auth_scheme") or "").strip().lower()
    if not auth_scheme:
        auth_scheme = os.environ.get(
            remote.get("auth_scheme_env", "FOUNDRY_AUTH_SCHEME"), "api-key"
        ).strip().lower()
    # Never echo the configured value: a misplaced secret would be printed.
    if auth_scheme not in {"api-key", "bearer"}:
        print("❌ Invalid remote auth scheme (must be 'api-key' or 'bearer')")
        return False
    # Only fixed labels are reported for the credential; neither its value nor
    # the name of the variable holding it is printed.
    if auth_scheme == "bearer":
        credential_present = bool(
            os.environ.get(remote.get("bearer_token_env", "FOUNDRY_BEARER_TOKEN"), "")
        )
        credential_label = "bearer token (decision.remote.bearer_token_env)"
    else:
        credential_present = bool(
            os.environ.get(remote.get("api_key_env", "FOUNDRY_API_KEY"), "")
        )
        credential_label = "API key (decision.remote.api_key_env)"

    missing = []
    if not endpoint:
        missing.append(remote.get("endpoint_env", "FOUNDRY_ENDPOINT"))
    if not deployment:
        missing.append(remote.get("deployment_env", "FOUNDRY_DEPLOYMENT"))
    if not credential_present:
        missing.append(credential_label)
    if missing:
        print(f"❌ Missing remote decision settings: {', '.join(missing)}")
        return False
    print("✅ Remote decision configuration is present")
    return True


def check_project_files():
    """Check if all required project files exist"""
    required_files = [
        'pyproject.toml',
        'parse_gitleaks_sarif.py',
        'sift.py',
        'sift/__init__.py',
        'sift/analyzer.py',
        'sift/decision.py',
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
    print("[SETUP] SIFT Analyzer - Setup Validation")
    print("=" * 50)
    
    checks = []
    
    print("\n[CHECK] Checking Prerequisites...")
    checks.append(("Python Version", check_python_version()))
    checks.append(("UV Installation", check_uv_installation()))
    
    config = load_config()
    if config is None:
        return 1

    if (
        config.get("engine", "llm") == "decision"
        and config.get("decision", {}).get("backend") == "foundry"
    ):
        print("\n[CHECK] Checking Remote Decision Setup...")
        checks.append(("Remote Decision Configuration", check_foundry_config(config)))
    else:
        print("\n[CHECK] Checking Ollama Setup...")
        ollama_ok, tags_data = check_ollama_server(config)
        checks.append(("Ollama Server", ollama_ok))

        if ollama_ok:
            checks.append(("Ollama Models", check_ollama_models(tags_data, config)))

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
