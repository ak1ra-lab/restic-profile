from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
from collections import deque
from contextlib import contextmanager
from datetime import datetime
from html import escape
from typing import TYPE_CHECKING, TypedDict

import apprise

from .config import NotifierConfig

if TYPE_CHECKING:
    from .config import Profile

logger = logging.getLogger(__name__)


class ResticSnapshotSummary(TypedDict, total=False):
    data_added: int
    backup_start: str
    backup_end: str


class ResticSnapshot(TypedDict, total=False):
    id: str
    short_id: str
    time: str
    tags: list[str]
    paths: list[str]
    parent: str
    summary: ResticSnapshotSummary


class ResticFileNode(TypedDict, total=False):
    type: str
    name: str
    size: int


class ResticDiffAddedRemoved(TypedDict, total=False):
    files: int
    dirs: int
    bytes: int


class ResticDiffStatistics(TypedDict, total=False):
    changed_files: int
    added: ResticDiffAddedRemoved
    removed: ResticDiffAddedRemoved


class ResticDiffChange(TypedDict, total=False):
    message_type: str
    modifier: str
    path: str


class ResticDiffResult(TypedDict, total=False):
    changes: list[ResticDiffChange]
    statistics: ResticDiffStatistics


class ResticRepoStats(TypedDict, total=False):
    snapshots_count: int
    total_size: int


def _human_bytes(n: float | None) -> str:
    if n is None or n <= 0:
        return "0 B"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} PiB"


def _format_ts(iso_ts: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_ts)
        return dt.strftime("%Y-%m-%d %H:%M:%S %z")
    except (ValueError, TypeError):
        return iso_ts


def _format_duration(start: str, end: str) -> str:
    try:
        s = datetime.fromisoformat(start)
        e = datetime.fromisoformat(end)
        sec = max(0, int((e - s).total_seconds()))
        if sec < 60:
            return f"{sec}s"
        m, s = divmod(sec, 60)
        if m < 60:
            return f"{m}m{s}s"
        h, m = divmod(m, 60)
        return f"{h}h{m}m{s}s"
    except (ValueError, TypeError):
        return ""


@contextmanager
def _inject_notify_env(env_vars: dict[str, str]):
    """Temporarily set environment variables, restoring originals on exit."""
    originals: dict[str, str | None] = {}
    for key, val in env_vars.items():
        originals[key] = os.environ.get(key)
        os.environ[key] = val
    try:
        yield
    finally:
        for key, orig in originals.items():
            if orig is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = orig


def _run_restic_query(
    cmd: list[str],
    *,
    env: dict[str, str],
    description: str,
) -> str | None:
    """Run a read-only restic query command and return stdout on success."""
    try:
        result = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        logger.warning("%s failed to execute: %s", description, exc)
        return None
    if result.returncode != 0:
        logger.warning(
            "%s failed (exit %s): %s",
            description,
            result.returncode,
            (result.stderr or "").rstrip()[:200],
        )
        return None
    return result.stdout


def _query_snapshot(
    *,
    env: dict[str, str],
    restic_executable: str,
    global_args: list[str],
    snapshot_id: str | None = None,
    tag: str | None = None,
    host: str | None = None,
) -> ResticSnapshot | None:
    cmd = [restic_executable, *global_args, "--json", "snapshots"]
    if snapshot_id:
        cmd.append(snapshot_id)
    else:
        if tag:
            cmd.extend(["--tag", tag])
        if host:
            cmd.extend(["--host", host])
        cmd.extend(["--latest", "1"])

    detail = snapshot_id or f"tag={tag} host={host}"
    stdout = _run_restic_query(cmd, env=env, description=f"restic snapshots ({detail})")
    if stdout is None:
        return None
    try:
        snapshots = json.loads(stdout)
    except json.JSONDecodeError:
        logger.warning("Failed to parse restic snapshots JSON")
        return None
    return snapshots[-1] if snapshots else None


def _query_largest_files(
    snapshot_id: str,
    *,
    env: dict[str, str],
    restic_executable: str,
    global_args: list[str],
    limit: int,
) -> list[ResticFileNode]:
    if limit <= 0:
        return []
    stdout = _run_restic_query(
        [
            restic_executable,
            *global_args,
            "--json",
            "ls",
            "--sort",
            "size",
            snapshot_id,
        ],
        env=env,
        description=f"restic ls (snapshot {snapshot_id})",
    )
    if stdout is None:
        return []
    files: deque[ResticFileNode] = deque(maxlen=limit)
    for line in stdout.strip().splitlines():
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("type") == "file":
            files.append(entry)
    return list(reversed(files))


def _query_snapshot_diff(
    parent_id: str,
    snapshot_id: str,
    *,
    env: dict[str, str],
    restic_executable: str,
    global_args: list[str],
) -> ResticDiffResult | None:
    stdout = _run_restic_query(
        [
            restic_executable,
            *global_args,
            "--json",
            "diff",
            parent_id,
            snapshot_id,
        ],
        env=env,
        description=f"restic diff ({parent_id} .. {snapshot_id})",
    )
    if stdout is None:
        return None
    changes: list[ResticDiffChange] = []
    statistics: ResticDiffStatistics = {}
    for line in stdout.strip().splitlines():
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("message_type") == "change":
            changes.append(entry)
        elif entry.get("message_type") == "statistics":
            statistics = entry
    return {"changes": changes, "statistics": statistics}


def _query_repo_stats(
    *,
    env: dict[str, str],
    restic_executable: str,
    global_args: list[str],
) -> ResticRepoStats | None:
    stdout = _run_restic_query(
        [restic_executable, *global_args, "--json", "stats"],
        env=env,
        description="restic stats (repo)",
    )
    if stdout is None:
        return None
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        logger.warning("Failed to parse restic stats JSON for repo")
        return None


def _build_success_facts(
    snapshot: ResticSnapshot,
    largest_files: list[ResticFileNode],
    host: str,
    profile_name: str,
    *,
    diff_data: ResticDiffResult | None = None,
    repo_stats: ResticRepoStats | None = None,
    diff_limit: int | None = None,
) -> dict[str, object]:
    summary = snapshot.get("summary", {})
    facts: dict[str, object] = {
        "host": host,
        "profile": profile_name,
        "short_id": snapshot.get("short_id", "N/A"),
        "time": _format_ts(str(snapshot.get("time", ""))),
        "tags": snapshot.get("tags", []),
        "paths": snapshot.get("paths", []),
        "data_added": _human_bytes(summary.get("data_added")),
        "duration": _format_duration(
            str(summary.get("backup_start", "")),
            str(summary.get("backup_end", "")),
        ),
        "largest_files": [
            (
                f.get("name", "?"),
                _human_bytes(f.get("size", 0)),
            )
            for f in largest_files
        ],
    }

    if diff_data and diff_data.get("statistics"):
        diff_stats = diff_data["statistics"]
        diff_changes = diff_data.get("changes", [])
        if diff_limit is not None:
            diff_changes = diff_changes[:diff_limit] if diff_limit > 0 else []
        added = diff_stats.get("added", {})
        removed = diff_stats.get("removed", {})
        facts["diff_has_parent"] = True
        facts["diff_changed_files"] = diff_stats.get("changed_files", 0)
        facts["diff_added_files"] = added.get("files", 0)
        facts["diff_added_dirs"] = added.get("dirs", 0)
        facts["diff_added_bytes"] = _human_bytes(added.get("bytes"))
        facts["diff_removed_files"] = removed.get("files", 0)
        facts["diff_removed_dirs"] = removed.get("dirs", 0)
        facts["diff_removed_bytes"] = _human_bytes(removed.get("bytes"))
        facts["diff_changes"] = [(c.get("modifier", "?"), c.get("path", "?")) for c in diff_changes]
    else:
        facts["diff_has_parent"] = False

    if repo_stats:
        facts["repo_snapshots_count"] = repo_stats.get("snapshots_count", 0)
        facts["repo_total_size"] = _human_bytes(repo_stats.get("total_size"))
    else:
        facts["repo_snapshots_count"] = 0
        facts["repo_total_size"] = "-"

    return facts


def _build_failure_facts(
    error: str,
    host: str,
    profile_name: str,
) -> dict[str, object]:
    return {
        "host": host,
        "profile": profile_name,
        "error": error,
        "time": _format_ts(datetime.now().astimezone().isoformat()),
    }


def _html_section(heading: str, items: list[str]) -> str:
    """Wrap *heading* and list *items* in semantic HTML compatible with Apprise."""
    rendered_items = "".join(f"<li>{item}</li>" for item in items)
    return f"<p><b>{escape(heading)}</b></p><ul>{rendered_items}</ul>"


def _format_success_html(facts: dict[str, object]) -> str:
    """Format backup success *facts* as escaped semantic HTML for Apprise."""
    overview_lines = [
        f"Host: <b>{escape(str(facts.get('host', '')))}</b>",
        f"Snapshot: <b>{escape(str(facts.get('short_id', 'N/A')))}</b> @ {escape(str(facts.get('time', '')))}",
        f"Profile: <b>{escape(str(facts.get('profile', '')))}</b>",
    ]
    tags = facts.get("tags")
    if isinstance(tags, list) and tags:
        joined_tags = ", ".join(str(t) for t in tags)
        overview_lines.append(f"Tags: {escape(joined_tags)}")
    paths = facts.get("paths")
    if isinstance(paths, list) and paths:
        joined_paths = ", ".join(str(p) for p in paths)
        overview_lines.append(f"Paths: {escape(joined_paths)}")

    stats_lines = [
        f"Data Added: <b>{escape(str(facts.get('data_added', '0 B')))}</b>",
    ]
    duration = str(facts.get("duration", ""))
    if duration:
        stats_lines.append(f"Duration: {escape(duration)}")

    sections = [
        _html_section("restic backup success", overview_lines),
        _html_section("statistics", stats_lines),
    ]

    if facts.get("diff_has_parent"):
        diff_lines = [
            (
                f"+{facts.get('diff_added_files', 0)} files, "
                f"+{facts.get('diff_added_dirs', 0)} dirs "
                f"({escape(str(facts.get('diff_added_bytes', '0 B')))})"
            ),
            (
                f"-{facts.get('diff_removed_files', 0)} files, "
                f"-{facts.get('diff_removed_dirs', 0)} dirs "
                f"({escape(str(facts.get('diff_removed_bytes', '0 B')))})"
            ),
        ]
        changed_files = facts.get("diff_changed_files")
        if changed_files:
            diff_lines.append(f"{changed_files} changed")
        diff_changes = facts.get("diff_changes")
        if isinstance(diff_changes, list) and diff_changes:
            for item in diff_changes:
                if isinstance(item, tuple) and len(item) == 2:
                    modifier, path = item
                    diff_lines.append(f"[{escape(str(modifier))}] {escape(str(path))}")
        sections.append(_html_section("changes", diff_lines))

    repo_line = f"{facts.get('repo_snapshots_count', 0)} snapshots · {escape(str(facts.get('repo_total_size', '-')))}"
    sections.append(_html_section("repository", [repo_line]))

    largest_files = facts.get("largest_files")
    if isinstance(largest_files, list) and largest_files:
        largest_lines = [
            f"{escape(str(name))} ({escape(str(size))})"
            for item in largest_files
            if isinstance(item, tuple) and len(item) == 2
            for name, size in [item]
        ]
        if largest_lines:
            sections.append(_html_section("largest files", largest_lines))

    return "".join(sections)


def _format_failure_html(facts: dict[str, object]) -> str:
    """Format backup failure *facts* as escaped semantic HTML for Apprise."""
    header = _html_section(
        "restic backup failed",
        [
            f"Host: <b>{escape(str(facts.get('host', '')))}</b>",
            f"Profile: <b>{escape(str(facts.get('profile', '')))}</b>",
            f"Time: {escape(str(facts.get('time', '')))}",
        ],
    )
    error_text = escape(str(facts.get("error", "")))
    return f"{header}<pre>{error_text}</pre>"


def _dispatch_formatted(
    notifier_config: NotifierConfig,
    *,
    title: str,
    html_body: str,
    notify_type: apprise.NotifyType = apprise.NotifyType.INFO,
) -> None:
    if not isinstance(notifier_config, NotifierConfig):
        raise TypeError(f"Unsupported notifier config: {type(notifier_config).__name__}")

    logger.info("Notify report:\n%s", html_body)

    apobj = apprise.Apprise()
    for idx, url in enumerate(notifier_config.urls, start=1):
        if not apobj.add(url):
            raise ValueError(f"Apprise rejected notification URL #{idx}")

    delivered = apobj.notify(
        title=title,
        body=html_body,
        notify_type=notify_type,
        body_format=apprise.NotifyFormat.HTML,
    )
    if not delivered:
        raise RuntimeError("Apprise failed to deliver notification")


def try_notify_success(
    profile: Profile,
    *,
    snapshot_id: str | None,
    env: dict[str, str],
    restic_executable: str,
    global_args: list[str],
) -> None:
    """Send a success notification for *profile*."""
    notifier = profile.resolved_notifier
    if notifier is None:
        return

    try:
        host = socket.gethostname()
        tag = profile.tag

        snap = _query_snapshot(
            snapshot_id=snapshot_id,
            tag=tag,
            host=host,
            env=env,
            restic_executable=restic_executable,
            global_args=global_args,
        )

        if not snap:
            logger.warning(
                "No snapshot data available for success notification (profile %s)",
                profile.name,
            )
            return

        snap_id = snap.get("id", "latest")
        limit = max(notifier.top_files_limit, 0)
        largest_files = _query_largest_files(
            snap_id,
            env=env,
            restic_executable=restic_executable,
            global_args=global_args,
            limit=limit,
        )

        parent_id = snap.get("parent")
        diff_data: ResticDiffResult | None = None
        if parent_id:
            diff_data = _query_snapshot_diff(
                parent_id,
                snap_id,
                env=env,
                restic_executable=restic_executable,
                global_args=global_args,
            )

        repo_stats = _query_repo_stats(
            env=env,
            restic_executable=restic_executable,
            global_args=global_args,
        )

        facts = _build_success_facts(
            snap,
            largest_files,
            host,
            profile.name,
            diff_data=diff_data,
            repo_stats=repo_stats,
            diff_limit=limit,
        )

        html_body = _format_success_html(facts)

        with _inject_notify_env(notifier.env):
            _dispatch_formatted(
                notifier,
                title=f"restic Backup Succeeded - {profile.name}",
                html_body=html_body,
                notify_type=apprise.NotifyType.SUCCESS,
            )
    except Exception:  # notifications are best-effort
        logger.exception("Failed to send success notification for profile %s", profile.name)


def try_notify_failure(profile: Profile, error_msg: str) -> None:
    """Send a failure notification for *profile*."""
    notifier = profile.resolved_notifier
    if notifier is None:
        return

    try:
        host = socket.gethostname()
        facts = _build_failure_facts(error_msg, host, profile.name)
        html_body = _format_failure_html(facts)

        with _inject_notify_env(notifier.env):
            _dispatch_formatted(
                notifier,
                title=f"restic Backup Failed - {profile.name}",
                html_body=html_body,
                notify_type=apprise.NotifyType.FAILURE,
            )
    except Exception:  # do not mask the original failure
        logger.exception("Failed to send failure notification for profile %s", profile.name)
