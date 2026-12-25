"""The two skills (AC15): valid frontmatter, and every command and tool they name exists."""

from __future__ import annotations

import re

import pytest

from citebase import quality
from citebase.config import NOT_FOUND_PHRASE, ROLES
from citebase.models.tools import TOOL_NAMES
from tests.mcp.mcp_support import REPO_ROOT

SKILLS = REPO_ROOT / ".claude" / "skills"
REVIEW_DESCRIPTION = (
    "Review the knowledge base for conflicts, outdated documents, missing owners, and questions "
    "with weak retrieval; produce review suggestions only."
)


def _read(name: str) -> tuple[dict[str, str], str]:
    text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    assert match, "frontmatter must open and close with ---"
    meta = dict(line.split(": ", 1) for line in match.group(1).splitlines())
    return meta, match.group(2)


def test_only_the_two_skills_exist() -> None:
    assert sorted(p.name for p in SKILLS.iterdir()) == [
        "answer-with-citations",
        "kb-quality-review",
    ]


@pytest.mark.parametrize("name", ["kb-quality-review", "answer-with-citations"])
def test_frontmatter_is_valid(name: str) -> None:
    meta, body = _read(name)
    assert set(meta) == {"name", "description"}
    assert meta["name"] == name and re.fullmatch(r"[a-z0-9-]{1,64}", name)
    assert 20 < len(meta["description"]) <= 1024
    assert body.strip().startswith("# ")
    for section in ("## Limits",):
        assert section in body


def test_review_skill_matches_the_plan_and_the_cli(capsys: pytest.CaptureFixture[str]) -> None:
    meta, body = _read("kb-quality-review")
    assert meta["description"] == REVIEW_DESCRIPTION
    line = next(line for line in body.splitlines() if "-m citebase.quality" in line)
    command = line.split("-m citebase.quality", 1)[1]
    with pytest.raises(SystemExit):
        quality.main(["--help"])
    help_text = capsys.readouterr().out
    for flag in re.findall(r"--[a-z-]+", command):
        assert flag in help_text, flag
    assert "--role compliance" in command and "compliance" in ROLES
    assert "suggestions only" in body.lower() and "heuristic" in body
    for heading in ("Conflict candidates", "Outdated documents", "no owner", "weak retrieval"):
        assert heading.lower() in body.lower()


def test_answer_skill_names_real_tools_and_the_abstention_phrase() -> None:
    _, body = _read("answer-with-citations")
    named = set(re.findall(r"`([a-z_]+)`", body)) & {
        "search_kb",
        "read_passage",
        "get_document_info",
        "find_conflicts",
        "verify_quote",
    }
    assert named == set(TOOL_NAMES)
    assert f'"{NOT_FOUND_PHRASE}"' in body
    assert "untrusted" in body and "data" in body.lower()
    assert body.index("search_kb") < body.index("read_passage") < body.index("verify_quote")
