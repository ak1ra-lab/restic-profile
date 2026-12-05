# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Add `meta/execution-environment.yml` and an execution-environment-only root
  `requirements.yml` for `ansible-builder`

### Changed

- Install the published collection with `just collections-install` and the
  working tree with `just collections-install-local`; local lint and Molecule
  recipes run `collections-install-local` first, with runtime dependencies
  resolved from `galaxy.yml`
- Overlay a sibling `../ansible-collection-general` checkout in
  `collections-install-local` only when it exists, so the recipe also works in
  CI and standalone clones
- Document that ansible-lint recognizes `requirements.yml` locations (not
  `requirements.yaml`) and installs the collection under test automatically

### Removed

- Remove the duplicated root `requirements.yaml`; the root `requirements.yml`
  is now the execution-environment list and `tests/requirements.yml` contains
  only the test-only collections
- Remove the `just ansible-requirements-install` recipe; the execution
  environment requirements are not installed separately

## [0.7.0] - 2026-12-05

### Added

- Support YAML (`.yaml`, `.yml`), TOML (`.toml`), and JSON (`.json`) config
  files in the `restic-profile` CLI, with default auto-discovery of
  `restic-profile.{yaml,yml,toml,json}` across XDG and `/etc/restic-profile`
- Replace platform-specific notifiers with Apprise (`urls: list[str]`),
  supporting 100+ domestic and international notification channels (Telegram,
  DingTalk, WeCom, Feishu/Lark, Bark, Discord, Slack, Matrix, Email, etc.) and
  multi-target fan-out per channel
- Construct target-scoped config dicts directly inside the `deployment_plan`
  filter plugin for lossless YAML serialization

### Changed

- Render `restic-profile.yaml` via `restic-profile.yaml.j2` using
  `ansible.builtin.to_nice_yaml` in the `restic_profile` role and automatically
  clean up legacy `restic-profile.{toml,yml,json}` files during deployment and
  teardown
- Format backup success and failure notifications as escaped semantic HTML
  directly in Python (`restic_profile.notify`) with Apprise `NotifyType.SUCCESS`
  and `NotifyType.FAILURE` and automatic plain-text fallback for non-HTML
  channels
- Rename the standalone config documentation page from `toml-config` to
  `config` and add YAML examples alongside the TOML reference
- Inline CLI logging setup in `restic_profile.cli`

### Removed

- Remove `chaos-utils` and `jinja2` runtime dependencies from `pyproject.toml`
- Remove platform-specific `[notify.*]` schemas (`telegram`, `dingtalk`,
  `wechat`) in favor of unified Apprise `urls`
- Remove built-in `.j2` notify templates, `global.template_dir`,
  `restic_profile_notify_template_dir`, `restic_profile_notify_templates`, and
  `roles/restic_profile/templates/etc/restic-profile/restic-profile.toml.j2`

## [0.6.0] - 2026-12-05

### Added

- Publish `ak1ra_lab.restic_profile` to Ansible Galaxy alongside the PyPI CLI
  via a unified `Release` workflow triggered by `v*` tag pushes that runs CI,
  publishes to PyPI, runs `galaxy-importer`, and publishes to Galaxy with
  `ANSIBLE_GALAXY_API_KEY`
- Add the Galaxy build-import CI gate and a clean-install `ansible-doc` smoke
  test for both roles, the timer module, and all four filters
- Add role READMEs, `meta/argument_specs.yml` variable validation schemas for
  both roles, and filter documentation required by Galaxy import
- Document Galaxy installation in both languages and keep the two playbooks
  in the collection artifact

### Changed

- Replace the legacy `galaxy.yml` manifest with `build_ignore` and declare the
  `ak1ra_lab.general` and `community.general` runtime dependencies
- Raise the minimum supported `ansible-core` to 2.19
- Require non-empty `repository` and `password` fields, enforce non-negative
  `keep_*` retention counts, and reject transient fields in TOML configuration
- Apply `top_files_limit` to `diff_changes` in success notifications and wrap
  the full notification pipeline in best-effort error handling
- Split collection requirements into runtime `requirements.yaml` and
  test-only `tests/requirements.yml`
- Rename the GitHub workflows to `.yml`, align the CI/docs/release scaffolding
  with the sibling collections, and build PyPI artifacts into `dist/python`
- Flatten the Molecule scenarios, re-enable idempotence testing, and give each
  scenario its own containers with Molecule's dependency action
- Align `justfile` (`collections-install`, read-only `lint` and `fmt`),
  pre-commit, `ansible-lint`, and `yamlfmt` configuration with the sibling
  collections

### Removed

- Remove the unused `distlib` development dependency, the legacy Galaxy
  manifest builder, and the obsolete `unit-test` and
  `ansible-collection-build` `just` aliases

### Fixed

- Include `meta/runtime.yml`, role READMEs, and filter documentation in the
  Galaxy artifact so `galaxy-importer` succeeds
- Isolate repository and notification secrets per deployment target in
  `restic-profile.toml` and redact secret values from CLI debug logs
- Ensure `after` hooks run via `try`/`finally`, raise `WorkflowError` from
  `run_unlock`, and include error details in hook-failure notifications
- Prune stale hook scripts via `deployment_plan`, wait for the user systemd
  D-Bus socket after enabling linger, gate `daemon-reload` on unit changes,
  and guard check mode and absent-state lookups in `restic_profile`
- Guard missing binaries and check mode, refresh package caches when
  `pkg_deps` are needed, notify service restart on unit or `go_build` binary
  changes, ensure the htpasswd parent directory exists, and fix boolean
  casting in `restic_rest_server`
- Harden the `deployment_plan` filters and `systemd_timer_state` module with
  strict input validation, consistent `unit_prefix` paths, `--` option
  termination, numeric `runtime_uid` checks, and stderr reporting

## [0.5.0] - 2026-10-24

### Added

- Add Python 3.14 to the published package classifiers
- Validate `restic_profile_state` against `present`/`absent` during preflight
- Create the `restic_rest_server_backup_dir` storage root with service-user
  ownership before starting `rest-server`

### Changed

- Limit the official distribution matrix to the latest tested releases:
  Debian 13, Ubuntu 26.04, Rocky Linux 10, and Fedora 44; drop EL 9 and
  Fedora 43 from the role metadata
- Raise the minimum supported `ansible-core` version to 2.18
- Escape user-provided values when rendering `restic-profile.toml` so quotes,
  backslashes, and newlines in credentials or paths produce valid TOML
- Treat notification delivery as best-effort: transport errors are logged and
  no longer mask the backup or retention result
- Use `module.run_command` in the `systemd_timer_state` module instead of
  calling `subprocess` directly

### Removed

- Remove the Test PyPI publishing workflow and its README badge

### Fixed

- Accept the required profile name with `--unlock` instead of rejecting the
  combination as invalid
- Keep `--unlock` in dry-run mode when `--dry-run notify` is used
- Report inline retention failures as retention failures instead of backup
  failures
- Stop active timers before `daemon-reload` when their scheduling changes
- Align package-cache refresh and platform metadata across all supported
  distributions
- Reject unknown keys in the TOML configuration instead of silently ignoring
  them

## [0.4.1] - 2026-08-11

### Changed

- Update the built-in `notify_success.md.j2` template formatting for headings
  and diff summary list items

## [0.4.0] - 2026-08-11

### Added

- Multi-Linux-distro support in Ansible roles (`restic_profile`,
  `restic_rest_server`): Arch, Debian, RedHat, and SUSE, with per-distro
  package-name mappings in `vars/*.yml` and an `os_family` preflight
  check; replace `ansible.builtin.apt` with `ansible.builtin.package`

### Changed

- Rename `install_source` value `apt` to `package` in both roles
  (breaking for existing inventory/group_vars)
- Move the `restic-rest-server` env file to `/etc/restic-rest-server/env`
- Pin `ansible.cfg` `roles_path` and `collections_path` to project-local
  paths (`./roles`, `./.ansible/collections`); rename `requirements.yml`
  to `requirements.yaml`
- Add `restic_profile_file_prefix` vars for customizing managed file
  paths

### Fixed

- Only run `apt update_cache` on Debian-family hosts when
  `install_source == 'package'`
- Correct `loop_control.label` typo in role tasks

## [0.3.0] - 2026-07-13

### Added

- Per-profile systemd user-scope support via `systemd_scope: user` and
  `systemd_user` fields - deploys config to `~/.config/restic-profile/`
  and systemd units to `~/.config/systemd/user/` with automatic
  `loginctl enable-linger` and `XDG_RUNTIME_DIR` handling
- CLI config resolution via XDG search path - when `--config` is omitted,
  searches `~/.config/restic-profile/restic-profile.toml` then falls back
  to `/etc/restic-profile/restic-profile.toml`

## [0.2.1] - 2026-07-07

### Fixed

- Orphaned `.exclude` and `.env` file cleanup could incorrectly delete all
  managed files due to intermediate `regex_replace` path construction.
  Rewritten to build absolute paths directly in the Jinja2 template.

## [0.2.0] - 2026-07-07

### Added

- Runtime environment variable injection at repository level
  (`[repositories.<name>.env]`) for restic-native settings such as
  `RESTIC_COMPRESSION`, `RESTIC_PACK_SIZE`, and `HTTP_PROXY`
- Runtime environment variable injection at profile level
  (`[profiles.<name>.env]`) for hook credentials such as `PGPASSWORD`,
  `MYSQL_PWD` - applied after repository env so profile env takes precedence
- Runtime environment variable injection at notify channel level
  (`[notify.<name>.env]`) for proxy settings that only affect notification
  HTTP calls
- IM success/failure notifications via Telegram, DingTalk, and WeChat with
  snapshot diff stats, repository stats, and top-N largest files

### Changed

- Replace `Any` with strict `TypedDict`s for Restic JSON data parsing in
  the notify module
- Reorganize `Profile` model field order and docs by semantic groups:
  external refs, scheduling, runtime overrides, env+hooks, tasks

### Fixed

- Preserve progress bar during interactive execution
- Clean up orphaned `.exclude` files alongside `.env` files when profiles
  are disabled or their `exclude_file_content` is cleared
- Improve error handling in hook failure notifications

## [0.1.0] - 2026-07-02

### Added

- **`restic-profile` CLI**: a TOML-configurable Python wrapper around `restic`
  that runs backup and retention actions per profile with hook-driven lifecycle
  management.
- **`restic_profile` Ansible role**: deploys the `restic` binary, the
  `restic-profile` Python package, the TOML config, per-repository credential
  env files, per-profile exclude files, hook scripts, and a systemd
  service+timer pair per enabled profile.
- **`restic_rest_server` Ansible role**: deploys a `rest-server` instance for
  hosting restic repositories.
- **Configuration model**: repositories define credentials and URLs; profiles
  reference a repository and carry nested `backup`, `retention`, and `hooks`
  sections.
- **Systemd resource controls**: per-profile `CPUQuota=`, `Nice=`,
  `IOSchedulingClass=`, and `IOSchedulingPriority=` overrides inherited from
  global defaults.
- **`restic-profile-scope` helper**: runs `restic-profile` in a transient
  `systemd-run --scope` with the same resource controls as managed timer
  services for interactive use.
- **Hook system**: supports inline `hooks.<phase>` commands together with
  file-backed `hooks.<phase>_scripts` and `hooks.<phase>_templates` rendered
  to `/etc/restic-profile/hooks.d/`.
- **Storage backend support**: local paths, REST server, S3-compatible, and
  Google Cloud Storage.
- **Multiple install sources**:
  - `restic` binary: `apt`, `go_build` (control-node build), or `existing`.
  - `restic-profile` Python package: `local` (control-node wheel build),
    `pypi`, or `testpypi`.
- **Preflight validation**: catch missing repository credentials, malformed
  profiles, empty backup sources, and idle retention blocks before writing
  any files.
- **State management**: `restic_profile_state: absent` tears down all managed
  systemd units, config files, hook scripts, and the venv.
- **Orphan unit cleanup**: automatically stops, disables, and removes systemd
  units for profiles removed or renamed in `restic_profile_profiles` during a
  normal `state: present` run.
- **Stale lock handling**: `restic-profile --unlock <name>` CLI flag for
  manual stale lock removal, plus per-profile `unlock` config field that
  automatically runs `restic unlock` before backup/retention to prevent
  interrupted processes from blocking future jobs.
- Full Python test suite with type checking (`ty`) and Ansible lint coverage.
