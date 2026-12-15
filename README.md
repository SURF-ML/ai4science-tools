# AI4Science tool archive

Community tools for AI4Science on HPC, reviewed by SURF's HPML team.
Each tool is a small, documented program with a fixed interface (JSON in,
JSON out) that runs as a Slurm job, through the
[AI4Science API](https://github.com/SURF-ML/ai4science-client) and its
assistant.

- **Browse and search:** <https://surf-ml.github.io/ai4science-tools/>
- **For programs and agents:** [`index.json`](https://surf-ml.github.io/ai4science-tools/index.json)
  lists every tool and version with the SHA-256 of each file.

## Layout

```
{domain}/{name}/{version}/
    tool.json    what the tool is, how it runs, and its documentation
    README.md    generated from tool.json (never edit by hand)
    *.py ...     the tool's own files: plain text, flat, 1 MB in total
domains.json     the domains a tool can be in
deprecated.json  tools or versions that should no longer be used, and why
schema/          tool.schema.json, the schema every tool.json follows
```

## Adding a tool

**Through the assistant or the API** (no GitHub account needed): ask the
assistant to publish your tool, or use the API's community tool
submission. A pull request is opened for you here; you see review
comments through the same route, and you send changes the same way.

**Directly on GitHub:**

1. Copy an existing tool (e.g. [`chemistry/rdkit_descriptors/1.0.0`](chemistry/rdkit_descriptors/1.0.0))
   to `{domain}/{name}/{version}/` and edit `tool.json` and the code.
2. `uv sync` then `uv run python scripts/archive.py readme` writes the README.
3. `uv run python scripts/archive.py check` must report no problems.
4. Open a pull request and fill in the checklist.

### What every tool needs (checked automatically)

- `tool.json` valid against [`schema/tool.schema.json`](schema/tool.schema.json), and its
  folder matching its domain, name and version. The domain must be in
  `domains.json`; a new domain is added by the HPML team.
- Documentation: a one-line summary, usage, a worked example whose input
  fits `input_schema` (and output fits `output_schema`), limitations and
  tags.
- Exact pins only (`package==1.2.3`), without known vulnerabilities.
- An open-source license from the list in `scripts/archive.py`.
- Text files only, no secrets (gitleaks), at most 20 files and 1 MB.
- The entrypoint reads `./input.json` and writes `./output.json`; only the
  declared dependencies or EESSI modules are available.

## Versions never change

A published version is immutable: anything that runs it later runs exactly
the same code. To fix or improve a tool, add a new, higher version. A
version that should no longer be used is listed in `deprecated.json`
(with a reason) by the HPML team; it stays available for reproducibility.

## Review

Every change needs approval from the HPML team (CODEOWNERS) and green
checks; nobody pushes to `main` directly. Pull requests without activity
for 30 days are closed (they can be reopened).

## Licence

The archive's own files (scripts, schema, workflows) are MIT licensed.
Each tool has its own license, stated in its `tool.json`.
