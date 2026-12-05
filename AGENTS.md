# AGENTS.md

`restic-profile` = a Python CLI (`src/restic_profile/`, tests mirror it under
`tests/`) plus an Ansible collection (`roles/restic_profile`,
`roles/restic_rest_server`, `plugins/`, and the two entry-point playbooks).
See `README.md` for the deployment workflow.

## Tooling - use these, not the defaults

`just <recipe>` is a convenience wrapper for humans; each recipe is a thin
`uv run ...` (see `justfile`). Agents can call `uv run ...` directly when that is
more flexible - the two are equivalent, not mutually exclusive.

- Env/deps: **uv** (`just sync` = `uv sync --group dev`). Never `pip`/`poetry`/`pipenv`.
  The `dev` group includes the Ansible toolchain (`ansible-core`, `ansible-lint`,
  `molecule`) and `galaxy-importer`.
- Lint+format: **ruff** (`just fmt` applies `uv run ruff check --fix` then
  `uv run ruff format`; `just lint` is the read-only check, over
  `src/ tests/ plugins/`). Never `black`/`isort`/`flake8`.
- Typecheck: **ty** (astral-sh/ty), `src/ plugins/` only
  (`just typecheck` = `uv run ty check src/ plugins/`). Never `mypy`.
- Tests: **pytest**. `just test *ARGS` = `uv run pytest -v {{ARGS}} tests/` - ARGS
  go *before* `tests/`, so `just test -k <pattern>`. Or run
  `uv run pytest -v tests/test_file.py` directly.
- Ansible lint: `just ansible-lint` (ansible-compat installs the working tree,
  its `galaxy.yml` dependencies, and `tests/requirements.yml` automatically).
- Molecule: `just molecule-test` / `just molecule-test-one <scenario>` /
  `just molecule-syntax` / `just molecule-list` (see Testing below).
- Docs: `just docs-build` = `NO_MKDOCS_2_WARNING=1 uv run mkdocs build --strict`.
- Python build: `just build-python` = `uv build --out-dir dist/python`.
- Galaxy build: `just build-collection` = build into `dist/collection/`;
  `just galaxy-import` runs `galaxy-importer` on the newest tarball.
- Both artifacts: `just build`.

Python changes MUST pass lint, typecheck, and test before commit.

## Ansible (self-contained layout)

`ansible.cfg` pins `roles_path=./roles` and `collections_path=./.ansible/collections`
so role and collection resolution never reaches user-level/parent paths. The
inventory path still includes `~/.ansible/inventory` by design. Playbooks
reference roles by FQCN (`ak1ra_lab.restic_profile.*`).

- Runtime collection dependencies live in `galaxy.yml`:
  `ak1ra_lab.general` and `community.general`. Installing the collection
  (`.`) resolves them.
- The root `requirements.yml` is the ansible-builder execution-environment
  list (`meta/execution-environment.yml` points at it) and mirrors
  `galaxy.yml`. `tests/requirements.yml` holds only the test-only
  `containers.podman` and `community.docker` collections.
- `just collections-install` installs the released collection from Galaxy for
  a consumer-style check. `just collections-install-local` installs the
  working tree, its Galaxy dependencies, and `tests/requirements.yml`, then
  overlays a local `../ansible-collection-general` checkout when it exists.
- Local lint/Molecule runs always use the working tree: the recipes run
  `collections-install-local` first, and `ansible-compat` installs the working
  tree and its `galaxy.yml` dependencies into `./.ansible/collections`
  (computed from the project dir, ignoring `ansible.cfg`'s
  `collections_path`). It recognizes `requirements.yml` locations only, not a
  root `requirements.yaml`.

Ansible changes MUST pass `ansible-lint` before commit.

## Testing (Molecule)

Molecule scenarios are flat under `extensions/molecule/<scenario>/` and each
one owns its containers. `extensions/molecule/config.yml` is deep-merged into
every scenario; `shared/create.yml` and `shared/destroy.yml` are the lifecycle
playbooks, and container names are derived from the scenario name plus a
checkout hash so parallel runs do not collide.

- `restic_profile_basic` - system-scope backup and retention-only profiles on
  Debian 13, Ubuntu 26.04, Rocky 10, and Fedora 44 (all four containers).
- `restic_profile_user_scope` - user-scope timer on Debian 13, including the
  PAM/linger prerequisites for the per-user systemd manager.
- `restic_rest_server_basic` - Debian package deployment, htpasswd auth, and
  explicit test teardown.

Prerequisites: `uv` and a container runtime (rootless Podman works; CI uses
rootful Podman). Molecule's dependency action installs the test-only
`tests/requirements.yml`; ansible-compat's prerun installs the working tree
and its Galaxy dependencies. The `just molecule-*` recipes run
`collections-install-local` first, so a sibling general checkout is used when
it exists. Run every scenario with `just molecule-test`, one scenario with
`just molecule-test-one restic_profile_basic`, or check the playbooks without
containers with `just molecule-syntax`. A distro is eligible
for the inventory only when its image's bundled Python satisfies the project's
`>=3.11` floor; drop the distro instead of installing a newer Python next to it.

## Docs (bilingual)

`docs/` is served by MkDocs with the i18n plugin (`docs_structure: suffix`):
every page has an English `*.md` and a Simplified-Chinese `*.zh.md` sibling
(e.g. `cli.md` + `cli.zh.md`). When adding or changing user-facing behavior,
update BOTH language files.

## Releases

The collection `version` in `galaxy.yml`, the `fallback_version` in
`pyproject.toml`, the Git tag (`vX.Y.Z`), and `CHANGELOG.md` must agree.

Per release:

1. Update both version fields and promote the `Unreleased` changelog section.
2. Run the full local gate: `just all`, `just molecule-test`, `just build`, and
   `just galaxy-import`.
3. Push `master` and wait for `CI` to pass completely.
4. Tag `vX.Y.Z` on `master` and push the tag. The `Release` workflow runs
   `CI`, publishes the CLI to PyPI, and then builds, runs `galaxy-importer`
   on, and publishes the collection to Ansible Galaxy.
5. Verify both the PyPI project and the Galaxy collection page.

The Galaxy job runs in the protected `release` environment and reads
`ANSIBLE_GALAXY_API_KEY`. The PyPI trusted publisher must target
`release.yml` and the `pypi` environment.
