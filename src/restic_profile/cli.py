# PYTHON_ARGCOMPLETE_OK
from __future__ import annotations

import argparse
import logging
import os
import sys
import tomllib
from pathlib import Path

import argcomplete
from chaos_utils.logging import setup_logger
from pydantic import ValidationError

from .config import Profile, ResticProfileConfig, load_config
from .runner import WorkflowError, run_profile, run_unlock

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = Path("/etc/restic-profile/restic-profile.toml")


def _resolve_config_path() -> Path:
    """Return the default config path using XDG search-path precedence.

    1. ``RESTIC_PROFILE_CONFIG`` env var (explicit override, no existence check).
    2. ``$XDG_CONFIG_HOME/restic-profile/restic-profile.toml`` (falls back
       to ``~/.config`` when ``XDG_CONFIG_HOME`` is unset, empty, or relative;
       only used when the file exists).
    3. ``/etc/restic-profile/restic-profile.toml`` (always the final fallback).
    """
    env_config = os.environ.get("RESTIC_PROFILE_CONFIG")
    if env_config:
        return Path(env_config)

    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config_home and Path(xdg_config_home).is_absolute():
        xdg_base = Path(xdg_config_home)
    else:
        xdg_base = Path.home() / ".config"

    user_config = xdg_base / "restic-profile" / "restic-profile.toml"
    if user_config.is_file():
        return user_config

    return DEFAULT_CONFIG


def _load_config_or_exit(config_path: Path) -> ResticProfileConfig:
    """Return the parsed config or exit with a logged error."""
    try:
        return load_config(config_path)
    except (OSError, tomllib.TOMLDecodeError, ValidationError, ValueError) as exc:
        logger.error("%s", exc)
        sys.exit(1)


def _resolve_profile_or_exit(config_path: Path, profile_name: str) -> Profile:
    """Return the named profile from *config_path* or exit with a logged error."""
    cfg = _load_config_or_exit(config_path)

    if profile_name not in cfg.profiles:
        logger.error("Profile %r not found in config %s", profile_name, config_path)
        sys.exit(1)

    return cfg.profiles[profile_name]


def _profile_type(profile: Profile) -> str:
    """Return a user-facing type label for *profile*."""
    sub_types = []
    if profile.backup:
        sub_types.append("backup")
    if profile.retention:
        sub_types.append("retention")
    return "+".join(sub_types)


def _cmd_run(
    config_path: Path,
    profile_name: str,
    *,
    is_dry_run: bool = False,
    force_notify: bool = False,
) -> None:
    """Run the configured workflow for a named profile."""
    profile = _resolve_profile_or_exit(config_path, profile_name)
    logger.info("Running configured workflow for profile: %s", profile_name)

    try:
        run_profile(profile, dry_run=is_dry_run, force_notify=force_notify)
    except (ValueError, WorkflowError) as exc:
        logger.error("%s", exc)
        sys.exit(1)


def _cmd_unlock(config_path: Path, profile_name: str, *, is_dry_run: bool = False) -> None:
    """Run restic unlock on the named profile's repository."""
    profile = _resolve_profile_or_exit(config_path, profile_name)
    logger.info("Unlocking repository for profile: %s", profile_name)

    try:
        run_unlock(profile, dry_run=is_dry_run)
    except (ValueError, WorkflowError) as exc:
        logger.error("%s", exc)
        sys.exit(1)


def _cmd_check(config_path: Path) -> None:
    """Validate the TOML config file and print any errors."""
    _load_config_or_exit(config_path)

    print("Config is valid.")


def _cmd_list(config_path: Path) -> None:
    """List all profiles with key settings."""
    cfg = _load_config_or_exit(config_path)

    if not cfg.profiles:
        print("No profiles configured.")
        return

    for name, profile in cfg.profiles.items():
        repo_url = profile.resolved_repository.repository if profile.resolved_repository else "N/A"
        schedule = profile.on_calendar or "manual"
        print(f"{name}  type={_profile_type(profile)}  schedule={schedule}  repository={repo_url}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="restic-profile",
        description="Run configured restic profile workflows.",
    )

    parser.add_argument(
        "profile_name",
        nargs="?",
        help="Profile name from config to execute",
    )
    action_group = parser.add_mutually_exclusive_group()
    action_group.add_argument(
        "-l",
        "--list",
        action="store_true",
        default=False,
        help="List all configured profiles",
    )
    action_group.add_argument(
        "-C",
        "--check",
        action="store_true",
        default=False,
        help="Validate the TOML config file and exit",
    )
    action_group.add_argument(
        "-U",
        "--unlock",
        action="store_true",
        default=False,
        help="Remove stale restic locks for the named profile",
    )
    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        default=None,
        metavar="PATH",
        help="Path to TOML config file (searches $XDG_CONFIG_HOME then /etc/restic-profile if not set)",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        nargs="?",
        const="all",
        default=None,
        choices=["all", "notify"],
        help="Dry-run mode: 'all' logs actions without executing (no-op), "
        "'notify' dry-runs everything but sends the success notification for "
        "real. When -n is used without a value, defaults to 'all'.",
    )

    return parser


def main(argv: list[str] | None = None) -> None:
    """CLI entry point for restic-profile."""
    setup_logger("restic_profile")
    parser = _build_parser()
    argcomplete.autocomplete(parser)
    args = parser.parse_args(argv)

    config_path: Path = args.config if args.config is not None else _resolve_config_path()

    if args.profile_name and (args.list or args.check):
        parser.error("profile name cannot be combined with --list or --check")

    if args.list:
        _cmd_list(config_path)
        return

    if args.check:
        _cmd_check(config_path)
        return

    if args.unlock:
        if not args.profile_name:
            parser.error("--unlock requires a profile name")
        _cmd_unlock(config_path, args.profile_name, is_dry_run=args.dry_run is not None)
        return

    if not args.profile_name:
        parser.error("provide a profile name or one of --list/--check")

    if args.dry_run == "notify":
        _cmd_run(config_path, args.profile_name, is_dry_run=True, force_notify=True)
    else:
        _cmd_run(config_path, args.profile_name, is_dry_run=args.dry_run == "all")
