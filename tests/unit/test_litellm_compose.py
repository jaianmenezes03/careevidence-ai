"""Offline checks of the model proxy: pinned, local by default, one attempt and no fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE: dict[str, Any] = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
SERVICES = {name: s for name, s in COMPOSE["services"].items() if "models" in s["profiles"]}
PROFILES = ("local", "reference")

pytestmark = pytest.mark.unit


def profile(name: str) -> dict[str, Any]:
    text = (ROOT / f"deploy/litellm/{name}.yaml").read_text(encoding="utf-8")
    config: dict[str, Any] = yaml.safe_load(text)
    return config


def test_the_profile_is_apart_pinned_and_bounded() -> None:
    assert set(SERVICES) == {"llm-postgres", "llm-proxy", "llm-keys"}
    for name, service in {**SERVICES, "llm-stub": COMPOSE["services"]["llm-stub"]}.items():
        assert len(service["profiles"]) == 1, name
        assert "@sha256:" in service["image"], name
        assert "mem_limit" in service, name
        assert all(port.startswith("127.0.0.1:") for port in service.get("ports", [])), name
    assert "ports" not in SERVICES["llm-postgres"]
    assert "models" not in COMPOSE["services"]["llm-stub"]["profiles"]


def test_only_the_proxy_reaches_its_database_and_the_provider_credential() -> None:
    assert COMPOSE["networks"]["llm-data"]["internal"] is True
    members = {n for n, s in COMPOSE["services"].items() if "llm-data" in s.get("networks", [])}
    assert members == {"llm-postgres", "llm-proxy"}
    assert {n for n, s in COMPOSE["services"].items() if "env_file" in s} == {"llm-proxy"}
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert SERVICES["llm-proxy"]["env_file"][0]["path"].startswith(".local/")
    assert ".local/" in ignored


def test_local_is_the_default_and_the_profiles_never_mix() -> None:
    mounts = SERVICES["llm-proxy"]["volumes"]
    assert mounts[0].startswith("./deploy/litellm/${CAREEVIDENCE_MODEL_PROFILE:-local}.yaml:")
    names = {p: [m["model_name"] for m in profile(p)["model_list"]] for p in PROFILES}
    assert names == {"local": ["careevidence-local"], "reference": ["careevidence-reference"]}
    local = profile("local")["model_list"][0]["litellm_params"]
    assert local["api_base"] == "os.environ/LLM_LOCAL_URL"
    assert (local["input_cost_per_token"], local["output_cost_per_token"]) == (0, 0)


@pytest.mark.parametrize("name", PROFILES)
def test_the_proxy_makes_one_attempt_and_has_no_fallback(name: str) -> None:
    config = profile(name)
    for section in ("litellm_settings", "router_settings"):
        assert config[section]["num_retries"] == 0
        assert not [key for key in config[section] if "fallback" in key or "retry_policy" in key]
    for model in config["model_list"]:
        assert "*" not in model["model_name"] + model["litellm_params"]["model"]
        assert model["litellm_params"]["num_retries"] == 0
        assert model["litellm_params"]["max_retries"] == 0


@pytest.mark.parametrize("name", PROFILES)
def test_prompts_stay_out_of_its_records_and_it_sends_no_telemetry(name: str) -> None:
    config = profile(name)
    assert config["litellm_settings"]["turn_off_message_logging"] is True
    assert config["general_settings"]["store_prompts_in_spend_logs"] is False
    assert config["general_settings"]["disable_error_logs"] is True
    environment = SERVICES["llm-proxy"]["environment"]
    assert environment["LITELLM_TELEMETRY_DISABLED"] == "true"
    assert environment["LITELLM_LOCAL_MODEL_COST_MAP"] == "True"


@pytest.mark.parametrize("name", PROFILES)
def test_every_profile_checks_the_fields_of_a_request(name: str) -> None:
    assert profile(name)["litellm_settings"]["callbacks"] == "request_guard.guard"
    guard = "./deploy/litellm/request_guard.py"
    assert f"{guard}:/etc/litellm/request_guard.py:ro" in SERVICES["llm-proxy"]["volumes"]
    assert (ROOT / guard).is_file()


def test_the_reference_is_pinned_to_one_provider() -> None:
    parameters = profile("reference")["model_list"][0]["litellm_params"]
    provider = parameters["extra_body"]["provider"]
    assert provider["order"] == provider["only"] == ["anthropic"]
    assert provider["allow_fallbacks"] is False
    assert provider["data_collection"] == "deny"
    assert provider["max_price"] == {"prompt": 2, "completion": 10}
    # With a price of its own, the proxy ignores the real cost that OpenRouter reports.
    assert not [name for name in parameters if "cost" in name]


def test_mounted_files_exist() -> None:
    for name in PROFILES:
        assert (ROOT / f"deploy/litellm/{name}.yaml").is_file()
    for service in ("llm-keys", "llm-stub"):
        for mount in COMPOSE["services"][service]["volumes"]:
            assert mount.endswith(":ro")
            assert (ROOT / mount.split(":")[0]).is_file(), mount


def test_the_keys_have_the_approved_budgets() -> None:
    script = (ROOT / "scripts/litellm/create_keys.py").read_text(encoding="utf-8")
    assert '"careevidence-h5": ("LLM_H5_KEY", 15.0)' in script
    assert '"careevidence-h6": ("LLM_H6_KEY", 25.0)' in script
