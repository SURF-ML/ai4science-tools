"""The archive's rules: what a valid tool is, what may change, and what the
docs and index are made of."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import archive

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = "chemistry/rdkit_descriptors/1.0.0"


@pytest.fixture
def root(tmp_path):
    """A copy of the archive with only the example tool."""
    for name in ("schema", "domains.json", "deprecated.json"):
        source = REPO_ROOT / name
        if source.is_dir():
            shutil.copytree(source, tmp_path / name)
        else:
            shutil.copy(source, tmp_path / name)
    shutil.copytree(REPO_ROOT / EXAMPLE, tmp_path / EXAMPLE)
    return tmp_path


def _edit(root, change, path=EXAMPLE):
    file = root / path / "tool.json"
    spec = json.loads(file.read_text())
    change(spec)
    file.write_text(json.dumps(spec, indent=2))
    try:  # keep the README in step, so only the change itself is tested
        (root / path / "README.md").write_text(archive.render_readme(spec))
    except KeyError:
        pass


def _problems(root):
    return "\n".join(archive.check_archive(root))


def test_the_example_tool_is_valid(root):
    assert archive.check_archive(root) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda s: s.update(version="1.0.1"), "tool.json says"),
        (lambda s: s.update(license="Proprietary"), "license 'Proprietary'"),
        (lambda s: s["docs"].pop("usage"), "'usage' is a required property"),
        (lambda s: s["docs"].update(summary="short"), "docs/summary"),
        (lambda s: s["docs"]["example"].update(input={"smiles": []}), "does not fit"),
        (lambda s: s["runtime"].update(entrypoint="other.py"), "entrypoint"),
        (lambda s: s["runtime"].update(dependencies=["rdkit>=2024"]), "does not match"),
        (lambda s: s["runtime"].update(modules=["RDKit/1-foss"]), "only for runtime kind"),
        (lambda s: s.update(input_schema={"type": "array"}), "type 'object'"),
        (lambda s: s.update(extra=1), "Additional properties"),
    ],
    ids=[
        "path-mismatch",
        "license",
        "no-usage",
        "short-summary",
        "bad-example",
        "no-entrypoint",
        "loose-pin",
        "modules-on-ephemeral",
        "input-not-object",
        "unknown-field",
    ],
)
def test_a_broken_tool_is_refused_with_the_reason(root, change, expected):
    _edit(root, change)
    assert expected in _problems(root)


def test_an_unknown_domain_is_refused(root):
    shutil.move(root / "chemistry", root / "alchemy")
    _edit(root, lambda s: s.update(domain="alchemy"), "alchemy/rdkit_descriptors/1.0.0")
    assert "'alchemy' is not in domains.json" in _problems(root)


def test_binary_files_and_stray_files_are_refused(root):
    (root / EXAMPLE / "weights.bin").write_bytes(b"\xff\xfe\x00")
    (root / "chemistry" / "notes.txt").write_text("x")
    problems = _problems(root)
    assert "only text files" in problems
    assert "files belong in a version folder" in problems


def test_a_readme_that_drifted_from_tool_json_is_refused(root):
    (root / EXAMPLE / "README.md").write_text("# hand-written\n")
    assert "README.md: out of date" in _problems(root)


def test_deprecations_need_a_known_tool_and_a_reason(root):
    (root / "deprecated.json").write_text(
        json.dumps({"chemistry.rdkit_descriptors": {}, "x.y": {"reason": "r"}})
    )
    problems = _problems(root)
    assert "needs a reason" in problems and "no tool 'x.y'" in problems


def _git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(root):
    _git(root, "init", "-q", "-b", "main")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    _git(root, "checkout", "-qb", "change")
    return root


def _commit(root):
    _git(root, "add", "-A")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "change")


def test_a_published_version_cannot_change(repo):
    (repo / EXAMPLE / "main.py").write_text("print('changed')\n")
    _commit(repo)
    problems = archive.check_changes(repo, "main")
    assert any("is published and cannot change" in p for p in problems)


def test_a_new_version_must_go_up(repo):
    shutil.copytree(repo / EXAMPLE, repo / "chemistry/rdkit_descriptors/0.9.0")
    _edit(repo, lambda s: s.update(version="0.9.0"), "chemistry/rdkit_descriptors/0.9.0")
    _commit(repo)
    assert any("must be higher than 1.0.0" in p for p in archive.check_changes(repo, "main"))


def test_a_new_higher_version_is_fine(repo):
    shutil.copytree(repo / EXAMPLE, repo / "chemistry/rdkit_descriptors/1.1.0")
    _edit(repo, lambda s: s.update(version="1.1.0"), "chemistry/rdkit_descriptors/1.1.0")
    _commit(repo)
    assert archive.check_changes(repo, "main") == []
    assert archive.check_archive(repo) == []


def test_the_index_lists_every_file_with_its_checksum(root):
    index = archive.build_index(root, "abc123")
    [tool] = index["tools"]
    assert tool["id"] == "chemistry.rdkit_descriptors"
    assert tool["latest"] == "1.0.0"
    spec = json.loads((root / EXAMPLE / "tool.json").read_text())
    assert tool["tool"] == spec  # search needs no second request
    files = tool["versions"][0]["files"]
    assert set(files) == {"tool.json", "main.py"}  # README.md is generated
    assert index["raw_base"].endswith("/abc123/")


def test_the_site_has_a_page_per_tool(root, tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    archive.build_site(root, out, "abc123")
    page = (out / "docs/chemistry/rdkit_descriptors/index.md").read_text()
    assert "## Usage" in page and "## Example" in page
    config = json.loads((out / "mkdocs.yml").read_text())
    assert config["theme"]["font"] is False  # no Google Fonts
