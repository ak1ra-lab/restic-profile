# SPDX-License-Identifier: MIT
"""Deployment-plan and deployment-targets filters for the
ak1ra_lab.restic_profile collection.

``deployment_plan`` turns the user's ``restic_profile_profiles`` and
``restic_profile_repositories`` dicts into a single structured plan that the
role tasks consume directly - no more inline Jinja loops in YAML.

``deployment_targets`` groups enabled profiles by ``(scope, user)`` and
computes the per-target filesystem paths (config_dir, unit_dir, ownership,
etc.) so the role can loop over targets and call ``deployment_plan`` once
per target.

Both filters are pure Python and do not import Ansible at runtime (a fallback
``AnsibleFilterError`` is defined for pytest).
"""

from __future__ import annotations

import posixpath
from collections.abc import Mapping, Sequence
from typing import Any

try:  # pragma: no cover - only inside Ansible runtime
    from ansible.errors import AnsibleFilterError
except ImportError:  # pragma: no cover - pytest without Ansible

    class AnsibleFilterError(Exception):
        """Stand-in for ansible.errors.AnsibleFilterError."""


DOCUMENTATION = r"""
---
name: deployment_plan
version_added: "0.1.0"
short_description: Build the restic-profile deployment plan
description:
  - Compute the service units, exclude files, repository environment files,
    managed hook files, referenced repository/notify names, structured YAML
    configuration payload, and expected paths from the role's profile and
    repository definitions.
  - The same plugin file also exports C(deployment_targets),
    C(orphan_targets) and C(user_scope_users), which group enabled profiles by
    systemd scope and user and compute the paths used for orphan cleanup.
options:
  _input:
    description:
      - Profile definitions, normally C(restic_profile_profiles).
    type: dict
    required: true
  repositories:
    description:
      - Repository definitions, normally C(restic_profile_repositories).
    type: dict
    required: true
  config_dir:
    description:
      - Directory where managed exclude and environment files are written.
    type: str
    required: true
  unit_prefix:
    description:
      - Prefix for generated systemd unit names and managed config/hook files.
    type: str
    required: true
  profile_names:
    description:
      - Optional restriction to a subset of profile names.
      - When omitted, every enabled profile is included.
    type: list
    elements: str
    required: false
  hooks_dir:
    description:
      - Optional directory where managed hook scripts/templates are written.
      - Defaults to C(<config_dir>/hooks.d).
    type: str
    required: false
  notify_configs:
    description:
      - Optional mapping of Apprise notification channel definitions, normally
        C(restic_profile_notify_configs).
    type: dict
    required: false
  global_settings:
    description:
      - Optional mapping of global CLI defaults (C(restic_binary), C(no_cache),
        C(retry_lock), C(unlock)).
    type: dict
    required: false
author:
  - ak1ra
"""

EXAMPLES = r"""
- name: Build the deployment plan for all profiles
  ansible.builtin.set_fact:
    restic_profile_plan: >-
      {{ restic_profile_profiles
         | ak1ra_lab.restic_profile.deployment_plan(
             restic_profile_repositories,
             '/etc/restic-profile',
             'restic-profile-') }}

- name: Build a plan for one user-scope target
  ansible.builtin.set_fact:
    restic_profile_target_plan: >-
      {{ restic_profile_profiles
         | ak1ra_lab.restic_profile.deployment_plan(
             restic_profile_repositories,
             target.config_dir,
             'restic-profile-',
             target.profile_names) }}
"""

RETURN = r"""
_value:
  description: Structured deployment plan for the selected profiles.
  type: dict
  returned: always
  contains:
    service_units:
      description:
        - One entry per enabled profile with the profile definition, unit name
          and timer flags.
      type: list
      elements: dict
    exclude_files:
      description:
        - Exclude files that must be written for profiles with
          C(backup.exclude_file_content).
      type: list
      elements: dict
    env_files:
      description:
        - Repository environment files, de-duplicated by C(repository_ref).
      type: list
      elements: dict
    hook_files:
      description:
        - Managed hook scripts and templates to deploy under C(hooks_dir).
      type: list
      elements: dict
    profile_hook_paths:
      description:
        - Per-profile mapping of hook phase name to deployed hook file paths.
      type: dict
    referenced_repositories:
      description:
        - Unique repository names referenced by the enabled profiles in order.
      type: list
      elements: str
    referenced_notify_refs:
      description:
        - Unique notify channel names referenced by the enabled profiles in order.
      type: list
      elements: str
    expected_unit_names:
      description:
        - Unit base names used for stale-file detection.
      type: list
      elements: str
    expected_exclude_paths:
      description:
        - Absolute exclude-file paths used for stale-file detection.
      type: list
      elements: str
    expected_env_paths:
      description:
        - Absolute repository environment-file paths used for stale-file detection.
      type: list
      elements: str
    expected_hook_paths:
      description:
        - Absolute managed hook file paths used for stale-file detection.
      type: list
      elements: str
    config:
      description:
        - Target-scoped structured configuration dictionary ready to be
          serialized to C(restic-profile.yaml).
      type: dict
"""

_HOOK_PHASES = ("prevalidate", "before", "after", "failure", "success")
_VALID_SCOPES = frozenset({"system", "user"})
_RETENTION_KEEP_FIELDS = (
    "keep_last",
    "keep_hourly",
    "keep_daily",
    "keep_weekly",
    "keep_monthly",
    "keep_yearly",
)


def _clean_str(value: Any, default: str = "") -> str:
    """Return a stripped plain string for *value*, treating None as *default*."""
    if value is None:
        return default
    return str(value).strip()


def _plain_str(value: Any, default: str = "") -> str:
    """Return an unstripped plain built-in ``str`` for *value*."""
    if value is None:
        return default
    return str(value)


def _truthy(value: Any, default: bool = True) -> bool:
    """Return a bool for *value*, treating missing/None as *default*."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "on", "1"}:
            return True
        if lowered in {"false", "no", "off", "0"}:
            return False
        raise AnsibleFilterError(f"Invalid boolean value {value!r}")
    return bool(value)


def _join(*parts: str) -> str:
    """Join path components with forward slashes (POSIX, controller-safe)."""
    return posixpath.join(*[p for p in parts if p != ""])


def _hook_extension(src: str, *, strip_j2: bool = False) -> str:
    """Derive the deployed hook filename extension from *src*."""
    basename = posixpath.basename(src)
    if strip_j2:
        basename = basename.removesuffix(".j2")
    if "." in basename:
        return f".{basename.rsplit('.', 1)[1]}"
    return ".sh"


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise AnsibleFilterError(f"Expected a mapping for '{name}', got {type(value).__name__}.")
    return value


def _str_dict(value: Any, name: str) -> dict[str, str]:
    mapping = _require_mapping(value, name)
    return {str(k): str(v) for k, v in mapping.items()}


def _build_repository_config(rname: str, raw: Any) -> dict[str, Any]:
    """Build a plain-Python repository config mapping for *rname*."""
    r = _require_mapping(raw, f"repositories.{rname}")
    entry: dict[str, Any] = {
        "repository": _plain_str(r.get("repository")),
        "password": _plain_str(r.get("password")),
    }
    if _plain_str(r.get("rest_username")):
        entry["rest_username"] = _plain_str(r.get("rest_username"))
        entry["rest_password"] = _plain_str(r.get("rest_password"))
    if _plain_str(r.get("cacert")):
        entry["cacert"] = _plain_str(r.get("cacert"))
    if _plain_str(r.get("aws_access_key_id")):
        entry["aws_default_region"] = _plain_str(r.get("aws_default_region"))
        entry["aws_access_key_id"] = _plain_str(r.get("aws_access_key_id"))
        entry["aws_secret_access_key"] = _plain_str(r.get("aws_secret_access_key"))
    if _plain_str(r.get("google_project_id")):
        entry["google_project_id"] = _plain_str(r.get("google_project_id"))
        entry["google_application_credentials"] = _plain_str(r.get("google_application_credentials"))
        entry["google_access_token"] = _plain_str(r.get("google_access_token"))
    if r.get("env"):
        entry["env"] = _str_dict(r["env"], f"repositories.{rname}.env")
    return entry


def _build_notify_config(nname: str, raw: Any) -> dict[str, Any]:
    """Build a plain-Python Apprise notify channel config for *nname*."""
    ncfg = _require_mapping(raw, f"notify.{nname}")
    raw_urls = ncfg.get("urls")
    if isinstance(raw_urls, (str, bytes)) or not isinstance(raw_urls, Sequence) or len(raw_urls) == 0:
        raise AnsibleFilterError(f"Notify config '{nname}' must define a non-empty 'urls' list.")
    urls: list[str] = []
    for url in raw_urls:
        cleaned = _clean_str(url)
        if not cleaned:
            raise AnsibleFilterError(f"Notify config '{nname}' contains an empty URL entry.")
        urls.append(cleaned)

    entry: dict[str, Any] = {"urls": urls}
    if "top_files_limit" in ncfg and ncfg["top_files_limit"] is not None:
        entry["top_files_limit"] = int(ncfg["top_files_limit"])
    if ncfg.get("env"):
        entry["env"] = _str_dict(ncfg["env"], f"notify.{nname}.env")
    return entry


def _build_profile_config(
    pname: str,
    profile_map: Mapping[str, Any],
    *,
    ref: str,
    notify_ref: str,
    exclude_path: str | None,
    managed_hooks: Mapping[str, list[str]],
) -> dict[str, Any]:
    """Build a plain-Python CLI profile config dict (stripping Ansible-only keys)."""
    entry: dict[str, Any] = {"repository_ref": ref}

    if _plain_str(profile_map.get("tag")):
        entry["tag"] = _plain_str(profile_map.get("tag"))
    if profile_map.get("on_calendar") is not None:
        entry["on_calendar"] = _plain_str(profile_map.get("on_calendar"))
    if profile_map.get("randomized_delay_sec") is not None:
        entry["randomized_delay_sec"] = _plain_str(profile_map.get("randomized_delay_sec"))

    # Per-profile runtime overrides: preserve explicit values; omit unset keys so [global] applies.
    if "restic_binary" in profile_map and profile_map["restic_binary"] is not None:
        entry["restic_binary"] = _plain_str(profile_map["restic_binary"])
    if "no_cache" in profile_map and profile_map["no_cache"] is not None:
        entry["no_cache"] = _truthy(profile_map["no_cache"], default=False)
    if "retry_lock" in profile_map and profile_map["retry_lock"] is not None:
        entry["retry_lock"] = _plain_str(profile_map["retry_lock"])
    if "unlock" in profile_map and profile_map["unlock"] is not None:
        entry["unlock"] = _truthy(profile_map["unlock"], default=False)

    if notify_ref:
        entry["notify_ref"] = notify_ref
    if profile_map.get("env"):
        entry["env"] = _str_dict(profile_map["env"], f"profiles.{pname}.env")

    backup = profile_map.get("backup")
    if isinstance(backup, Mapping):
        backup_cfg: dict[str, Any] = {
            "sources": [_plain_str(s) for s in (backup.get("sources") or [])],
        }
        if "exclude_patterns" in backup and backup["exclude_patterns"] is not None:
            backup_cfg["exclude_patterns"] = [_plain_str(p) for p in backup["exclude_patterns"]]
        if exclude_path:
            backup_cfg["exclude_file"] = exclude_path
        elif _plain_str(backup.get("exclude_file")):
            backup_cfg["exclude_file"] = _plain_str(backup.get("exclude_file"))
        if "one_file_system" in backup and backup["one_file_system"] is not None:
            backup_cfg["one_file_system"] = _truthy(backup["one_file_system"], default=False)
        entry["backup"] = backup_cfg

    retention = profile_map.get("retention")
    if isinstance(retention, Mapping):
        retention_cfg: dict[str, Any] = {field: int(retention.get(field) or 0) for field in _RETENTION_KEEP_FIELDS}
        if "prune" in retention and retention["prune"] is not None:
            retention_cfg["prune"] = _truthy(retention["prune"], default=False)
        if "forget_current_host" in retention and retention["forget_current_host"] is not None:
            retention_cfg["forget_current_host"] = _truthy(retention["forget_current_host"], default=True)
        entry["retention"] = retention_cfg

    hooks = profile_map.get("hooks")
    hooks_map: Mapping[str, Any] = hooks if isinstance(hooks, Mapping) else {}
    hooks_shell = _plain_str(hooks_map.get("shell"), default="/bin/sh") or "/bin/sh"
    hooks_cfg: dict[str, Any] = {}
    for phase in _HOOK_PHASES:
        inline_cmds = [_plain_str(cmd) for cmd in (hooks_map.get(phase) or [])]
        managed_cmds = list(managed_hooks.get(phase, []))
        combined = inline_cmds + managed_cmds
        if combined:
            hooks_cfg[phase] = combined
    if hooks_cfg or hooks_shell != "/bin/sh":
        entry["hooks"] = {"shell": hooks_shell, **hooks_cfg}

    return entry


def deployment_plan(
    profiles: dict[str, Any],
    repositories: dict[str, Any],
    config_dir: str,
    unit_prefix: str,
    profile_names: list[str] | None = None,
    hooks_dir: str | None = None,
    notify_configs: dict[str, Any] | None = None,
    global_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute the deployment plan from profile and repository definitions.

    Parameters
    ----------
    profiles:
        The ``restic_profile_profiles`` dict - each key is a profile name,
        each value is the profile configuration dict.
    repositories:
        The ``restic_profile_repositories`` dict - each key is a repository
        reference name, each value is the repository credentials dict.
    config_dir:
        Directory where exclude files and env files live
        (e.g. ``/etc/restic-profile``).
    unit_prefix:
        Prefix for systemd unit names and managed files (e.g. ``restic-profile-``).
    profile_names:
        Optional restriction - when given, only profiles whose names appear
        in this list are included in the plan.  Defaults to all profiles.
    hooks_dir:
        Optional directory where managed hook scripts and templates are placed.
        Defaults to ``<config_dir>/hooks.d``.
    notify_configs:
        Optional ``restic_profile_notify_configs`` dict used to populate
        ``plan["config"]["notify"]`` for referenced notify channels.
    global_settings:
        Optional global settings mapping (``restic_binary``, ``no_cache``,
        ``retry_lock``, ``unlock``) used to populate ``plan["config"]["global"]``.

    Returns
    -------
    dict with keys:
        ``service_units``, ``exclude_files``, ``env_files``, ``hook_files``,
        ``profile_hook_paths``, ``referenced_repositories``,
        ``referenced_notify_refs``, ``expected_unit_names``,
        ``expected_exclude_paths``, ``expected_env_paths``,
        ``expected_hook_paths``, and ``config``.
    """
    profiles_map = _require_mapping(profiles, "profiles")
    repositories_map = _require_mapping(repositories, "repositories")
    notify_map = _require_mapping(notify_configs, "notify_configs") if notify_configs is not None else None
    global_map = _require_mapping(global_settings, "global_settings") if global_settings is not None else {}
    effective_hooks_dir = hooks_dir if hooks_dir is not None else _join(config_dir, _HOOKS_DIRNAME)

    plan: dict[str, Any] = {
        "service_units": [],
        "exclude_files": [],
        "env_files": [],
        "hook_files": [],
        "profile_hook_paths": {},
        "referenced_repositories": [],
        "referenced_notify_refs": [],
        "expected_unit_names": [],
        "expected_exclude_paths": [],
        "expected_env_paths": [],
        "expected_hook_paths": [],
        "config": {},
    }

    seen_refs: set[str] = set()
    seen_notify_refs: set[str] = set()
    config_profiles: dict[str, dict[str, Any]] = {}

    for pname, profile in profiles_map.items():
        if profile_names is not None and pname not in profile_names:
            continue
        profile_map = _require_mapping(profile, f"profiles.{pname}")
        if not _truthy(profile_map.get("enabled"), default=True):
            continue

        # --- service unit descriptor ---
        timer_enabled = _truthy(profile_map.get("timer_enabled"), default=True)
        on_calendar = _clean_str(profile_map.get("on_calendar"))
        has_timer = timer_enabled and on_calendar != ""
        unit_name = f"{unit_prefix}{pname}"

        plan["service_units"].append(
            {
                "profile_name": pname,
                "profile": profile,
                "unit_name": unit_name,
                "timer_enabled": timer_enabled,
                "has_timer": has_timer,
            }
        )
        plan["expected_unit_names"].append(unit_name)

        # --- exclude file (only when backup.exclude_file_content is non-empty) ---
        exclude_path: str | None = None
        backup = profile_map.get("backup")
        if isinstance(backup, Mapping):
            content = backup.get("exclude_file_content", "")
            if isinstance(content, str) and content:
                exclude_path = _join(config_dir, f"{unit_prefix}{pname}.exclude")
                plan["exclude_files"].append(
                    {
                        "profile_name": pname,
                        "profile": profile,
                        "path": exclude_path,
                    }
                )
                plan["expected_exclude_paths"].append(exclude_path)

        # --- env file (one per unique repository_ref) ---
        ref = _clean_str(profile_map.get("repository_ref"))
        if ref:
            if ref not in repositories_map:
                raise AnsibleFilterError(f"Profile '{pname}' references unknown repository '{ref}'.")
            if ref not in seen_refs:
                seen_refs.add(ref)
                plan["referenced_repositories"].append(ref)
                env_path = _join(config_dir, f"{unit_prefix}{ref}.env")
                plan["env_files"].append(
                    {
                        "key": ref,
                        "value": repositories_map[ref],
                        "path": env_path,
                    }
                )
                plan["expected_env_paths"].append(env_path)

        # --- referenced notify channel ---
        notify_ref = _clean_str(profile_map.get("notify_ref"))
        if notify_ref and notify_ref not in seen_notify_refs:
            seen_notify_refs.add(notify_ref)
            plan["referenced_notify_refs"].append(notify_ref)

        # --- managed hook scripts & templates ---
        profile_phases: dict[str, list[str]] = {}
        hooks = profile_map.get("hooks")
        if isinstance(hooks, Mapping):
            for phase in _HOOK_PHASES:
                scripts = hooks.get(f"{phase}_scripts") or []
                templates = hooks.get(f"{phase}_templates") or []
                phase_dests: list[str] = []
                seq = 0
                for src in scripts:
                    seq += 1
                    ext = _hook_extension(str(src), strip_j2=False)
                    dest = _join(effective_hooks_dir, f"{unit_prefix}{pname}.{phase}-{seq:02d}{ext}")
                    plan["hook_files"].append(
                        {
                            "profile_name": pname,
                            "phase": phase,
                            "kind": "script",
                            "src": str(src),
                            "dest": dest,
                            "index": seq,
                        }
                    )
                    plan["expected_hook_paths"].append(dest)
                    phase_dests.append(dest)
                for src in templates:
                    seq += 1
                    ext = _hook_extension(str(src), strip_j2=True)
                    dest = _join(effective_hooks_dir, f"{unit_prefix}{pname}.{phase}-{seq:02d}{ext}")
                    plan["hook_files"].append(
                        {
                            "profile_name": pname,
                            "phase": phase,
                            "kind": "template",
                            "src": str(src),
                            "dest": dest,
                            "index": seq,
                        }
                    )
                    plan["expected_hook_paths"].append(dest)
                    phase_dests.append(dest)
                if phase_dests:
                    profile_phases[phase] = phase_dests
            if profile_phases:
                plan["profile_hook_paths"][pname] = profile_phases

        config_profiles[str(pname)] = _build_profile_config(
            str(pname),
            profile_map,
            ref=ref,
            notify_ref=notify_ref,
            exclude_path=exclude_path,
            managed_hooks=profile_phases,
        )

    config_global: dict[str, Any] = {
        "restic_binary": _plain_str(global_map.get("restic_binary")),
        "no_cache": _truthy(global_map.get("no_cache"), default=False),
        "retry_lock": _plain_str(global_map.get("retry_lock")),
        "unlock": _truthy(global_map.get("unlock"), default=False),
    }

    config_repositories: dict[str, dict[str, Any]] = {
        str(rname): _build_repository_config(str(rname), repositories_map[rname])
        for rname in plan["referenced_repositories"]
    }

    config_notify: dict[str, dict[str, Any]] = {}
    if notify_map is not None:
        for nname in plan["referenced_notify_refs"]:
            if nname not in notify_map:
                raise AnsibleFilterError(f"Referenced notify config '{nname}' not found in notify_configs.")
            config_notify[str(nname)] = _build_notify_config(str(nname), notify_map[nname])

    config_payload: dict[str, Any] = {
        "global": config_global,
        "repositories": config_repositories,
    }
    if config_notify:
        config_payload["notify"] = config_notify
    config_payload["profiles"] = config_profiles
    plan["config"] = config_payload

    return plan


# ---------------------------------------------------------------------------
# Deployment targets - group profiles by (scope, user) and compute paths
# ---------------------------------------------------------------------------

_SYSTEM_CONFIG_DIR = "/etc/restic-profile"
_SYSTEM_STATE_DIR = "/var/lib/restic-profile"
_SYSTEM_UNIT_DIR = "/etc/systemd/system"
_SYSTEM_INSTALL_TARGET = "multi-user.target"
_USER_INSTALL_TARGET = "default.target"
_CONFIG_FILENAME = "restic-profile.yaml"
_HOOKS_DIRNAME = "hooks.d"
_USER_CONFIG_SUBDIR = ".config/restic-profile"
_USER_STATE_SUBDIR = ".local/share/restic-profile"
_USER_UNIT_SUBDIR = ".config/systemd/user"


def _build_target(
    scope: str,
    user: str,
    profile_names: list[str],
    home: str,
    uid: int | str,
) -> dict[str, Any]:
    """Construct a deployment-target descriptor with all filesystem paths.

    Centralising this eliminates the duplicated dict literal that would
    otherwise appear in both the target-computation and orphan-fallback paths.
    """
    is_user = scope == "user"
    if is_user:
        config_dir = _join(home, _USER_CONFIG_SUBDIR)
        state_dir = _join(home, _USER_STATE_SUBDIR)
        unit_dir = _join(home, _USER_UNIT_SUBDIR)
        install_target = _USER_INSTALL_TARGET
        file_owner = user
        file_group = user
        file_mode_secret = "0600"
    else:
        config_dir = _SYSTEM_CONFIG_DIR
        state_dir = _SYSTEM_STATE_DIR
        unit_dir = _SYSTEM_UNIT_DIR
        install_target = _SYSTEM_INSTALL_TARGET
        file_owner = "root"
        file_group = "root"
        file_mode_secret = "0640"

    return {
        "key": f"{scope}:{user}",
        "scope": scope,
        "user": user,
        "profile_names": profile_names,
        "is_user_scope": is_user,
        "home": home,
        "uid": uid,
        "file_owner": file_owner,
        "file_group": file_group,
        "file_mode_secret": file_mode_secret,
        "config_dir": config_dir,
        "config_file": _join(config_dir, _CONFIG_FILENAME),
        "hooks_dir": _join(config_dir, _HOOKS_DIRNAME),
        "state_dir": state_dir,
        "unit_dir": unit_dir,
        "install_target": install_target,
        "scope_param": scope,
    }


def _group_profiles_by_target(
    profiles: dict[str, Any],
) -> list[dict[str, Any]]:
    """Group enabled profiles into raw ``{scope, user, profile_names}`` buckets.

    User-scope profiles must set ``systemd_user`` explicitly; a missing or
    empty value raises ``AnsibleFilterError``.
    """
    profiles_map = _require_mapping(profiles, "profiles")
    buckets: dict[str, dict[str, Any]] = {}
    for pname, profile in profiles_map.items():
        profile_map = _require_mapping(profile, f"profiles.{pname}")
        if not _truthy(profile_map.get("enabled"), default=True):
            continue
        scope = _clean_str(profile_map.get("systemd_scope"), default="system") or "system"
        if scope not in _VALID_SCOPES:
            raise AnsibleFilterError(
                f"Profile '{pname}' has invalid systemd_scope '{scope}' (expected 'system' or 'user')."
            )
        if scope == "user":
            user = _clean_str(profile_map.get("systemd_user"))
            if not user:
                raise AnsibleFilterError(f"Profile '{pname}' has systemd_scope='user' but does not set systemd_user.")
        else:
            user = "root"
        key = f"{scope}:{user}"
        bucket: dict[str, Any] | None = buckets.get(key)
        if bucket is None:
            bucket = {"scope": scope, "user": user, "profile_names": []}
            buckets[key] = bucket
        bucket["profile_names"].append(pname)
    return list(buckets.values())


def user_scope_users(profiles: dict[str, Any]) -> list[str]:
    """Return unique user-scope usernames that need ``getent passwd`` lookups.

    Preserves first-seen order so the getent loop is deterministic.
    """
    seen: set[str] = set()
    users: list[str] = []
    for raw in _group_profiles_by_target(profiles):
        if raw["scope"] == "user" and raw["user"] not in seen:
            seen.add(raw["user"])
            users.append(raw["user"])
    return users


def deployment_targets(
    profiles: dict[str, Any],
    user_passwd: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Group enabled profiles into deployment targets with full path metadata.

    Each target is a ``(scope, user)`` pair.  System-scope profiles all go to
    the ``system:root`` target.  User-scope profiles go to ``user:<username>``
    and must set ``systemd_user`` explicitly.

    Parameters
    ----------
    profiles:
        The ``restic_profile_profiles`` dict.
    user_passwd:
        ``getent passwd`` result (``ansible_facts['getent_passwd']``).
        Used to resolve ``home`` and ``uid`` for user-scope targets.
        A missing or malformed entry raises ``AnsibleFilterError``.
    """
    passwd = _require_mapping(user_passwd, "user_passwd") if user_passwd is not None else {}
    targets: list[dict[str, Any]] = []
    for raw in _group_profiles_by_target(profiles):
        scope = raw["scope"]
        user = raw["user"]
        if scope == "user":
            entry = passwd.get(user)
            if entry is None:
                raise AnsibleFilterError(
                    f"Target user '{user}' (required by profiles: {', '.join(raw['profile_names'])})"
                    " not found on this host."
                )
            if not isinstance(entry, (list, tuple)) or len(entry) <= 4:
                raise AnsibleFilterError(f"Malformed getent passwd entry for user '{user}': {entry!r}")
            home = _clean_str(entry[4])
            if not home or not posixpath.isabs(home):
                raise AnsibleFilterError(f"Target user '{user}' has invalid home directory {entry[4]!r}.")
            try:
                uid: int | str = int(entry[1])
            except (TypeError, ValueError) as exc:
                raise AnsibleFilterError(f"Target user '{user}' has non-numeric UID {entry[1]!r}.") from exc
        else:
            home = ""
            uid = ""
        targets.append(
            _build_target(
                scope=scope,
                user=user,
                profile_names=raw["profile_names"],
                home=home,
                uid=uid,
            )
        )
    return targets


def orphan_targets(
    current_targets: list[dict[str, Any]],
    registered_targets: list[dict[str, Any]],
    system_leftover_count: int,
) -> list[dict[str, Any]]:
    """Compute deployment targets that should be torn down.

    A registered target is orphaned when its key is no longer among
    *current_targets*.  When leftover system-scope unit files are detected
    on disk (``system_leftover_count > 0``) and ``system:root`` is not a
    current target, a synthetic ``system:root`` fallback is appended so
    those stray units get cleaned up.  Duplicate keys are de-duplicated.
    """
    current_keys = {t["key"] for t in current_targets}
    candidates: list[dict[str, Any]] = list(registered_targets or [])
    if system_leftover_count > 0 and "system:root" not in current_keys:
        candidates.append(
            _build_target(
                scope="system",
                user="root",
                profile_names=[],
                home="",
                uid="",
            )
        )

    seen: set[str] = set()
    orphans: list[dict[str, Any]] = []
    for target in candidates:
        key = target["key"]
        if key in current_keys or key in seen:
            continue
        seen.add(key)
        orphans.append(target)
    return orphans


class FilterModule:
    """Ansible filter plugin."""

    def filters(self) -> dict[str, Any]:
        return {
            "deployment_plan": deployment_plan,
            "deployment_targets": deployment_targets,
            "orphan_targets": orphan_targets,
            "user_scope_users": user_scope_users,
        }
