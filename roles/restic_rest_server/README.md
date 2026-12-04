# restic_rest_server

Deploy a [restic-rest-server](https://github.com/restic/rest-server) instance for
hosting restic repositories over HTTP.

The role installs the server, prepares the backup storage directory, manages an
htpasswd authentication file and the environment file, and runs the service
under systemd.

## Requirements

- Controller: `ansible-core >= 2.19`.
- Managed node: Linux with systemd and Python `>= 3.11`.
- Collections: `ak1ra_lab.general` and `community.general` (declared in
  `galaxy.yml`).
- The `restic-rest-server` package from the distribution, or a local/remote
  binary when using the `go_build` install source.

## Deployed resources

- The `restic-rest-server` binary and a dedicated system user.
- `/etc/restic-rest-server/env` and the htpasswd file.
- The backup storage root with service-user ownership.
- A `restic-rest-server.service` systemd unit.

## Key variables

| Variable | Default | Description |
| --- | --- | --- |
| `restic_rest_server_binary_install_source` | `package` | `package`, `go_build`, or `existing`. |
| `restic_rest_server_backup_dir` | `/srv/restic` | Repository storage root. |
| `restic_rest_server_htpasswd_users` | `[]` | Basic-auth users and passwords for htpasswd. |
| `restic_rest_server_listen` | `":8012"` | Service listen address and port. |
| `restic_rest_server_append_only` | `true` | Enable rest-server append-only mode. |
| `restic_rest_server_private_repos` | `true` | Keep repositories private to their owner. |

The complete annotated variable reference lives in
[`defaults/main.yaml`](https://github.com/ak1ra-lab/restic-profile/blob/master/roles/restic_rest_server/defaults/main.yaml).

## Example

```yaml
- name: Deploy restic-rest-server
  hosts: backup_server
  gather_facts: true
  become: true
  roles:
    - role: ak1ra_lab.restic_profile.restic_rest_server
      vars:
        restic_rest_server_htpasswd_users:
          - name: backup
            password: "{{ vault_rest_server_password }}"
        restic_rest_server_backup_dir: /srv/restic
```

## Outbound facts and check mode

- Sets `restic_rest_server_exec_path` (resolved binary path) and
  `restic_rest_server_available` (boolean indicating the executable exists).
- Supports `--check` mode on fresh hosts without failing on not-yet-installed
  binaries; variable types and choices are validated via
  `meta/argument_specs.yml`.

See the [collection documentation](https://ak1ra-lab.github.io/restic-profile/)
for TLS reverse-proxy examples and client-side repository configuration.
