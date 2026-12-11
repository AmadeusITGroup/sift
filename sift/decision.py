"""Decision-model analyzer and SystemOne transports."""

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

import requests

from .exceptions import (
    ConfigurationError,
    DecisionConnectionError,
    PromptProcessingError,
)

logger = logging.getLogger("sift.decision")

REASONS = {
    "high_entropy_secret": (
        "MANDATORY_TRUE_POSITIVE: a well formatted secret of any kind with a high entropy value"
    ),
    "documentation": (
        "Found in documentation: sample keys, format examples, tutorial placeholders"
    ),
    "low_entropy": "Low entropy value: simple patterns, repeated characters, common words",
    "encoded_non_sensitive": (
        "Encoded but non-sensitive data: images, binary data, hashes used for comparison"
    ),
    "non_production": (
        "Non-production environment: development, local or staging configuration"
    ),
    "test_data": "Test data: fixtures with mock credentials, unit test inputs/outputs",
    "build_artifacts": "Build artifacts: compiled code, generated documentation, build logs",
    "file_context": (
        "File context and location: /test/ directories, example.config.js, sample.env, .git"
    ),
    "variable_name_only": (
        "Variable names that look like secrets: password_length, key_format, format constants"
    ),
    "commented_out": (
        "Commented-out code: commented example configurations or debugging statements"
    ),
    "generated_mock_data": (
        "Generated mock data: random strings for testing, generated UUIDs or identifiers"
    ),
}

VERDICTS = {
    "true_positive": "true",
    "false_positive": "false",
    "uncertain": "unknown",
}

VERDICT_QUESTION = {
    "type": "choice",
    "instructions": (
        "Following the PracticalExperience, what is the verdict on this security alert? "
        "Commit to true_positive or false_positive whenever the evidence allows."
    ),
    "criteria": {
        "true_positive": (
            "TRUE POSITIVE: a real, well-formatted high-entropy secret, or a value with a "
            "recognizable live-credential prefix or shape in real source or configuration."
        ),
        "false_positive": (
            "FALSE POSITIVE: a placeholder, sample, documentation value, low-entropy value, "
            "encoded non-sensitive data, comparison hash, or variable name that only resembles "
            "a secret. Documentation or placeholder context outweighs apparent entropy."
        ),
        "uncertain": (
            "UNCERTAIN: the value could genuinely be either a secret or non-sensitive data, "
            "the line content is missing, or the available evidence conflicts."
        ),
    },
}

REASON_QUESTION = {
    "type": "choice",
    "instructions": (
        "Following the PracticalExperience, which reason best explains the verdict on this "
        "security alert?"
    ),
    "criteria": {name: None for name in REASONS},
}

REMOTE_PATH = "/providers/microsoft/v1/systemone"


def _load_system_prompt(prompt_file: str) -> str:
    candidates = [
        Path("sift") / "config" / "prompts" / prompt_file,
        Path("prompts") / prompt_file,
        Path(prompt_file),
        Path(Path(prompt_file).name),
        Path(__file__).parent / "config" / "prompts" / Path(prompt_file).name,
    ]
    for candidate in candidates:
        if candidate.is_file():
            content = candidate.read_text(encoding="utf-8").strip()
            if not content:
                raise PromptProcessingError(f"System prompt file is empty: {prompt_file}")
            return content
    checked = ", ".join(str(path) for path in candidates)
    raise PromptProcessingError(
        f"System prompt file not found: {prompt_file} (checked paths: {checked})"
    )


def _split_system_prompt(text: str) -> Tuple[str, str]:
    role = re.split(r"^<SecurityScannerData>", text, maxsplit=1, flags=re.MULTILINE)[0].strip()
    experience = re.search(
        r"<PracticalExperience>.*?</PracticalExperience>",
        text,
        re.DOTALL,
    )
    if not role or experience is None:
        raise PromptProcessingError(
            "Decision system prompt must contain a role and a <PracticalExperience> block"
        )
    return role, experience.group(0)


def build_state(role: str, experience: str, user_prompt: str) -> Dict:
    """Build the policy state consumed by the SystemOne protocol."""
    return {
        "Role": role,
        "SecurityScannerData": user_prompt.strip(),
        "PracticalExperience": experience,
    }


def _parse_answers(payload: Dict) -> Tuple[Dict, Dict]:
    if not isinstance(payload, dict):
        raise PromptProcessingError("Decision backend returned a non-object response")
    answers = payload.get("answers")
    if not isinstance(answers, dict):
        raise PromptProcessingError("Decision backend response is missing an answers object")
    usage = payload.get("usage", {})
    if usage is None:
        usage = {}
    if not isinstance(usage, dict):
        raise PromptProcessingError("Decision backend usage must be an object")
    return answers, usage


def _merge_usage(total: Dict, current: Dict) -> None:
    for key, value in current.items():
        if isinstance(value, (int, float)):
            total[key] = total.get(key, 0) + value


def normalize_result(
    answers: Dict,
    min_probability: float,
    usage: Optional[Dict] = None,
    seconds: Optional[float] = None,
) -> Dict:
    """Convert protocol answers to SIFT's compatible analysis schema."""
    verdict = answers.get("verdict")
    if not isinstance(verdict, dict):
        raise PromptProcessingError("Decision response is missing the verdict answer")
    choice = verdict.get("choice")
    probabilities = verdict.get("probabilities")
    if choice not in VERDICTS:
        raise PromptProcessingError(f"Decision response contains an unknown verdict choice: {choice}")
    if not isinstance(probabilities, dict) or choice not in probabilities:
        raise PromptProcessingError("Decision verdict is missing probabilities for its choice")
    top_probability = probabilities[choice]
    if not isinstance(top_probability, (int, float)) or not 0 <= top_probability <= 1:
        raise PromptProcessingError("Decision verdict probability must be between 0 and 1")

    normalized_probabilities = {}
    for key, value in probabilities.items():
        if key not in VERDICTS or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise PromptProcessingError("Decision verdict probabilities are invalid")
        normalized_probabilities[VERDICTS[key]] = round(value, 4)

    result = {
        "result": VERDICTS[choice] if top_probability >= min_probability else "unknown",
        "confidence": round(100 * top_probability),
        "verdict_probabilities": normalized_probabilities,
    }

    reason = answers.get("reason")
    if reason is not None:
        if not isinstance(reason, dict) or reason.get("choice") not in REASONS:
            raise PromptProcessingError("Decision response contains an invalid reason answer")
        reason_probabilities = reason.get("probabilities")
        if not isinstance(reason_probabilities, dict):
            raise PromptProcessingError("Decision reason is missing probabilities")
        for key, value in reason_probabilities.items():
            if key not in REASONS or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise PromptProcessingError("Decision reason probabilities are invalid")
        reason_choice = reason["choice"]
        result.update(
            reasons=REASONS[reason_choice],
            reason_category=reason_choice,
            reason_probabilities={
                key: round(value, 4) for key, value in reason_probabilities.items()
            },
        )
    else:
        result["reasons"] = "No reason category requested"

    if usage:
        result["usage"] = usage
    if seconds is not None:
        result["seconds"] = round(seconds, 3)
    return result


class LocalDecisionClient:
    """Ollama SystemOne transport."""

    def __init__(self, decision_config: Dict):
        local = decision_config["local"]
        self.model = str(decision_config["model"]).strip()
        self.base_url = str(local["url"]).rstrip("/")
        endpoint_path = str(local.get("endpoint_path", "/v1/systemone"))
        self.endpoint = f"{self.base_url}/{endpoint_path.lstrip('/')}"
        self.keep_alive = str(local.get("keep_alive", "30m"))
        self.timeout = decision_config["timeout"]

    def check_connection(self) -> bool:
        try:
            response = requests.get(
                f"{self.base_url}/api/tags",
                timeout=(min(10, self.timeout), self.timeout),
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("models", []), list):
                raise ValueError("Ollama model list response is invalid")
            models = payload.get("models", [])
            names = [item.get("name", "") for item in models if isinstance(item, dict)]
            if ":" in self.model:
                # An explicit tag must match exactly.
                return self.model in names
            # No tag given: accept the implicit "latest" tag only.
            return self.model in names or f"{self.model}:latest" in names
        except (requests.RequestException, ValueError) as exc:
            raise DecisionConnectionError(
                f"Cannot validate local decision backend at {self.base_url}: {exc}"
            ) from exc

    def ask(self, state: Dict, questions: Dict) -> Tuple[Dict, Dict]:
        body = {
            "model": self.model,
            "state": state,
            "questions": questions,
            "keep_alive": self.keep_alive,
        }
        try:
            response = requests.post(
                self.endpoint,
                json=body,
                timeout=(min(30, self.timeout), self.timeout),
            )
            response.raise_for_status()
            return _parse_answers(response.json())
        except requests.Timeout as exc:
            raise DecisionConnectionError(
                f"Local decision request timed out after {self.timeout}s"
            ) from exc
        except requests.RequestException as exc:
            raise DecisionConnectionError(f"Local decision request failed: {exc}") from exc
        except ValueError as exc:
            raise PromptProcessingError("Local decision backend returned invalid JSON") from exc


class FoundryDecisionClient:
    """Azure AI Foundry SystemOne transport."""

    def __init__(self, decision_config: Dict):
        remote = decision_config["remote"]
        endpoint = str(remote.get("endpoint", "")).strip()
        if not endpoint:
            endpoint = os.environ.get(str(remote["endpoint_env"]), "").strip()
        if not endpoint:
            raise ConfigurationError(
                f"Remote decision endpoint is missing; set {remote['endpoint_env']}"
            )
        self.endpoint = (
            endpoint.rstrip("/")
            if endpoint.rstrip("/").endswith(REMOTE_PATH)
            else endpoint.rstrip("/") + REMOTE_PATH
        )

        self.model = str(decision_config.get("model", "")).strip()
        if not self.model:
            self.model = os.environ.get(str(remote["deployment_env"]), "").strip()
        if not self.model:
            raise ConfigurationError(
                f"Remote decision deployment is missing; set {remote['deployment_env']}"
            )

        auth_scheme = str(remote.get("auth_scheme", "")).strip().lower()
        if not auth_scheme:
            auth_scheme = os.environ.get(
                str(remote["auth_scheme_env"]),
                "api-key",
            ).strip().lower()
        if auth_scheme not in {"api-key", "bearer"}:
            raise ConfigurationError("Remote decision auth scheme must be 'api-key' or 'bearer'")

        self.headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if auth_scheme == "bearer":
            token = os.environ.get(str(remote["bearer_token_env"]), "").strip()
            if not token:
                raise ConfigurationError(
                    "Remote bearer token is missing; set the environment variable "
                    "named by decision.remote.bearer_token_env"
                )
            self.headers["Authorization"] = f"Bearer {token}"
        else:
            api_key = os.environ.get(str(remote["api_key_env"]), "").strip()
            if not api_key:
                raise ConfigurationError(
                    "Remote API key is missing; set the environment variable "
                    "named by decision.remote.api_key_env"
                )
            self.headers["api-key"] = api_key

        self.timeout = decision_config["timeout"]
        self.max_retries = int(remote.get("max_retries", 5))

    def check_connection(self) -> bool:
        """Probe the endpoint without consuming tokens.

        A GET on the SystemOne route is not a valid inference call, so any
        non-auth HTTP answer (e.g. 404/405) proves the host is reachable.
        401/403 means the credentials are rejected; network errors mean the
        endpoint is unreachable.
        """
        try:
            response = requests.get(
                self.endpoint,
                headers=self.headers,
                timeout=(min(10, self.timeout), self.timeout),
            )
        except requests.RequestException as exc:
            raise DecisionConnectionError(
                f"Cannot reach remote decision endpoint {self.endpoint}: {exc}"
            ) from exc
        if response.status_code in (401, 403):
            raise DecisionConnectionError(
                f"Remote decision endpoint rejected the credentials (HTTP {response.status_code})"
            )
        return True

    def ask(self, state: Dict, questions: Dict) -> Tuple[Dict, Dict]:
        body = {"model": self.model, "state": state, "questions": questions}
        for attempt in range(self.max_retries + 1):
            try:
                response = requests.post(
                    self.endpoint,
                    json=body,
                    headers=self.headers,
                    timeout=(min(30, self.timeout), self.timeout),
                )
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < self.max_retries:
                        retry_after = response.headers.get("Retry-After", "")
                        try:
                            wait = float(retry_after)
                        except ValueError:
                            wait = 2 ** attempt
                        logger.warning(
                            "Remote decision request returned HTTP %s; retrying in %.1fs",
                            response.status_code,
                            wait,
                        )
                        time.sleep(wait)
                        continue
                response.raise_for_status()
                return _parse_answers(response.json())
            except (requests.Timeout, requests.ConnectionError) as exc:
                if attempt < self.max_retries:
                    wait = 2 ** attempt
                    logger.warning(
                        "Remote decision request failed; retrying in %.1fs: %s",
                        wait,
                        exc,
                    )
                    time.sleep(wait)
                    continue
                raise DecisionConnectionError(
                    f"Remote decision request failed after {attempt + 1} attempts: {exc}"
                ) from exc
            except requests.RequestException as exc:
                raise DecisionConnectionError(f"Remote decision request failed: {exc}") from exc
            except ValueError as exc:
                raise PromptProcessingError("Remote decision backend returned invalid JSON") from exc
        raise DecisionConnectionError("Remote decision request exhausted its retry limit")


class DecisionAnalyzer:
    """Analyze SIFT prompts with a local or remote decision model."""

    def __init__(self, config: Dict):
        self.config = config
        self.decision_config = config["decision"]
        self.backend = self.decision_config["backend"]
        prompt = _load_system_prompt(self.decision_config["system_prompt_file"])
        self.role, self.experience = _split_system_prompt(prompt)
        if self.backend == "local":
            self.client = LocalDecisionClient(self.decision_config)
        elif self.backend == "foundry":
            self.client = FoundryDecisionClient(self.decision_config)
        else:
            raise ConfigurationError(f"Unsupported decision backend: {self.backend}")

    @property
    def model_name(self) -> str:
        return self.client.model

    @property
    def engine_name(self) -> str:
        return "decision"

    @property
    def backend_name(self) -> str:
        return self.backend

    def check_connection(self) -> bool:
        return self.client.check_connection()

    def analyze_prompt(self, user_prompt: str) -> Dict:
        if not user_prompt or not user_prompt.strip():
            return {
                "success": False,
                "error": "User prompt cannot be empty",
                "analysis_mode": "single",
                "engine": self.engine_name,
                "backend": self.backend_name,
            }

        state = build_state(self.role, self.experience, user_prompt)
        include_reason = self.decision_config["include_reason"]
        started = time.monotonic()
        try:
            usage = {}
            if self.backend == "local":
                answers = {}
                verdict_answers, verdict_usage = self.client.ask(
                    state,
                    {"verdict": VERDICT_QUESTION},
                )
                answers.update(verdict_answers)
                _merge_usage(usage, verdict_usage)
                if include_reason:
                    reason_answers, reason_usage = self.client.ask(
                        state,
                        {"reason": REASON_QUESTION},
                    )
                    answers.update(reason_answers)
                    _merge_usage(usage, reason_usage)
            else:
                questions = {"verdict": VERDICT_QUESTION}
                if include_reason:
                    questions["reason"] = REASON_QUESTION
                answers, usage = self.client.ask(state, questions)

            analysis = normalize_result(
                answers,
                self.decision_config["min_probability"],
                usage=usage,
                seconds=time.monotonic() - started,
            )
            return {
                "success": True,
                "analysis": analysis,
                "analysis_mode": "single",
                "engine": self.engine_name,
                "backend": self.backend_name,
                "model_name": self.model_name,
                "model_used": self.model_name,
            }
        except (DecisionConnectionError, PromptProcessingError) as exc:
            logger.error("Decision analysis failed: %s", exc)
            return {
                "success": False,
                "error": str(exc),
                "analysis_mode": "single",
                "engine": self.engine_name,
                "backend": self.backend_name,
            }
