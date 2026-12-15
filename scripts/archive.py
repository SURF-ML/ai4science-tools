"""Checks and builds the tool archive. Needs only jsonschema.

    python scripts/archive.py check [--base REF]
        Every tool is valid. With --base (a pull request's target), also:
        published versions are unchanged and new versions go up.
    python scripts/archive.py readme
        Write every tool's README.md from its tool.json.
    python scripts/archive.py site OUT
        The documentation site's pages, mkdocs.yml and index.json, in OUT.

Layout: {domain}/{name}/{version}/ holds tool.json, README.md (generated)
and the tool's own files. tool.json is the single source: the README, the
site and index.json are made from it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

ROOT = Path(__file__).resolve().parents[1]
REPO = "SURF-ML/ai4science-tools"
SITE_URL = "https://surf-ml.github.io/ai4science-tools/"

LICENSES = frozenset(
    {
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "CC0-1.0",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "ISC",
        "LGPL-2.1-or-later",
        "LGPL-3.0-or-later",
        "MIT",
        "MPL-2.0",
        "Unlicense",
    }
)
TOOL_FILE = "tool.json"
README = "README.md"
FILENAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}$")
MAX_FILES = 20
MAX_TOTAL_BYTES = 1_000_000
# Top-level entries that are not domains.
INFRASTRUCTURE = frozenset(
    {
        ".github",
        ".gitignore",
        ".gitleaks.toml",
        ".pre-commit-config.yaml",
        "CODEOWNERS",
        "LICENSE",
        "README.md",
        "deprecated.json",
        "domains.json",
        "pyproject.toml",
        "schema",
        "scripts",
        "tests",
        "uv.lock",
    }
)


@dataclass(frozen=True)
class Tool:
    path: Path  # {domain}/{name}/{version}, relative to the archive root
    spec: dict

    @property
    def id(self) -> str:
        return f"{self.spec['domain']}.{self.spec['name']}"

    @property
    def version(self) -> tuple[int, int, int]:
        return version_key(self.spec["version"])


def version_key(version: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in version.split("."))
    return major, minor, patch


def _schema_validator(root: Path) -> Draft202012Validator:
    schema = json.loads((root / "schema" / "tool.schema.json").read_text())
    return Draft202012Validator(schema)


def _domains(root: Path) -> dict[str, str]:
    return json.loads((root / "domains.json").read_text())


# --- Checking -------------------------------------------------------------


def tool_dirs(root: Path) -> tuple[list[Path], list[str]]:
    """Every {domain}/{name}/{version} directory, and everything else under
    a domain that has no place there."""
    found: list[Path] = []
    stray: list[str] = []
    for top in sorted(root.iterdir()):
        if top.name in INFRASTRUCTURE or top.name.startswith(".git"):
            continue
        if top.name.startswith((".", "_")):  # .venv, _build, _site, __pycache__
            continue
        if not top.is_dir():
            stray.append(f"{top.name}: unexpected file at the top level")
            continue
        for name in sorted(top.iterdir()):
            if not name.is_dir():
                stray.append(f"{name.relative_to(root)}: files belong in a version folder")
                continue
            for version in sorted(name.iterdir()):
                if not version.is_dir():
                    stray.append(f"{version.relative_to(root)}: files belong in a version folder")
                else:
                    found.append(version.relative_to(root))
    return found, stray


def check_tool(root: Path, path: Path, domains: dict, validator) -> list[str]:
    """Problems with one tool version (empty: none)."""
    where = str(path)
    folder = root / path
    spec_file = folder / TOOL_FILE
    if not spec_file.is_file():
        return [f"{where}: no {TOOL_FILE}"]
    try:
        spec = json.loads(spec_file.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        return [f"{where}/{TOOL_FILE}: not valid JSON ({e})"]
    problems = [
        f"{where}/{TOOL_FILE}: {'/'.join(map(str, e.absolute_path)) or '(top)'}: {e.message}"
        for e in validator.iter_errors(spec)
    ]
    if problems:
        return problems

    domain, name, version = path.parts
    if (spec["domain"], spec["name"], spec["version"]) != (domain, name, version):
        problems.append(
            f"{where}: tool.json says {spec['domain']}/{spec['name']}/{spec['version']}"
        )
    if domain not in domains:
        problems.append(f"{where}: domain {domain!r} is not in domains.json")
    if spec["license"] not in LICENSES:
        problems.append(f"{where}: license {spec['license']!r} is not one of {sorted(LICENSES)}")

    runtime = spec["runtime"]
    if runtime["kind"] == "ephemeral" and runtime.get("modules"):
        problems.append(f"{where}: 'modules' is only for runtime kind 'eessi'")
    if runtime["kind"] == "eessi":
        if runtime.get("dependencies"):
            problems.append(f"{where}: 'dependencies' is only for runtime kind 'ephemeral'")
        if not runtime.get("modules"):
            problems.append(f"{where}: runtime kind 'eessi' needs at least one module")

    for key in ("input_schema", "output_schema"):
        if spec.get(key) is None:
            continue
        try:
            Draft202012Validator.check_schema(spec[key])
        except SchemaError as e:
            problems.append(f"{where}: {key} is not a valid JSON schema: {e.message}")
    if spec["input_schema"].get("type") != "object":
        problems.append(f"{where}: input_schema must have type 'object'")
    if not problems:
        example = spec["docs"]["example"]
        for e in Draft202012Validator(spec["input_schema"]).iter_errors(example["input"]):
            problems.append(f"{where}: docs.example.input does not fit input_schema: {e.message}")
        if spec.get("output_schema") and "output" in example:
            for e in Draft202012Validator(spec["output_schema"]).iter_errors(example["output"]):
                problems.append(
                    f"{where}: docs.example.output does not fit output_schema: {e.message}"
                )

    files = [p for p in sorted(folder.iterdir()) if p.name not in (TOOL_FILE, README)]
    if not (folder / runtime["entrypoint"]).is_file():
        problems.append(f"{where}: entrypoint {runtime['entrypoint']!r} is missing")
    if len(files) > MAX_FILES:
        problems.append(f"{where}: at most {MAX_FILES} files per tool")
    total = 0
    for file in files:
        if file.is_symlink() or not file.is_file():
            problems.append(f"{where}/{file.name}: only plain files, no folders or links")
            continue
        if not FILENAME.match(file.name):
            problems.append(f"{where}/{file.name}: file name not allowed")
        data = file.read_bytes()
        total += len(data)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            problems.append(f"{where}/{file.name}: only text files (UTF-8)")
    if total > MAX_TOTAL_BYTES:
        problems.append(f"{where}: files add up to over {MAX_TOTAL_BYTES} bytes")

    readme = folder / README
    if not readme.is_file() or readme.read_text(encoding="utf-8") != render_readme(spec):
        problems.append(f"{where}/{README}: out of date; run: python scripts/archive.py readme")
    return problems


def check_archive(root: Path) -> list[str]:
    domains = _domains(root)
    validator = _schema_validator(root)
    paths, problems = tool_dirs(root)
    for path in paths:
        problems += check_tool(root, path, domains, validator)
    deprecated = json.loads((root / "deprecated.json").read_text())
    ids = {f"{p.parts[0]}.{p.parts[1]}" for p in paths}
    for tool_id, entry in deprecated.items():
        if tool_id not in ids:
            problems.append(f"deprecated.json: no tool {tool_id!r}")
        if not isinstance(entry, dict) or not entry.get("reason"):
            problems.append(f"deprecated.json: {tool_id!r} needs a reason")
    return problems


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout


def check_changes(root: Path, base: str) -> list[str]:
    """A published version never changes; a new version is higher than the
    tool's versions on `base`."""
    problems: list[str] = []
    changed = _git(root, "diff", "--name-only", f"{base}...HEAD").splitlines()
    on_base = _git(root, "ls-tree", "-r", "--name-only", base).splitlines()
    published = {str(Path(p).parent) for p in on_base if Path(p).name == TOOL_FILE}
    versions_on_base: dict[str, list[tuple[int, int, int]]] = {}
    for folder in published:
        domain, name, version = Path(folder).parts
        versions_on_base.setdefault(f"{domain}/{name}", []).append(version_key(version))
    new_versions: set[str] = set()
    for path in changed:
        parts = Path(path).parts
        if len(parts) < 4 or parts[0] in INFRASTRUCTURE:
            continue
        folder = "/".join(parts[:3])
        if folder in published:
            problems.append(
                f"{path}: version {parts[2]} of {parts[0]}/{parts[1]} is published and "
                "cannot change; add a new version instead"
            )
        else:
            new_versions.add(folder)
    for folder in sorted(new_versions):
        domain, name, version = Path(folder).parts
        try:
            key = version_key(version)
        except ValueError:
            continue  # the tool check reports a bad version
        older = versions_on_base.get(f"{domain}/{name}", [])
        if older and key <= max(older):
            highest = ".".join(map(str, max(older)))
            problems.append(f"{folder}: new versions must be higher than {highest}")
    return problems


# --- Documentation ----------------------------------------------------------


def _code(value: object) -> str:
    return "```json\n" + json.dumps(value, indent=2) + "\n```"


def render_readme(spec: dict) -> str:
    """README.md of one version, made from its tool.json only."""
    docs = spec["docs"]
    runtime = spec["runtime"]
    resources = spec.get("resources", {})
    lines = [
        "<!-- Generated from tool.json by scripts/archive.py; do not edit. -->",
        f"# {spec['title']}",
        "",
        (
            f"`{spec['domain']}.{spec['name']}` version {spec['version']} · "
            f"{spec['license']} · tags: {', '.join(docs['tags'])}"
        ),
        "",
        f"> {docs['summary']}",
        "",
        spec["description"],
        "",
        "## Usage",
        "",
        docs["usage"].strip(),
        "",
        "## Example",
        "",
        "Input:",
        "",
        _code(docs["example"]["input"]),
        "",
    ]
    if "output" in docs["example"]:
        lines += ["Output:", "", _code(docs["example"]["output"]), ""]
    lines += [
        "## Limitations",
        "",
        docs["limitations"].strip(),
        "",
        "## Arguments",
        "",
        _code(spec["input_schema"]),
        "",
    ]
    if spec.get("output_schema"):
        lines += ["## Result", "", _code(spec["output_schema"]), ""]
    software = (
        ", ".join(runtime.get("dependencies", [])) or "no extra packages"
        if runtime["kind"] == "ephemeral"
        else ", ".join(runtime.get("modules", []))
    )
    lines += [
        "## Runs as",
        "",
        f"- Runtime: {runtime['kind']} ({software})",
        f"- Entrypoint: `{runtime['entrypoint']}`",
        f"- Resources: {resources.get('cpus', 1)} CPU, "
        f"{resources.get('memory_mb', 4096)} MB, "
        f"{resources.get('time_limit_minutes', 30)} min"
        + (", GPU" if resources.get("needs_gpu") else ""),
        "",
        "## Authors",
        "",
        *[f"- {author}" for author in spec["authors"]],
        "",
    ]
    if docs.get("maintainers"):
        lines += ["Maintainers: " + ", ".join(f"@{m}" for m in docs["maintainers"]), ""]
    if docs.get("citation"):
        lines += ["## Citation", "", docs["citation"].strip(), ""]
    return "\n".join(lines)


def load_tools(root: Path) -> list[Tool]:
    paths, _ = tool_dirs(root)
    return [
        Tool(path, json.loads((root / path / TOOL_FILE).read_text(encoding="utf-8")))
        for path in paths
    ]


def write_readmes(root: Path) -> int:
    count = 0
    for tool in load_tools(root):
        readme = root / tool.path / README
        text = render_readme(tool.spec)
        if not readme.is_file() or readme.read_text(encoding="utf-8") != text:
            readme.write_text(text, encoding="utf-8")
            count += 1
    return count


def build_index(root: Path, commit: str) -> dict:
    """index.json: every tool with its latest tool.json, and every version
    (newest first) with its files' SHA-256, so a client can search with one
    request and check what it downloads."""
    deprecated = json.loads((root / "deprecated.json").read_text())
    by_id: dict[str, list[Tool]] = {}
    for tool in load_tools(root):
        by_id.setdefault(tool.id, []).append(tool)
    entries = []
    for tool_id in sorted(by_id):
        tools = sorted(by_id[tool_id], key=lambda t: t.version, reverse=True)
        latest = tools[0].spec
        gone = deprecated.get(tool_id, {})
        versions = []
        for tool in tools:
            folder = root / tool.path
            files = {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(folder.iterdir())
                if p.is_file() and p.name != README
            }
            versions.append(
                {
                    "version": tool.spec["version"],
                    "path": str(tool.path),
                    "files": files,
                    "deprecated": tool.spec["version"] in gone.get("versions", [])
                    or gone.get("versions") == "all",
                }
            )
        entries.append(
            {
                "id": tool_id,
                "domain": latest["domain"],
                "name": latest["name"],
                "title": latest["title"],
                "summary": latest["docs"]["summary"],
                "tags": latest["docs"]["tags"],
                "license": latest["license"],
                "runtime": latest["runtime"]["kind"],
                "latest": latest["version"],
                "deprecated": gone.get("reason") if gone else None,
                "docs_url": f"{SITE_URL}{latest['domain']}/{latest['name']}/",
                "tool": latest,
                "versions": versions,
            }
        )
    return {
        "repository": REPO,
        "commit": commit,
        "raw_base": f"https://raw.githubusercontent.com/{REPO}/{commit}/",
        "tools": entries,
    }


def build_site(root: Path, out: Path, commit: str) -> None:
    tools = load_tools(root)
    index = build_index(root, commit)
    domains = _domains(root)
    docs = out / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "index.json").write_text(json.dumps(index, indent=1))
    schema_dir = docs / "schema"
    schema_dir.mkdir(exist_ok=True)
    (schema_dir / "tool.schema.json").write_text((root / "schema" / "tool.schema.json").read_text())
    home = [
        "# AI4Science tool archive",
        "",
        (
            "Community tools for AI4Science on HPC: reviewed by SURF's HPML team, "
            "runnable through the AI4Science API and its assistant. Search with the "
            "box above, or browse by domain."
        ),
        "",
        f"How to add a tool: [the repository's README](https://github.com/{REPO}#readme).",
        "",
        "| Tool | Summary | Latest |",
        "|---|---|---|",
    ]
    nav: list = [{"Home": "index.md"}]
    for domain, label in domains.items():
        in_domain = [e for e in index["tools"] if e["domain"] == domain]
        if not in_domain:
            continue
        pages = [{"Overview": f"{domain}/index.md"}]
        listing = [f"# {label}", "", "| Tool | Summary | Latest |", "|---|---|---|"]
        for entry in in_domain:
            name = entry["name"]
            link = f"[{entry['title']}]({name}/index.md)"
            row = f"| {link} | {entry['summary']} | {entry['latest']} |"
            listing.append(row)
            home.append(row.replace(f"]({name}/", f"]({domain}/{name}/"))
            versions = sorted(
                (t for t in tools if t.id == entry["id"]),
                key=lambda t: t.version,
                reverse=True,
            )
            page = []
            if entry["deprecated"]:
                page += [f'!!! warning "Deprecated"\n    {entry["deprecated"]}', ""]
            page += render_readme(versions[0].spec).split("\n", 1)[1:]
            if len(versions) > 1:
                page += ["", "## Older versions", ""]
                page += [
                    f"- [{t.spec['version']}](https://github.com/{REPO}/tree/main/{t.path})"
                    for t in versions[1:]
                ]
            target = docs / domain / name / "index.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("\n".join(page))
            pages.append({entry["title"]: f"{domain}/{name}/index.md"})
        (docs / domain / "index.md").write_text("\n".join(listing))
        nav.append({label: pages})
    (docs / "index.md").write_text("\n".join(home))
    config = {
        "site_name": "AI4Science tool archive",
        "site_url": SITE_URL,
        "repo_url": f"https://github.com/{REPO}",
        # font: false -- no Google Fonts requests from visitors' browsers.
        "theme": {
            "name": "material",
            "font": False,
            "features": ["search.suggest", "navigation.sections"],
        },
        "plugins": ["search"],
        "markdown_extensions": ["admonition", "tables"],
        "nav": nav,
    }
    # JSON is valid YAML: no YAML library needed.
    (out / "mkdocs.yml").write_text(json.dumps(config, indent=1))


# --- Command line -------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check")
    check.add_argument("--base", help="git ref the change goes into (pull requests)")
    sub.add_parser("readme")
    site = sub.add_parser("site")
    site.add_argument("out", type=Path)
    args = parser.parse_args(argv)

    if args.command == "readme":
        print(f"{write_readmes(ROOT)} README(s) written")
        return 0
    if args.command == "site":
        commit = os.environ.get("GITHUB_SHA") or _git(ROOT, "rev-parse", "HEAD").strip()
        build_site(ROOT, args.out, commit)
        return 0
    problems = check_archive(ROOT)
    if args.base:
        problems += check_changes(ROOT, args.base)
    for problem in problems:
        print(f"::error::{problem}" if os.environ.get("GITHUB_ACTIONS") else problem)
    print(f"{len(load_tools(ROOT))} tool version(s) checked, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
