#!/usr/bin/env python3
"""
SIFT - Smart Intelligent Finding Triaging
========================================

Main entry point for SIFT (Smart Intelligent Finding Triaging) tool.
This script provides a clean, modular interface to the SIFT package.

Usage:
    python sift.py <prompts_directory> [--config <config_file>] [--output-dir <output_directory>] [--engine <llm|decision>] [--analysis-mode <single|multi>] [--decision-backend <local|foundry>] [--verbose]

Dependencies:
    - requests
    - pyyaml
    - ollama (optional, for easier integration)
    - tenacity
"""

import sys
from sift.cli import main

if __name__ == "__main__":
    exit(main())
