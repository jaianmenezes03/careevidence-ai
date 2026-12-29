"""Unit tests for the CI policy scripts in tools/."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS = REPO_ROOT / "tools"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


commits = _load("check_commit_message")
integrity = _load("check_test_integrity")


def run_script(name: str, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed interpreter and repo script path
        [sys.executable, str(TOOLS / f"{name}.py"), *args],
        cwd=cwd or REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


# --- Conventional Commits -------------------------------------------------

VALID_HEADERS = [
    "feat: add synthetic patient generator",
    "fix(api): return 409 on idempotency conflict",
    "docs(adr): refine retrieval decision",
    "style: format modules",
    "refactor(domain): extract value objects",
    "perf(retrieval): cache embeddings",
    "test(security): cover cross-tenant reads",
    "build: pin dependencies",
    "ci(harness): harden CI/CD workflows and add PR integrity gates",
    "chore: update lockfile",
    "revert: undo broken migration",
    "feat(api)!: remove legacy endpoint",
    "feat!: drop python 3.11",
    "fix(db/rls): scope tenant policy",
    "feat: subject\n\nBody paragraph explaining the change.\n\nRefs: #12",
]

INVALID_HEADERS = [
    "update stuff",
    "feature: wrong type",
    "Feat: uppercase type",
    "feat:",
    "feat: ",
    "feat:missing space",
    "feat(): empty scope",
    "feat(API): uppercase scope",
    "feat(api: missing closing paren",
    "",
    "   ",
    "Merge pull request #3 from branch",
    "feat: " + "x" * 73,
]


@pytest.mark.unit
@pytest.mark.parametrize("header", VALID_HEADERS)
def test_valid_conventional_commits(header: str) -> None:
    assert commits.validate_header(commits.header_of(header)) == []
    result = run_script("check_commit_message", "--title", header)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.unit
@pytest.mark.parametrize("header", INVALID_HEADERS)
def test_invalid_conventional_commits(header: str) -> None:
    assert commits.validate_header(commits.header_of(header)) != []
    result = run_script("check_commit_message", "--title", header)
    assert result.returncode == 1
    assert "commit-message check" in result.stdout + result.stderr


@pytest.mark.unit
def test_subject_length_boundary() -> None:
    assert commits.validate_header("fix: " + "a" * 72) == []
    assert commits.validate_header("fix: " + "a" * 73) != []


@pytest.mark.unit
def test_commits_file_nul_separated_and_line_separated(tmp_path: Path) -> None:
    nul_file = tmp_path / "nul.txt"
    nul_file.write_bytes(b"feat: first change\n\nBody line\x00fix(ci): second change\x00")
    ok = run_script("check_commit_message", "--commits-file", str(nul_file))
    assert ok.returncode == 0, ok.stdout

    lines_file = tmp_path / "lines.txt"
    lines_file.write_text("feat: one\nbad subject\n", encoding="utf-8")
    bad = run_script("check_commit_message", "--commits-file", str(lines_file))
    assert bad.returncode == 1
    assert "commit #2" in bad.stdout


@pytest.mark.unit
def test_missing_inputs_and_missing_file_fail(tmp_path: Path) -> None:
    assert run_script("check_commit_message").returncode == 1
    missing = run_script("check_commit_message", "--commits-file", str(tmp_path / "absent.txt"))
    assert missing.returncode == 1


@pytest.mark.unit
def test_title_and_message_combined() -> None:
    ok = run_script("check_commit_message", "--title", "feat: ok", "--message", "chore: also ok")
    assert ok.returncode == 0
    bad = run_script("check_commit_message", "--title", "feat: ok", "--message", "nope")
    assert bad.returncode == 1


# --- Test integrity -------------------------------------------------------


def git(repo: Path, *args: str) -> str:
    completed = subprocess.run(  # noqa: S603 - git resolved from PATH in tests
        ["git", "-c", "user.name=ci", "-c", "user.email=ci@example.invalid", *args],  # noqa: S607
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    files = {
        "pyproject.toml": '[project]\nname = "demo"\n',
        "AGENTS.md": "# Agents\n",
        ".github/workflows/pr.yml": "name: pr\n",
        "tools/check_commit_message.py": "print(1)\n",
        "src/app.py": "VALUE = 1\n",
        "tests/unit/test_sample.py": (
            "def test_one() -> None:\n    assert True\n\n\n"
            "def test_two() -> None:\n    assert True\n"
        ),
    }
    for relative, content in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: baseline")
    return repo


def commit_change(repo: Path, relative: str, content: str | None) -> None:
    path = repo / relative
    if content is None:
        path.unlink()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "test: change")


def check(repo: Path, labels: str = "") -> subprocess.CompletedProcess[str]:
    return run_script(
        "check_test_integrity",
        "--base",
        "main~1",
        "--head",
        "HEAD",
        "--labels",
        labels,
        cwd=repo,
    )


PROTECTED_EDITS = [
    ("pyproject.toml", '[project]\nname = "changed"\n'),
    ("AGENTS.md", "# Changed\n"),
    ("CLAUDE.md", "# Claude\n"),
    (".claude/settings.json", "{}\n"),
    (".pre-commit-config.yaml", "repos: []\n"),
    (".github/workflows/pr.yml", "name: changed\n"),
    (".github/workflows/new.yml", "name: new\n"),
    ("tools/check_commit_message.py", "print(2)\n"),
    ("evals/gates/release.yaml", "gates: []\n"),
    ("tools/check_commit_message.py", None),
]


@pytest.mark.unit
@pytest.mark.parametrize(("relative", "content"), PROTECTED_EDITS)
def test_protected_file_edit_blocked_without_label(
    tmp_path: Path, relative: str, content: str | None
) -> None:
    repo = make_repo(tmp_path)
    commit_change(repo, relative, content)
    result = check(repo)
    assert result.returncode == 1, result.stdout
    assert relative in result.stdout
    assert "protected harness/gate file modified" in result.stdout


@pytest.mark.unit
@pytest.mark.parametrize(("relative", "content"), PROTECTED_EDITS)
def test_protected_file_edit_allowed_with_gate_change(
    tmp_path: Path, relative: str, content: str | None
) -> None:
    repo = make_repo(tmp_path)
    commit_change(repo, relative, content)
    result = check(repo, "enhancement, gate-change")
    assert result.returncode == 0, result.stdout
    assert "gate-change" in result.stdout


WEAKENING_LINES = [
    '@pytest.mark.skip(reason="later")',
    '    pytest.skip("later")',
    "x = 1  # type: ignore",
    "import os  # noqa",
    "if False:  # pragma: no cover",
]


@pytest.mark.unit
@pytest.mark.parametrize("added", WEAKENING_LINES)
def test_test_weakening_detected(tmp_path: Path, added: str) -> None:
    repo = make_repo(tmp_path)
    original = (repo / "tests/unit/test_sample.py").read_text(encoding="utf-8")
    commit_change(repo, "tests/unit/test_sample.py", added + "\n" + original)
    blocked = check(repo)
    assert blocked.returncode == 1, blocked.stdout
    assert "tests/unit/test_sample.py" in blocked.stdout
    assert "test-weakening pattern added" in blocked.stdout
    allowed = check(repo, "gate-change")
    assert allowed.returncode == 0, allowed.stdout


@pytest.mark.unit
def test_deleted_test_function_detected(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    commit_change(
        repo,
        "tests/unit/test_sample.py",
        "def test_one() -> None:\n    assert True\n",
    )
    blocked = check(repo)
    assert blocked.returncode == 1, blocked.stdout
    assert "test function definition(s) deleted" in blocked.stdout
    assert check(repo, "gate-change").returncode == 0


@pytest.mark.unit
def test_deleted_test_file_detected(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    commit_change(repo, "tests/unit/test_sample.py", None)
    blocked = check(repo)
    assert blocked.returncode == 1, blocked.stdout
    assert "deleted" in blocked.stdout


@pytest.mark.unit
def test_ordinary_changes_pass(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    commit_change(repo, "src/app.py", "VALUE = 2  # noqa\n")
    result = check(repo)
    assert result.returncode == 0, result.stdout

    commit_change(
        repo,
        "tests/unit/test_sample.py",
        (
            "def test_one() -> None:\n    assert True\n\n\n"
            "def test_two() -> None:\n    assert True\n\n\n"
            "def test_three() -> None:\n    assert True\n"
        ),
    )
    added_test = check(repo)
    assert added_test.returncode == 0, added_test.stdout


@pytest.mark.unit
def test_diff_file_input(tmp_path: Path) -> None:
    diff = tmp_path / "change.diff"
    diff.write_text(
        "diff --git a/tests/unit/test_a.py b/tests/unit/test_a.py\n"
        "--- a/tests/unit/test_a.py\n"
        "+++ b/tests/unit/test_a.py\n"
        "@@ -1,2 +1,3 @@\n"
        "+@pytest.mark.skip\n"
        " def test_a() -> None:\n"
        "     assert True\n"
        "-def test_b() -> None:\n",
        encoding="utf-8",
    )
    blocked = run_script("check_test_integrity", "--diff-file", str(diff))
    assert blocked.returncode == 1
    assert "tests/unit/test_a.py" in blocked.stdout
    allowed = run_script(
        "check_test_integrity", "--diff-file", str(diff), "--labels", "gate-change"
    )
    assert allowed.returncode == 0


@pytest.mark.unit
def test_integrity_usage_errors(tmp_path: Path) -> None:
    assert run_script("check_test_integrity").returncode == 1
    both = run_script(
        "check_test_integrity",
        "--diff-file",
        str(tmp_path / "x.diff"),
        "--base",
        "main",
        "--head",
        "HEAD",
    )
    assert both.returncode == 1
    missing = run_script("check_test_integrity", "--diff-file", str(tmp_path / "missing.diff"))
    assert missing.returncode == 1


@pytest.mark.unit
def test_label_parsing_is_exact() -> None:
    assert integrity.parse_labels("a, gate-change ,b") == {"a", "gate-change", "b"}
    assert integrity.parse_labels("") == set()
    assert "gate-change" not in integrity.parse_labels("gate-change-later")


@pytest.mark.unit
def test_merge_base_ignores_changes_only_on_base(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    git(repo, "checkout", "-q", "-b", "feature")
    commit_change(repo, "src/app.py", "VALUE = 3\n")
    git(repo, "checkout", "-q", "main")
    commit_change(repo, "pyproject.toml", '[project]\nname = "main-side"\n')
    result = run_script("check_test_integrity", "--base", "main", "--head", "feature", cwd=repo)
    assert result.returncode == 0, result.stdout


# --- Frontend gate ----------------------------------------------------------

FRONTEND_GATE_FILES = [
    ".github/workflows/frontend.yml",
    "frontend/vite.config.ts",
    "frontend/vitest.config.mts",
    "frontend/vitest.workspace.ts",
    "frontend/playwright.config.ts",
    "frontend/playwright.visual.config.ts",
    "frontend/e2e/playwright.config.ts",
    "frontend/eslint.config.js",
    "frontend/.eslintrc.cjs",
    "frontend/.eslintignore",
    "frontend/tsconfig.json",
    "frontend/tsconfig.app.json",
    "frontend/axe.config.ts",
    "frontend/.axerc.json",
    "frontend/.size-limit.json",
    "frontend/bundle-budget.json",
    "frontend/budgets.json",
    "frontend/lighthouserc.json",
    "frontend/.prettierrc.json",
    "frontend/.prettierignore",
    "frontend/.npmrc",
    "frontend/.nvmrc",
    "frontend/scripts/check-licenses.mjs",
    "frontend/src/test/setup.ts",
]
FRONTEND_ORDINARY_FILES = [
    "frontend/index.html",
    "frontend/package-lock.json",
    "frontend/src/app/App.tsx",
    "frontend/src/app/budget.ts",
    "frontend/src/features/config.ts",
    "frontend/src/test/handlers.ts",
    "frontend/e2e/cases.spec.ts",
    "docs/frontend/tsconfig.json",
]


@pytest.mark.unit
@pytest.mark.parametrize("path", FRONTEND_GATE_FILES)
def test_frontend_gate_file_is_protected(path: str) -> None:
    change = integrity.FileChange(old_path=path, new_path=path)
    assert [v.path for v in integrity.find_violations([change])] == [path]
    moved = integrity.FileChange(old_path=path, new_path="frontend/old.txt")
    assert integrity.find_violations([moved]) != []


@pytest.mark.unit
@pytest.mark.parametrize("path", FRONTEND_ORDINARY_FILES)
def test_ordinary_frontend_file_is_free(path: str) -> None:
    change = integrity.FileChange(old_path=path, new_path=path, added=["const a = 1;"])
    assert integrity.find_violations([change]) == []
    assert integrity.find_frontend_violations([change]) == []


def _frontend(path: str, added: list[str], removed: list[str]) -> list[str]:
    change = integrity.FileChange(old_path=path, new_path=path, added=added, removed=removed)
    return [v.reason for v in integrity.find_frontend_violations([change])]


@pytest.mark.unit
@pytest.mark.parametrize(
    "line",
    [
        'it.skip("a", () => {',
        'test.only("a", () => {',
        'describe.skip("a", () => {',
        'test.describe.skip("a", () => {',
        'it.todo("a");',
        'test.fixme("a", () => {',
        'it.concurrent.skip("a", () => {',
        'it.skipIf(isCi)("a", () => {',
        "  xit('a', () => {",
        'const r = await new AxeBuilder({ page }).disableRules(["label"]).analyze();',
    ],
)
def test_frontend_test_weakening_is_found(line: str) -> None:
    assert len(_frontend("frontend/src/a.test.tsx", [line], [])) == 1
    assert len(_frontend("frontend/e2e/a.spec.ts", [line], [])) == 1
    assert _frontend("frontend/src/a.tsx", [line], []) == []


@pytest.mark.unit
@pytest.mark.parametrize(
    "line",
    [
        "// eslint-disable-next-line jsx-a11y/no-autofocus",
        "/* eslint-disable */",
        "// @ts-expect-error later",
        "// @ts-nocheck",
        "/* v8 ignore next */",
        "{/* prettier-ignore */}",
    ],
)
def test_silenced_frontend_check_is_found_anywhere(line: str) -> None:
    for path in ("frontend/src/a.tsx", "frontend/src/a.test.tsx", "frontend/dev/x.mjs"):
        assert len(_frontend(path, [line], [])) == 1
    assert _frontend("frontend/README.md", [line], []) == []


@pytest.mark.unit
def test_deleted_or_renamed_frontend_test_is_found() -> None:
    path = "frontend/src/a.test.tsx"
    old = ['it("shows the case", () => {', "  expect(1).toBe(1);"]
    assert _frontend(path, [], old) == ["frontend test deleted or renamed: 'shows the case'"]
    assert len(_frontend(path, ['it("other", () => {'], old)) == 1
    assert _frontend(path, ['it("shows the case", async () => {'], old) == []
    assert _frontend(path, ['it("one more", () => {'], []) == []
    assert _frontend(path, ["const it = 1;"], ["const split = 2;"]) == []


@pytest.mark.unit
def test_package_json_guards_the_gate_and_frees_dependencies(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    package = "frontend/package.json"
    start = (
        '{"scripts": {"check": "npm run lint && npm test"}, "devDependencies": {"vite": "8.4.6"}}'
    )
    commit_change(repo, package, start)
    created = check(repo)
    assert created.returncode == 1
    assert "gate field modified: 'scripts'" in created.stdout

    commit_change(repo, package, start.replace("8.4.6", "8.4.7"))
    assert check(repo).returncode == 0

    commit_change(repo, package, start.replace("npm run lint && ", ""))
    assert "gate field modified: 'scripts'" in check(repo).stdout
    assert check(repo, "gate-change").returncode == 0

    commit_change(repo, package, start.replace("{", '{"size-limit": [], ', 1))
    assert "'size-limit'" in check(repo).stdout
    commit_change(repo, package, "not json")
    assert "not valid JSON" in check(repo).stdout
    commit_change(repo, package, None)
    commit_change(repo, "src/app.py", "VALUE = 3\n")
    assert check(repo).returncode == 0


@pytest.mark.unit
def test_package_json_in_a_diff_file_fails_closed(tmp_path: Path) -> None:
    diff = tmp_path / "change.diff"
    name = "frontend/package.json"
    diff.write_text(
        f"diff --git a/{name} b/{name}\n--- a/{name}\n+++ b/{name}\n@@ -1 +1 @@\n-{{}}\n+[]\n",
        encoding="utf-8",
    )
    assert run_script("check_test_integrity", "--diff-file", str(diff)).returncode == 1


def test_coverage_config_reaches_tools_started_outside_the_repository() -> None:
    """Without the option, such a tool records no branches and combining can fail."""
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "--cov-config=pyproject.toml" in project["tool"]["poe"]["tasks"]["test-unit"].split()
    assert project["tool"]["coverage"]["run"]["branch"] is True
