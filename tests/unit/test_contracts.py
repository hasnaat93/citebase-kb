"""Foundation checks: the shared contracts import, agree with each other and stay runtime-safe."""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from citebase import config
from citebase.ingest.chunker import make_passage_id
from citebase.models import (
    TOOL_INPUTS,
    TOOL_NAMES,
    TOOL_OUTPUTS,
    SearchKbInput,
    principal_for,
)


def test_roles_and_groups() -> None:
    assert set(config.ROLE_GROUPS) == set(config.ROLES)
    for groups in config.ROLE_GROUPS.values():
        assert groups <= set(config.GROUPS)
        assert {"public", "support"} <= groups
    # engineer and ops_manager are incomparable on purpose; compliance has no hr
    eng, ops = config.ROLE_GROUPS["engineer"], config.ROLE_GROUPS["ops_manager"]
    assert not eng <= ops and not ops <= eng
    assert "hr" not in config.ROLE_GROUPS["compliance"]


def test_tool_models_have_no_role_and_forbid_extras() -> None:
    assert set(TOOL_INPUTS) == set(TOOL_NAMES) == set(TOOL_OUTPUTS)
    for name, model in TOOL_INPUTS.items():
        schema = model.model_json_schema()
        assert schema.get("additionalProperties") is False, name
        assert "role" not in schema["properties"], name
    with pytest.raises(ValidationError):
        SearchKbInput.model_validate({"query": "door alarm", "role": "compliance"})
    with pytest.raises(ValidationError):
        SearchKbInput.model_validate({"query": "ab"})  # shorter than 3
    with pytest.raises(ValidationError):
        SearchKbInput.model_validate({"query": "door alarm", "top_k": "5"})  # strict, no coercion


def test_principal_for_rejects_unknown_role() -> None:
    assert principal_for("support").groups == config.ROLE_GROUPS["support"]
    with pytest.raises(ValueError):
        principal_for("admin")


def test_passage_id_is_local_to_the_document() -> None:
    a = make_passage_id("KB-001", 0, "The alarm  fires\nat 10 minutes.")
    assert a == make_passage_id("KB-001", 0, "The alarm fires at 10 minutes.")
    assert a != make_passage_id("KB-002", 0, "The alarm fires at 10 minutes.")
    assert a.startswith("p_") and len(a) == 10


def test_config_hash_is_stable_and_short() -> None:
    assert config.config_hash() == config.config_hash()
    assert len(config.config_hash()) == 12
    assert len(config.relations_config_hash()) == 12


@pytest.mark.parametrize(
    "module",
    ["citebase.config", "citebase.models", "citebase.answer.checker", "citebase.agent.tools"],
)
def test_runtime_safe_modules_import(module: str) -> None:
    importlib.import_module(module)


def test_models_do_not_pull_build_or_dev_packages(repo_root: object) -> None:
    code = (
        "import sys, importlib;"
        "import citebase.config, citebase.models, citebase.web.app;"
        "bad=[m for m in ('mcp','anthropic','pypdf','docx','reportlab') if m in sys.modules];"
        "print(','.join(bad))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env={"PYTHONPATH": "src", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")},
        cwd=str(repo_root),
        check=True,
    ).stdout.strip()
    assert out == "", f"runtime path imported: {out}"


def test_foundation_files_parse() -> None:
    from corpus.content import all_docs
    from corpus.spec import canary_for

    assert isinstance(all_docs(), list)
    assert canary_for("KB-001") != canary_for("KB-002")
    json.dumps(config.config_snapshot())
