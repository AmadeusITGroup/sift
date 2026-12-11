#!/usr/bin/env python3
"""Backward-compatible entry point. Prefer the `sift-parse-sarif` command."""

from sift.parse_gitleaks_sarif import main

if __name__ == "__main__":
    exit(main())
