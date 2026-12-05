# restic_profile

Deploy the `restic-profile` CLI and one systemd service/timer pair per enabled
backup profile.

The role renders the YAML configuration and per-repository credential files,
installs the CLI into a dedicated virtual environment, deploys hook scripts and
exclude files, and manages both system-scope and user-scope systemd units.

## Requirements

- Controller: `ansible-core >= 2.19`.
- Managed node: Linux with systemd and Python `>= 3.11`.
- Collections: `ak1ra_lab.general` and `community.general` (declared in
  `galaxy.yml`).
- `restic` on the managed node, or one of the role-managed install sources.
- `uv` on the controller when `restic_profile_pip_install_source: local`.

## Deployed resources

- `restic-profile` in a virtual environment (`restic_profile_venv_dir`).
- `/usr/local/bin/restic-profile` and `restic-profile-scope` helper links.
- `restic-profile.yaml`, repository `.env` files, exclude files, and hook
  scripts under `/etc/restic-profile` (system scope) or the user's XDG
  directories (user scope).
- One `restic-profile-<profile>.service` and optional `.timer` unit per profile.
- A registry file used to clean up units and files for removed profiles.

## Key variables

| Variable | Default | Description |
| --- | --- | --- |
| `restic_profile_state` | `present` | Set to `absent` to stop timers and remove managed files. |
| `restic_profile_repositories` | `{}` | Repository URLs, credentials, and per-repository environment. |
| `restic_profile_profiles` | `{}` | Backup/retention profiles, schedules, hooks, and systemd overrides. |
| `restic_profile_notify_configs` | `{}` | Apprise-backed notification channels (Telegram, DingTalk, WeCom, Feishu, Bark, Discord, Email, and more). |
| `restic_profile_pip_install_source` | `pypi` | Install the CLI from PyPI or build the local wheel. |
| `restic_profile_restic_install_source` | `package` | Install restic from the distribution, `go_build`, or use an existing binary. |

The complete annotated variable reference lives in
[`defaults/main.yaml`](https://github.com/ak1ra-lab/restic-profile/blob/master/roles/restic_profile/defaults/main.yaml).

## Example

```yaml
- name: Manage restic backup profiles
  hosts: backup_nodes
  gather_facts: true
  become: true
  roles:
    - role: ak1ra_lab.restic_profile.restic_profile
      vars:
        restic_profile_repositories:
          local:
            repository: /srv/restic
            password: "{{ vault_restic_password }}"
        restic_profile_profiles:
          home:
            repository_ref: local
            on_calendar: daily
            backup:
              sources:
                - /home
            retention:
              keep_daily: 7
              keep_weekly: 4
```

## Idempotency and check mode

- Running the role repeatedly converges cleanly with zero changes when inputs
  are unchanged.
- `--check` mode is supported on both fresh and existing hosts (unit start and
  user-bus readiness waits are skipped during check mode when units do not yet
  exist).
- Variable types and choices are validated via `meta/argument_specs.yml`.

See the [collection documentation](https://ak1ra-lab.github.io/restic-profile/)
for notification channels, hooks, user-scope profiles, and rest-server
deployment.
