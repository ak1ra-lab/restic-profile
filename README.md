# restic-profile

**English** | [简体中文](https://github.com/ak1ra-lab/restic-profile/blob/master/README.zh-CN.md)

[![CI](https://img.shields.io/github/actions/workflow/status/ak1ra-lab/restic-profile/.github%2Fworkflows%2Fci.yml?branch=master)](https://github.com/ak1ra-lab/restic-profile/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/actions/workflow/status/ak1ra-lab/restic-profile/.github%2Fworkflows%2Frelease.yml?label=release)](https://github.com/ak1ra-lab/restic-profile/actions/workflows/release.yml)
[![PyPI - Version](https://img.shields.io/pypi/v/restic-profile-cli)](https://pypi.org/project/restic-profile-cli/)
[![Ansible Galaxy](https://img.shields.io/badge/galaxy-ak1ra__lab.restic__profile-1f6feb)](https://galaxy.ansible.com/ui/repo/published/ak1ra_lab/restic_profile/)
[![Docs](https://img.shields.io/badge/docs-online-0a7ea4)](https://ak1ra-lab.github.io/restic-profile/)

Profile-based [restic](https://restic.net/) wrapper, deployed with Ansible.

This repository is an Ansible collection (`ak1ra_lab.restic_profile`) plus the
`restic-profile` CLI it installs:

- **restic-profile** - reads a YAML, TOML, or JSON config and runs
  `restic backup` / `forget` / `prune` with hooks and Apprise notifications.
- **restic_profile** role - deploys the CLI, renders `restic-profile.yaml`, and
  manages one systemd timer per profile (including user-level
  `systemd_scope: user`).
- **restic_rest_server** role - deploys a [rest-server](https://github.com/restic/rest-server)
  instance for remote backup storage.

## Install the Ansible collection

Install the released collection from Ansible Galaxy:

```shell
ansible-galaxy collection install ak1ra_lab.restic_profile
```

Or pin it in a consumer `requirements.yml`:

```yaml
---
collections:
  - name: ak1ra_lab.restic_profile
    version: ">=0.7.0"
```

```shell
ansible-galaxy collection install -r requirements.yml
```

Galaxy resolves the `ak1ra_lab.general` and `community.general` dependencies
automatically. The collection requires `ansible-core >= 2.19`. The repository
also ships `meta/execution-environment.yml` and the controller-side
`requirements.yml` used by `ansible-builder`.

The two playbooks remain in this repository and are included in the Galaxy
artifact. Clone the repository when you want to run them with the example
inventory layout:

```shell
git clone https://github.com/ak1ra-lab/restic-profile.git
cd restic-profile
ansible-galaxy collection install --force --collections-path .ansible/collections .
ansible-playbook playbooks/restic-profile.yaml
```

Installing the checkout also resolves the `ak1ra_lab.general` and
`community.general` dependencies declared in `galaxy.yml`.

Pick an example from [Ansible examples][examples], fill in your `host_vars`, and
run the playbook. See [Ansible toolchain][toolchain] for the control-node setup;
building restic from source (`restic_profile_restic_install_source: go_build`)
also needs a `go` toolchain.

## Install the CLI

Install the CLI on its own - Ansible, root, and systemd are not needed. `restic`
must be installed and on `PATH`:

```shell
uv tool install restic-profile-cli
restic-profile --help
```

Start from the [config template][config].

## Documentation

Full documentation: <https://ak1ra-lab.github.io/restic-profile/>

- [Ansible examples][examples]
- [Config template][config]
- [CLI reference][cli]
- [restic-rest-server][server]
- [Ansible toolchain][toolchain]

## Development

```shell
uv sync --group dev
just fmt
just lint
just typecheck
just test
```

`just collections-install` installs the released collection from Galaxy for a
consumer-style check. `just ansible-lint` and the `just molecule-*` recipes run
`just collections-install-local` first, so they use the working tree and a
sibling `../ansible-collection-general` checkout when it exists.

See [AGENTS.md](https://github.com/ak1ra-lab/restic-profile/blob/master/AGENTS.md)
for the Ansible, Molecule, release, and documentation workflow.

## License

MIT — see [LICENSE](https://github.com/ak1ra-lab/restic-profile/blob/master/LICENSE).

[examples]: https://ak1ra-lab.github.io/restic-profile/restic-profile/examples/
[config]: https://ak1ra-lab.github.io/restic-profile/restic-profile/config/
[cli]: https://ak1ra-lab.github.io/restic-profile/restic-profile/cli/
[server]: https://ak1ra-lab.github.io/restic-profile/restic-rest-server/
[toolchain]: https://ak1ra-lab.github.io/restic-profile/ansible-toolchain/
