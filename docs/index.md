# restic-profile

Profile-based [restic](https://restic.net/) wrapper, deployed with Ansible.

This project is an Ansible collection (`ak1ra_lab.restic_profile`) that installs
and configures the `restic-profile` CLI on local or remote hosts:

- **restic-profile** CLI - reads a YAML, TOML, or JSON config and runs
  `restic backup` / `forget` / `prune` with hooks and Apprise notifications.
- **restic_profile** role - deploys the CLI, renders `restic-profile.yaml`, and
  manages one systemd timer per profile (including user-level
  `systemd_scope: user`).
- **restic_rest_server** role - deploys a [rest-server](https://github.com/restic/rest-server)
  instance for remote backup storage.

## Deploy with Ansible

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

Galaxy resolves the `ak1ra_lab.general` and `community.general` dependencies.
The collection requires `ansible-core >= 2.19`. The repository also ships
`meta/execution-environment.yml` and the controller-side `requirements.yml`
used by `ansible-builder`.

The two playbooks remain in this repository and are included in the Galaxy
artifact. Clone the repo when you want to run them with the example inventory
layout:

```shell
git clone https://github.com/ak1ra-lab/restic-profile.git
cd restic-profile
ansible-galaxy collection install --force --collections-path .ansible/collections .
ansible-playbook playbooks/restic-profile.yaml
```

Installing the checkout also resolves the `ak1ra_lab.general` and
`community.general` dependencies declared in `galaxy.yml`.

Then pick an example from [restic-profile examples](restic-profile/examples.md)
and fill in your host_vars. See [Ansible toolchain](ansible-toolchain.md) for the
control-node setup. Building restic from source
(`restic_profile_restic_install_source: go_build`) also needs a `go` toolchain on
the control node.

## Standalone CLI (without Ansible)

The CLI is also published on PyPI for manual or cron-driven use - no Ansible,
root, or systemd required:

```shell
uv tool install restic-profile-cli
restic-profile -c /path/to/my.yaml --check
restic-profile -c /path/to/my.yaml myprofile
```

Start from the [Config template](restic-profile/config.md) (YAML, TOML, and JSON share the same structure).

## Pages

| You want to...                                         | Start here                                       |
| ------------------------------------------------------ | ------------------------------------------------ |
| Deploy backup profiles with Ansible                    | [Ansible examples](restic-profile/examples.md)   |
| Set up the Ansible toolchain                           | [Ansible toolchain](ansible-toolchain.md)        |
| Write a YAML/TOML/JSON config for use without Ansible  | [Config template](restic-profile/config.md) |
| Understand CLI flags                                   | [CLI reference](restic-profile/cli.md)           |
| Deploy a backup server (rest-server)                   | [restic-rest-server](restic-rest-server.md)      |

See `roles/restic_profile/defaults/main.yaml` for all role variables and their defaults.
