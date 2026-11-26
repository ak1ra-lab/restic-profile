"""Shared pytest fixtures for restic_profile test suite."""

from __future__ import annotations

from pathlib import Path

import pytest

from restic_profile.config import (
    BackupConfig,
    HooksConfig,
    Profile,
    Repository,
    RetentionConfig,
)

_MINIMAL_CONFIG_TOML = """\
[global]
retry_lock = "10m"

[repositories.r1]
repository = "rest:https://backup.example.com/"
password = "secret"

[repositories.r2]
repository = "rest:https://backup.example.com/server"
password = "secret2"

[profiles.myapp]
repository_ref = "r1"
tag = "myapp"
on_calendar = "hourly"
randomized_delay_sec = "10min"
retry_lock = ""

[profiles.myapp.backup]
sources = ["/home/alice/myapp"]
exclude_patterns = ["*.log", "node_modules/"]

[profiles.myapp.retention]
keep_last = 0
keep_hourly = 6
keep_daily = 7
keep_weekly = 4
keep_monthly = 3
keep_yearly = 0

[profiles.server_prune]
repository_ref = "r2"
on_calendar = "daily"
retry_lock = ""

[profiles.server_prune.retention]
keep_daily = 7
"""


# TOML file fixtures


@pytest.fixture
def config_toml_file(tmp_path: Path) -> Path:
    """Write a minimal valid config to a temporary TOML file and return its Path."""
    path = tmp_path / "restic-profile.toml"
    path.write_text(_MINIMAL_CONFIG_TOML, encoding="utf-8")
    return path


# Profile instance fixtures


@pytest.fixture
def backup_profile(tmp_path: Path) -> Profile:
    """Return a Profile instance configured for backup (has sources)."""
    source_dir = tmp_path / "testdata"
    source_dir.mkdir()

    repo = Repository(
        name="r1",
        repository="rest:https://backup.example.com/",
        password="secret",
    )

    return Profile(
        name="myapp",
        repository_ref="r1",
        tag="myapp",
        retry_lock="10m",
        resolved_repository=repo,
        backup=BackupConfig(
            sources=[str(source_dir)],
        ),
        retention=RetentionConfig(
            keep_last=0,
            keep_hourly=6,
            keep_daily=7,
            keep_weekly=4,
            keep_monthly=3,
            keep_yearly=0,
        ),
    )


@pytest.fixture
def hooks_backup_profile(backup_profile: Profile) -> Profile:
    """Return a backup Profile with all five hook phases populated."""
    backup_profile.hooks = HooksConfig(
        shell="/bin/sh",
        prevalidate=["echo prevalidate"],
        before=["echo before"],
        after=["echo after"],
        success=["echo success"],
        failure=["echo failure"],
    )
    return backup_profile


@pytest.fixture
def prune_profile() -> Profile:
    """Return a Profile instance configured for prune-only (no sources)."""
    repo = Repository(
        name="r2",
        repository="rest:https://backup.example.com/server",
        password="secret2",
    )

    return Profile(
        name="server_prune",
        repository_ref="r2",
        resolved_repository=repo,
        retention=RetentionConfig(
            keep_last=0,
            keep_hourly=0,
            keep_daily=7,
            keep_weekly=4,
            keep_monthly=3,
            keep_yearly=0,
        ),
    )
