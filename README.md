Copyright (C) 2025 Amadeus S.A.S.
See the end of the file for license conditions.

# SIFT (**S**mart **I**ntelligent **F**inding **T**riaging)

**SIFT** (**S**mart **I**ntelligent **F**inding **T**riaging) automatically analyzes GitLeaks security findings using either Large Language Models (LLMs) or decision models. It helps reduce false positives and identifies ambiguous findings that need human review.

## 🚀 Overview

SIFT analyzes secrets detected by GitLeaks, providing:
- **Intelligent Analysis**: AI-powered classification of true vs false positives
- **Multi-LLM Support**: choosing between single-LLM or multi-LLM analysis modes for enhanced accuracy
- **Decision Model Support**: local Ollama or remote Azure AI Foundry inference using the SystemOne protocol
- **Context-Aware**: considering file paths, content context, and code patterns
- **Confidence Scoring**: providing confidence levels for each analysis
- **Human Review Routing**: low-confidence or uncertain decisions return `unknown`
- **Consensus Analysis**: multi-LLM mode uses reviewer consensus for improved reliability
- **Batch Processing**: efficiently processing multiple findings at once

## 📋 Prerequisites

### 1. Install GitLeaks

First, install GitLeaks to scan your repositories for secrets:

```bash
# On Linux/macOS using Homebrew
brew install gitleaks

# On Linux using curl
curl -sSfL https://raw.githubusercontent.com/gitleaks/gitleaks/master/scripts/install.sh | sh -s -- -b /usr/local/bin

# On Windows using Chocolatey
choco install gitleaks

# Or download from GitHub releases
# Visit: https://github.com/gitleaks/gitleaks/releases
```

Verify the installation:
```bash
gitleaks version
```

### 2. Install Ollama (for Local Analysis)

Install Ollama on your system:

```bash
# On Linux
curl -fsSL https://ollama.com/install.sh | sh

# On macOS
brew install ollama

# Or visit https://ollama.com/download for other installation methods
```

### 3. Install Models

Download suitable models for analysis. Choose the model(s) based on your preferred analysis mode:

#### For Single-LLM Mode (Default)
```bash
# Recommended model
ollama pull mistral-small

# Alternative models
ollama pull llama3.1:8b
ollama pull codellama:13b
ollama pull mistral:7b
```

#### For Multi-LLM Mode (Enhanced Accuracy)
```bash
# Recommended combination for multi-LLM analysis
ollama pull mistral-small      # Analyzer 1
ollama pull llama3.1:8b        # Analyzer 2  
ollama pull qwen2.5:14b        # Reviewer (larger model for final decision)

# Alternative combinations
# Fast processing
ollama pull mistral-small && ollama pull phi3:3.8b

# Balanced performance
ollama pull mistral-small && ollama pull gemma2:9b
```

#### For Local Decision Mode

Install a decision model that exposes Ollama's `/v1/systemone` endpoint, then set its
name in `decision.model`. SIFT does not assume a particular local model.

Remote decision mode does not require a local model. It requires an Azure AI Foundry
deployment and credentials supplied through environment variables.

### 4. Start Ollama Server (for Local Analysis)

Start the Ollama server (usually starts automatically after installation):

```bash
ollama serve
```

The server will run on `http://localhost:11434` by default.

### 5. Install SIFT

Install the `amadeus-sift` package from PyPI. It provides the `sift` and
`sift-parse-sarif` commands:

```bash
pipx install amadeus-sift
# or
uv tool install amadeus-sift
```

To work from a clone of this repository instead, use UV:

```bash
# Install UV if you haven't already
curl -LsSf https://astral.sh/uv/install.sh | sh

# Or for macOS
brew install uv

# Install project dependencies
uv sync
```

The examples below use `uv run sift.py` and `uv run parse_gitleaks_sarif.py`
from a clone. With the installed package, use `sift` and `sift-parse-sarif`
instead, from any directory.

## 🛠️ Usage

### Step 1: Generate GitLeaks SARIF Report

First, run GitLeaks on your repository to generate a SARIF report using a custom report format:

```bash
# Scan a repository and generate an output in SARIF format
gitleaks detect --source /path/to/your/repo --report-format template --report-template sift/templates/sift.tmpl --report-path findings.sarif

# With the installed package, the template ships with it
gitleaks detect --source /path/to/your/repo --report-format template --report-template "$(sift-parse-sarif --template-path)" --report-path findings.sarif
```

### Step 2: Parse SARIF File

Extract findings from the SARIF file and generate prompts:

```bash
# Using UV
uv run parse_gitleaks_sarif.py findings.sarif --output-dir ./prompts

# Or directly with Python
python parse_gitleaks_sarif.py findings.sarif --output-dir ./prompts

# Or with the installed package
sift-parse-sarif findings.sarif --output-dir ./prompts
```

This will create `.prompt` files in the `./prompts` directory, one for each secret finding.

> **Note**: each `.prompt` file contains the detected secret in clear text, because the
> model needs to see the value to judge it. The files are readable only by you. Delete
> them once the analysis is done, and don't commit them.

### Step 3: Configure the Analysis Engine

Create a configuration file to control analysis behavior:

```bash
# Copy default configuration
cp config.yaml my_config.yaml

# Edit my_config.yaml to customize settings
```

The default `engine: llm` retains the existing single/multi behavior. Set
`engine: decision` and choose `decision.backend: local|foundry` to use a decision model.

### Step 4: Analyze Findings

Send the prompts to the configured analysis engine:

#### Single-LLM Mode (Default)
```bash
# Using configuration file
uv run sift.py ./prompts --config my_config.yaml

# Or with command line override
uv run sift.py ./prompts --analysis-mode single
```

#### Multi-LLM Mode (Enhanced Accuracy)
```bash
# Using configuration file
uv run sift.py ./prompts --analysis-mode multi

# With verbose output to see individual analyses
uv run sift.py ./prompts --analysis-mode multi --verbose
```

#### Local Decision Model

```bash
cp examples/config-examples/decision-local.yaml my_config.yaml
# Replace <local-decision-model> in my_config.yaml
uv run sift.py ./prompts --config my_config.yaml
```

The local backend sends verdict and reason questions separately to
`http://127.0.0.1:11434/v1/systemone` by default.

#### Remote Decision Model

```bash
export FOUNDRY_ENDPOINT="https://<resource>.services.ai.azure.com"
export FOUNDRY_DEPLOYMENT="<deployment-name>"
export FOUNDRY_API_KEY="<api-key>"

uv run sift.py ./prompts \
  --config examples/config-examples/decision-foundry.yaml
```

For bearer authentication, set `FOUNDRY_AUTH_SCHEME=bearer` and
`FOUNDRY_BEARER_TOKEN`. Credentials are read from the environment and are never
written to result files.

The engine and backend can also be overridden with `--engine` and
`--decision-backend`.

## 🎯 Demo

Try SIFT with the provided demo examples to see how it works in practice.

### Quick Demo

The `examples/` directory contains sample data to demonstrate SIFT's capabilities:

```bash
# Navigate to the project directory
cd /path/to/sift

# Analyze the demo prompts (generated from example GitLeaks findings)
uv run sift.py examples/demo_prompts --output-dir ./demo_output
```

### Demo Examples

The demo includes three realistic scenarios:

#### 1. **Production Secret** (True Positive)
**File**: `config/production.env`  
**Finding**: AWS Access Token `AKIA1234567890ABCDEF`
```bash
AWS_ACCESS_KEY_ID=AKIA1234567890ABCDEF
```
**SIFT Analysis**: ✅ **TRUE POSITIVE** (Confidence: 85%)
> *"This appears to be a legitimate secret. The file path and context suggest this is production configuration, and the secret format appears to be well-formed with high entropy."*

#### 2. **Documentation Example** (False Positive)
**File**: `docs/README.md`  
**Finding**: Generic API Key `sk-1234567890abcdef1234567890abcdef`
```bash
export API_KEY=sk-1234567890abcdef1234567890abcdef
```
**SIFT Analysis**: ❌ **FALSE POSITIVE** (Confidence: 95%)
> *"This appears to be a documentation example or placeholder value. The file path contains 'docs/' and the secret format suggests this is documentation rather than a real secret."*

#### 3. **Configuration Template** (False Positive)
**File**: `examples/config.example.js`  
**Finding**: Generic API Key `YOUR_API_KEY_HERE`
```javascript
apiKey: 'YOUR_API_KEY_HERE',
```
**SIFT Analysis**: ❌ **FALSE POSITIVE** (Confidence: 95%)
> *"This appears to be a documentation example or placeholder value. The file path contains 'examples/' and the secret value looks like a placeholder."*

### Complete Demo Workflow

Follow this complete workflow to experience SIFT from SARIF input to final analysis:

```bash
# 1. Start with the example SARIF file
ls examples/example_gitleaks_sarif.json

# 2. Parse the SARIF file to generate prompts
uv run parse_gitleaks_sarif.py examples/example_gitleaks_sarif.json --output-dir ./demo_prompts

# 3. Analyze with SIFT (single-LLM mode)
uv run sift.py ./demo_prompts --output-dir ./demo_results

# 4. Or try multi-LLM mode for enhanced accuracy
uv run sift.py ./demo_prompts --analysis-mode multi --output-dir ./demo_results_multi

# 5. View the results
ls -la ./demo_results/
cat ./demo_results/*.json
```

### Expected Output Structure

Each analysis produces a JSON result like this:

```json
{
  "timestamp": "2025-07-21T13:46:42.184983",
  "prompt_file": "aws-access-token_config_production.env_12.prompt",
  "engine": "llm",
  "backend": "ollama",
  "model_name": "mistral-small",
  "analysis": {
    "result": "true",
    "reasons": "This appears to be a legitimate secret...",
    "confidence": 85
  }
}
```

Try the demo to see how SIFT can dramatically reduce false positives in your security scanning workflow!


### Advanced Usage

#### Custom Ollama Server

If your Ollama server is running on a different host/port, update your configuration file:

```yaml
# Edit your config.yaml
ollama:
  url: "http://your-server:11434"
  timeout: 120
```

Then run with the custom configuration:

```bash
uv run sift.py ./prompts --config my_config.yaml
```

For a local decision backend, configure the URL under `decision.local.url`
instead.

#### Verbose Output

For detailed processing information:

```bash
uv run sift.py ./prompts --verbose
```

## 📁 Output Format

The analysis results are saved as JSON files with the following structure:

```json
{
  "timestamp": "2024-01-15T10:30:00.123456",
  "prompt_file": "finding_123.prompt",
  "engine": "decision",
  "backend": "local",
  "model_name": "configured-decision-model",
  "analysis": {
    "result": "unknown",
    "reasons": "Found in documentation: sample keys, format examples, tutorial placeholders",
    "confidence": 55,
    "verdict_probabilities": {
      "true": 0.45,
      "false": 0.20,
      "unknown": 0.35
    },
    "reason_category": "documentation"
  }
}
```

### Analysis Fields

- **result**: `"true"` for true positive, `"false"` for false positive, or `"unknown"` for human review
- **reasons**: Detailed explanation of the analysis
- **confidence**: Confidence level as a percentage (0-100%)
- **verdict_probabilities**: Decision-model probabilities for all verdict choices
- **reason_category/reason_probabilities**: Optional decision-model reason metadata
- **usage/seconds**: Optional service usage and request-duration metadata

## 🧠 How It Works

### Single-LLM Mode
1. **SARIF Parsing**: Extracts secret findings from GitLeaks SARIF output
2. **Prompt Generation**: Creates structured prompts for each finding with context
3. **LLM Analysis**: Sends prompts to Ollama with a specialized system prompt
4. **Result Processing**: Parses and structures the AI analysis results

### Multi-LLM Mode (Advanced)
1. **SARIF Parsing**: Same as single-LLM mode
2. **Prompt Generation**: Same as single-LLM mode
3. **Dual Analysis**: Two different LLMs independently analyze each finding
4. **Reviewer Consensus**: A third "reviewer" LLM synthesizes the analyses
5. **Final Decision**: Provides enhanced accuracy through consensus

### Decision Model Mode
1. **SARIF Parsing and Prompt Generation**: Uses the same SIFT workflow as LLM mode
2. **State Construction**: Separates the security finding from the reusable policy
3. **Choice Scoring**: Sends explicit verdict and optional reason questions
4. **Result Processing**: Maps choices and probabilities to `true`, `false`, or `unknown`

> **Performance**: A decision-model triage consumes only about **1,000 tokens** per
> finding and is **much faster and cheaper** than an LLM analysis. Because it scores a
> small set of predefined choices instead of generating free-form text, latency and token
> cost stay low and predictable — typically around 2x faster per finding than single-LLM
> mode, with a fraction of the output tokens.
>
> **Note**: with the `local` backend and `include_reason: true` (the default), each
> finding results in **two** requests (one for the verdict, one for the reason), which
> roughly doubles latency. The `foundry` backend sends both questions in a single
> request. Set `include_reason: false` to halve local requests. The figures above are
> indicative and have not been re-measured for the two-request local flow.

## 🤖 Multi-LLM Analysis Benefits

### Why Use Multiple LLMs?

- **Reduced Bias**: Different models have different training and biases
- **Higher Accuracy**: Consensus approach reduces individual model errors
- **Transparency**: See how different models analyze the same data
- **Reliability**: Triple-check approach for critical security decisions

### Analysis Flow

```
Security Alert
     |
     v
┌─────────────────┐    ┌─────────────────┐
│   Analyzer 1    │    │   Analyzer 2    │
│ (e.g. Mistral)  │    │ (e.g. Llama)    │
└─────────────────┘    └─────────────────┘
     |                          |
     v                          v
┌─────────────────────────────────────────┐
│            Reviewer LLM                 │
│    (e.g. Qwen - Larger Model)           │
│     Resolves conflicts & decides        │
└─────────────────────────────────────────┘
     |
     v
Final Recommendation
```

## 🔧 Configuration

### System Prompt

The AI analysis behavior is controlled by the `system.prompt` file. You can modify this file to:
- Adjust analysis criteria
- Add domain-specific rules
- Customize output format

## 🧪 Testing Your Setup

### Quick Setup Test

Run the setup test script to verify your configuration:

```bash
# Test your current setup
uv run validate_setup.py

```

This will check:
- Dependencies installation
- The selected local or remote backend configuration
- Ollama server/model availability when a local backend is selected
- Configuration file validity
- System prompt files
- Basic analysis functionality

### Example Configurations

Use pre-configured examples for common scenarios:

```bash
# Fast single-LLM analysis
cp examples/config-examples/single-fast.yaml my_config.yaml

# Balanced multi-LLM analysis
cp examples/config-examples/multi-balanced.yaml my_config.yaml

# Local decision analysis
cp examples/config-examples/decision-local.yaml my_config.yaml

# Remote decision analysis
cp examples/config-examples/decision-foundry.yaml my_config.yaml

```

### Running Tests

Run the test suite to verify functionality:

```bash
# Run tests
uv run pytest

```

## 🔍 Troubleshooting

### Common Issues

**Ollama Connection Errors:**
```bash
# Check if Ollama is running
ollama list

# Restart Ollama service
ollama serve
```

**Model Not Found:**
```bash
# List available models
ollama list

# Pull the required model
ollama pull mistral-small
```

**Remote Decision Authentication Errors:**
- Check `FOUNDRY_ENDPOINT` and `FOUNDRY_DEPLOYMENT`.
- For API-key authentication, set `FOUNDRY_API_KEY`.
- For bearer authentication, set `FOUNDRY_AUTH_SCHEME=bearer` and
  `FOUNDRY_BEARER_TOKEN`.

**Unexpected `unknown` Results:**
- Review `analysis.verdict_probabilities`.
- Lower `decision.min_probability` only if the increased automation risk is acceptable.
- Keep `unknown` findings in the human-review queue rather than coercing them to a boolean.

**Memory Issues:**
- Use smaller models (mistral:7b instead of larger ones)
- Process fewer files at once
- Ensure sufficient RAM (8GB+ recommended)

### Debug Mode

Run with verbose output to see detailed processing:

```bash
uv run sift.py ./prompts --verbose
```

## 🤝 Contributing

We welcome contributions to this project! 
If you have an idea for a new feature, bug fix, or improvement, please open an issue or submit a pull request. Before contributing, please read our [contributing guidelines](./CONTRIBUTING.md).

# License

Copyright 2025 Amadeus S.A.S.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.


## 📚 Additional Resources

- [GitLeaks Documentation](https://github.com/gitleaks/gitleaks#readme)
- [Ollama](https://ollama.com/)
- [SARIF Format Specification](https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html)

---

**Happy Secret Hunting! 🔍🤖**
