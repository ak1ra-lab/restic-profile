from __future__ import annotations

import json
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    model_validator,
)

CONFIG_FILENAMES: tuple[str, ...] = (
    "restic-profile.yaml",
    "restic-profile.yml",
    "restic-profile.toml",
    "restic-profile.json",
)
SUPPORTED_CONFIG_EXTENSIONS: tuple[str, ...] = (".toml", ".yaml", ".yml", ".json")


class _StrictModel(BaseModel):
    """Base model that rejects unknown keys instead of silently ignoring typos."""

    model_config = ConfigDict(extra="forbid")


class GlobalConfig(_StrictModel):
    """Global defaults applied to every profile unless overridden."""

    restic_binary: str = ""
    no_cache: bool = False
    retry_lock: str = ""
    unlock: bool = False


class HooksConfig(_StrictModel):
    """Per-profile hook commands executed around the backup lifecycle.

    Each hook field is a list of shell command strings (or multi-line scripts).
    Commands are executed via *shell* so pipelines and shell builtins work as
    expected.  If a command in *prevalidate* or *before* exits non-zero, the
    backup and *after* hooks are skipped and only the *failure* hooks run.
    Failures in *after* or *success* are logged but do not change the workflow
    result.

    Lifecycle order::

        prevalidate → (check location) → before → backup → after → success|failure

    If *prevalidate* or *before* fails the backup and *after* hooks are
    skipped; only the *failure* hooks run.
    """

    shell: str = "/bin/sh"
    prevalidate: list[str] = Field(default_factory=list)
    before: list[str] = Field(default_factory=list)
    after: list[str] = Field(default_factory=list)
    failure: list[str] = Field(default_factory=list)
    success: list[str] = Field(default_factory=list)


class NotifierConfig(_StrictModel):
    """Notification channel configuration backed by Apprise URLs."""

    urls: list[str] = Field(
        min_length=1,
        description="One or more Apprise notification URLs.",
    )
    env: dict[str, str] = Field(
        default_factory=dict,
        description="Environment variables injected before sending (e.g. HTTPS_PROXY).",
    )
    top_files_limit: int = Field(
        default=3,
        ge=0,
        description="Max largest files and diff-changed files in success notification.",
    )

    @model_validator(mode="after")
    def _validate_urls(self) -> NotifierConfig:
        cleaned: list[str] = []
        for url in self.urls:
            stripped = url.strip()
            if not stripped:
                raise ValueError("Notifier URL entries must not be empty")
            cleaned.append(stripped)
        self.urls = cleaned
        return self


class Repository(_StrictModel):
    """A single restic repository definition and credentials."""

    name: str = ""
    repository: str = Field(min_length=1)
    password: str = Field(min_length=1)

    # REST backend auth
    rest_username: str = ""
    rest_password: str = ""
    cacert: str = ""

    # S3-compatible backend credentials
    aws_default_region: str = ""
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""

    # Google Cloud Storage credentials
    google_project_id: str = ""
    google_application_credentials: str = ""
    google_access_token: str = ""

    env: dict[str, str] = Field(default_factory=dict)


class BackupConfig(_StrictModel):
    """Configurations specific to backing up data sources."""

    sources: list[str] = Field(default_factory=list)
    exclude_patterns: list[str] = Field(default_factory=list)
    exclude_file: str = ""
    one_file_system: bool = False


class RetentionConfig(_StrictModel):
    """Configurations specific to snapshot retention (forget & prune)."""

    keep_last: int = Field(default=0, ge=0)
    keep_hourly: int = Field(default=0, ge=0)
    keep_daily: int = Field(default=0, ge=0)
    keep_weekly: int = Field(default=0, ge=0)
    keep_monthly: int = Field(default=0, ge=0)
    keep_yearly: int = Field(default=0, ge=0)
    prune: bool = False
    forget_current_host: bool = True

    @property
    def has_policy(self) -> bool:
        """True when at least one keep_* retention setting is active (nonzero)."""
        return any(
            v > 0
            for v in [
                self.keep_last,
                self.keep_hourly,
                self.keep_daily,
                self.keep_weekly,
                self.keep_monthly,
                self.keep_yearly,
            ]
        )

    @property
    def has_action(self) -> bool:
        """True when the retention block has any actionable setting."""
        return self.has_policy or self.prune


class Profile(_StrictModel):
    """A single restic-profile configuration entry."""

    name: str = ""
    repository_ref: str = ""
    notify_ref: str = ""

    tag: str = ""  # snapshot tag; defaults to profile name
    on_calendar: str = ""
    randomized_delay_sec: str = ""

    # Runtime
    restic_binary: str = ""
    no_cache: bool = False
    retry_lock: str = ""
    unlock: bool = False

    # Runtime env & hooks
    env: dict[str, str] = Field(default_factory=dict)
    hooks: HooksConfig = Field(default_factory=HooksConfig)

    # Sub-task blocks
    backup: BackupConfig | None = None
    retention: RetentionConfig | None = None

    # Transient runtime resolved state
    resolved_repository: Repository | None = None
    resolved_notifier: NotifierConfig | None = None

    @model_validator(mode="after")
    def _validate_and_set_defaults(self) -> Profile:
        if not self.tag:
            self.tag = self.name
        if not self.backup and not self.retention:
            raise ValueError(f"Profile {self.name!r}: must configure at least one of 'backup' or 'retention'")
        if self.backup and not self.backup.sources:
            raise ValueError(f"Profile {self.name!r}: backup section configured but 'sources' list is empty")
        if self.retention and not self.retention.has_action:
            raise ValueError(
                f"Profile {self.name!r}: retention section configured but has no action "
                "(configure keep_* and/or set prune=true)"
            )
        return self

    @property
    def is_backup(self) -> bool:
        """True when the profile has a backup block configured."""
        return self.backup is not None

    @property
    def is_retention_only(self) -> bool:
        """True when the profile only has a retention block configured."""
        return self.backup is None and self.retention is not None

    @property
    def runs_retention(self) -> bool:
        """True when the profile executes a retention step."""
        return self.retention is not None


class ResticProfileConfig(_StrictModel):
    """Top-level restic-profile configuration."""

    repositories: dict[str, Repository] = Field(default_factory=dict)
    profiles: dict[str, Profile] = Field(default_factory=dict)
    notify: dict[str, NotifierConfig] = Field(default_factory=dict)


_KNOWN_TOP_LEVEL_SECTIONS = frozenset({"global", "repositories", "notify", "profiles"})
_TRANSIENT_PROFILE_FIELDS = frozenset({"resolved_repository", "resolved_notifier"})
_TABLE_ADAPTER: TypeAdapter[dict[str, dict[str, Any]]] = TypeAdapter(dict[str, dict[str, Any]])
_NOTIFY_ADAPTER: TypeAdapter[dict[str, NotifierConfig]] = TypeAdapter(dict[str, NotifierConfig])


def _parse_config_file(path: Path) -> dict[str, Any]:
    """Read and parse a TOML, YAML, or JSON config file into a top-level mapping."""
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".toml":
        with path.open("rb") as fh:
            raw: Any = tomllib.load(fh)
    elif suffix in {".yaml", ".yml"}:
        with path.open("r", encoding="utf-8") as fh:
            try:
                raw = yaml.safe_load(fh)
            except yaml.YAMLError as exc:
                raise ValueError(f"Invalid YAML in {path}: {exc}") from exc
        if raw is None:
            raw = {}
    elif suffix == ".json":
        with path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
    else:
        ext_label = path.suffix or "<no extension>"
        supported = ", ".join(SUPPORTED_CONFIG_EXTENSIONS)
        raise ValueError(f"Unsupported config file format {ext_label!r} for {path} (expected one of: {supported})")

    if not isinstance(raw, Mapping):
        raise ValueError(f"Config root in {path} must be a mapping, got {type(raw).__name__}")  # noqa: TRY004
    if not all(isinstance(k, str) for k in raw):
        raise ValueError(f"Top-level config keys in {path} must be strings")

    return dict(raw)


def load_config(path: Path) -> ResticProfileConfig:
    """Load and parse the TOML, YAML, or JSON config at *path*.

    Raises
    ------
    FileNotFoundError
        When *path* does not exist.
    pydantic.ValidationError
        When the config content fails schema validation.
    ValueError
        When the config syntax/format is invalid or a reference between
        profiles, repositories, or notifiers is broken.
    """
    data = _parse_config_file(path)

    unknown_sections = set(data) - _KNOWN_TOP_LEVEL_SECTIONS
    if unknown_sections:
        names = ", ".join(sorted(unknown_sections))
        raise ValueError(f"Unknown top-level config section(s): {names}")

    global_config = GlobalConfig.model_validate(data.get("global", {}))
    repositories_raw = _TABLE_ADAPTER.validate_python(data.get("repositories", {}))
    profiles_raw = _TABLE_ADAPTER.validate_python(data.get("profiles", {}))
    notify_data = _NOTIFY_ADAPTER.validate_python(data.get("notify", {}))

    # Parse repositories
    repositories_data: dict[str, Repository] = {}
    for rname, rdata in repositories_raw.items():
        entry = dict(rdata)
        if "name" in entry and entry["name"] != rname:
            raise ValueError(f"Repository {rname!r}: 'name' field ({entry['name']!r}) must match section key")
        entry["name"] = rname
        repositories_data[rname] = Repository.model_validate(entry)

    # Parse profiles
    profiles_data: dict[str, Profile] = {}
    for pname, pdata in profiles_raw.items():
        entry = dict(pdata)
        forbidden_fields = _TRANSIENT_PROFILE_FIELDS.intersection(entry)
        if forbidden_fields:
            names = ", ".join(sorted(forbidden_fields))
            raise ValueError(f"Profile {pname!r}: runtime-only field(s) cannot be set in config: {names}")
        if "name" in entry and entry["name"] != pname:
            raise ValueError(f"Profile {pname!r}: 'name' field ({entry['name']!r}) must match section key")
        entry["name"] = pname
        if "restic_binary" not in entry:
            entry["restic_binary"] = global_config.restic_binary
        if "no_cache" not in entry:
            entry["no_cache"] = global_config.no_cache
        if entry.get("retry_lock", "") == "":
            entry["retry_lock"] = global_config.retry_lock
        if "unlock" not in entry:
            entry["unlock"] = global_config.unlock

        profile = Profile.model_validate(entry)

        # Resolve repository reference
        if not profile.repository_ref:
            raise ValueError(f"Profile {profile.name!r}: repository_ref is required")
        if profile.repository_ref not in repositories_data:
            raise ValueError(f"Profile {profile.name!r}: referenced repository {profile.repository_ref!r} not found")

        profile.resolved_repository = repositories_data[profile.repository_ref]

        # Resolve notify reference
        if profile.notify_ref:
            if profile.notify_ref not in notify_data:
                raise ValueError(f"Profile {profile.name!r}: referenced notifier {profile.notify_ref!r} not found")
            profile.resolved_notifier = notify_data[profile.notify_ref]

        profiles_data[pname] = profile

    return ResticProfileConfig(
        repositories=repositories_data,
        profiles=profiles_data,
        notify=notify_data,
    )
