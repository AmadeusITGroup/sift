"""Tests for decision-model analysis and transports."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from sift.config import ConfigLoader
from sift.analyzer import create_analyzer
from sift.decision import (
    DecisionAnalyzer,
    FoundryDecisionClient,
    LocalDecisionClient,
    _load_system_prompt,
    build_state,
    normalize_result,
)
from sift.exceptions import ConfigurationError, DecisionConnectionError, PromptProcessingError


def decision_config(backend="local"):
    config = {
        "engine": "decision",
        "decision": {
            "backend": backend,
            "model": "test-decision-model" if backend == "local" else "",
            "system_prompt_file": "sift/config/prompts/system.prompt",
            "include_reason": True,
            "min_probability": 0.6,
            "timeout": 30,
            "local": {
                "url": "http://localhost:11434",
                "endpoint_path": "/v1/systemone",
                "keep_alive": "10m",
            },
            "remote": {
                "endpoint": "",
                "endpoint_env": "FOUNDRY_ENDPOINT",
                "deployment_env": "FOUNDRY_DEPLOYMENT",
                "auth_scheme": "",
                "auth_scheme_env": "FOUNDRY_AUTH_SCHEME",
                "api_key_env": "FOUNDRY_API_KEY",
                "bearer_token_env": "FOUNDRY_BEARER_TOKEN",
                "max_retries": 2,
            },
        },
    }
    return ConfigLoader.validate_config(config)


def response(payload, status=200, headers=None):
    mock = MagicMock()
    mock.status_code = status
    mock.headers = headers or {}
    mock.json.return_value = payload
    if status >= 400:
        mock.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status}")
    return mock


def verdict_payload(probability=0.9):
    return {
        "answers": {
            "verdict": {
                "choice": "true_positive",
                "probabilities": {
                    "true_positive": probability,
                    "false_positive": 0.05,
                    "uncertain": round(0.95 - probability, 2),
                },
            }
        },
        "usage": {"input_tokens": 100, "output_tokens": 2},
    }


def reason_payload():
    return {
        "answers": {
            "reason": {
                "choice": "high_entropy_secret",
                "probabilities": {
                    "high_entropy_secret": 0.8,
                    "documentation": 0.2,
                },
            }
        },
        "usage": {"input_tokens": 50, "output_tokens": 1},
    }


def test_build_state_uses_prompt_as_scanner_data():
    state = build_state("role", "<PracticalExperience>policy</PracticalExperience>", " finding ")
    assert state["Role"] == "role"
    assert state["SecurityScannerData"] == "finding"
    assert "policy" in state["PracticalExperience"]


def test_normalize_result_low_probability_becomes_unknown():
    result = normalize_result(verdict_payload(0.55)["answers"], min_probability=0.6)
    assert result["result"] == "unknown"
    assert result["confidence"] == 55
    assert result["verdict_probabilities"]["true"] == 0.55


def test_normalize_result_rejects_malformed_answers():
    with pytest.raises(PromptProcessingError, match="verdict"):
        normalize_result({}, min_probability=0.6)


@patch("sift.decision.requests.post")
def test_local_analyzer_asks_verdict_and_reason_separately(mock_post):
    mock_post.side_effect = [response(verdict_payload()), response(reason_payload())]
    analyzer = DecisionAnalyzer(decision_config())

    result = analyzer.analyze_prompt("scanner finding")

    assert result["success"] is True
    assert result["analysis"]["result"] == "true"
    assert result["analysis"]["reason_category"] == "high_entropy_secret"
    assert result["analysis"]["usage"] == {"input_tokens": 150, "output_tokens": 3}
    assert mock_post.call_count == 2
    first_body = mock_post.call_args_list[0].kwargs["json"]
    second_body = mock_post.call_args_list[1].kwargs["json"]
    assert set(first_body["questions"]) == {"verdict"}
    assert set(second_body["questions"]) == {"reason"}
    assert first_body["keep_alive"] == "10m"


@patch("sift.decision.requests.post")
def test_local_analyzer_can_skip_reason(mock_post):
    mock_post.return_value = response(verdict_payload())
    config = decision_config()
    config["decision"]["include_reason"] = False
    analyzer = DecisionAnalyzer(config)

    result = analyzer.analyze_prompt("scanner finding")

    assert result["success"] is True
    assert result["analysis"]["reasons"] == "No reason category requested"
    assert mock_post.call_count == 1


def test_factory_selects_decision_analyzer():
    assert isinstance(create_analyzer(decision_config()), DecisionAnalyzer)


@patch("sift.decision.requests.get")
def test_local_connection_checks_configured_model(mock_get):
    mock_get.return_value = response({"models": [{"name": "test-decision-model:latest"}]})
    client = LocalDecisionClient(decision_config()["decision"])
    assert client.check_connection() is True


@patch("sift.decision.requests.post", side_effect=requests.Timeout("slow"))
def test_local_timeout_is_explicit(mock_post):
    client = LocalDecisionClient(decision_config()["decision"])
    with pytest.raises(DecisionConnectionError, match="timed out"):
        client.ask({"Role": "role"}, {"verdict": {}})


@patch.dict(
    "os.environ",
    {
        "FOUNDRY_ENDPOINT": "https://example.invalid",
        "FOUNDRY_DEPLOYMENT": "remote-deployment",
        "FOUNDRY_API_KEY": "test-key",
    },
    clear=True,
)
@patch("sift.decision.requests.post")
def test_remote_analyzer_bundles_questions_and_uses_api_key(mock_post):
    payload = verdict_payload()
    payload["answers"].update(reason_payload()["answers"])
    mock_post.return_value = response(payload)
    analyzer = DecisionAnalyzer(decision_config("foundry"))

    result = analyzer.analyze_prompt("scanner finding")

    assert result["success"] is True
    request = mock_post.call_args
    assert request.args[0].endswith("/providers/microsoft/v1/systemone")
    assert set(request.kwargs["json"]["questions"]) == {"verdict", "reason"}
    assert request.kwargs["headers"]["api-key"] == "test-key"
    assert request.kwargs["json"]["model"] == "remote-deployment"


@patch.dict(
    "os.environ",
    {
        "FOUNDRY_ENDPOINT": "https://example.invalid",
        "FOUNDRY_DEPLOYMENT": "remote-deployment",
        "FOUNDRY_AUTH_SCHEME": "bearer",
        "FOUNDRY_BEARER_TOKEN": "test-token",
    },
    clear=True,
)
def test_remote_bearer_authentication():
    client = FoundryDecisionClient(decision_config("foundry")["decision"])
    assert client.headers["Authorization"] == "Bearer test-token"
    assert "api-key" not in client.headers


@patch.dict("os.environ", {}, clear=True)
def test_remote_requires_endpoint():
    with pytest.raises(ConfigurationError, match="endpoint"):
        FoundryDecisionClient(decision_config("foundry")["decision"])


@patch.dict(
    "os.environ",
    {
        "FOUNDRY_ENDPOINT": "https://example.invalid",
        "FOUNDRY_DEPLOYMENT": "remote-deployment",
    },
    clear=True,
)
def test_remote_requires_api_key():
    with pytest.raises(ConfigurationError, match="API key"):
        FoundryDecisionClient(decision_config("foundry")["decision"])


@patch.dict(
    "os.environ",
    {
        "FOUNDRY_ENDPOINT": "https://example.invalid",
        "FOUNDRY_DEPLOYMENT": "remote-deployment",
        "FOUNDRY_API_KEY": "test-key",
    },
    clear=True,
)
@patch("sift.decision.time.sleep")
@patch("sift.decision.requests.post")
def test_remote_retries_rate_limit(mock_post, mock_sleep):
    mock_post.side_effect = [
        response({}, status=429, headers={"Retry-After": "0"}),
        response(verdict_payload()),
    ]
    client = FoundryDecisionClient(decision_config("foundry")["decision"])

    answers, usage = client.ask({"Role": "role"}, {"verdict": {}})

    assert answers["verdict"]["choice"] == "true_positive"
    assert usage["input_tokens"] == 100
    assert mock_post.call_count == 2
    mock_sleep.assert_called_once_with(0.0)


@patch("sift.decision.requests.post")
def test_analyzer_reports_protocol_error(mock_post):
    mock_post.return_value = response({"unexpected": "response"})
    analyzer = DecisionAnalyzer(decision_config())

    result = analyzer.analyze_prompt("scanner finding")

    assert result["success"] is False
    assert "answers" in result["error"]


def test_loads_packaged_prompt_outside_the_repository(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert _load_system_prompt("sift/config/prompts/system.prompt")

