"""Tests for restic_profile.notify - notification formatting and dispatch."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from restic_profile.config import (
    BackupConfig,
    DingTalkNotifyConfig,
    Profile,
    Repository,
    TelegramNotifyConfig,
    WechatWorkNotifyConfig,
)
from restic_profile.notify import (
    _build_failure_facts,
    _build_success_facts,
    _dispatch_formatted,
    _format_duration,
    _format_ts,
    _human_bytes,
    _inject_notify_env,
    _query_largest_files,
    _query_repo_stats,
    _query_snapshot,
    _query_snapshot_diff,
    _render_notify_template,
    try_notify_failure,
    try_notify_success,
)


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (None, "0 B"),
        (0, "0 B"),
        (-1, "0 B"),
        (1, "1 B"),
        (1023, "1023 B"),
        (1024, "1.0 KiB"),
        (1536, "1.5 KiB"),
        (1048576, "1.0 MiB"),
        (1073741824, "1.0 GiB"),
    ],
)
def test_human_bytes(n, expected):
    assert _human_bytes(n) == expected


def test_format_ts_valid():
    result = _format_ts("2024-01-15T08:30:45+08:00")
    assert "2024-01-15" in result
    assert "08:30:45" in result


def test_format_ts_invalid():
    assert _format_ts("not-a-timestamp") == "not-a-timestamp"
    assert _format_ts("") == ""


def test_fmt_duration_valid():
    assert (
        _format_duration(
            "2024-01-15T08:30:00+08:00",
            "2024-01-15T08:35:30+08:00",
        )
        == "5m30s"
    )


def test_fmt_duration_hours():
    result = _format_duration(
        "2024-01-15T08:00:00+00:00",
        "2024-01-15T10:05:00+00:00",
    )
    assert result == "2h5m0s"


def test_fmt_duration_invalid():
    assert _format_duration("bad", "also-bad") == ""
    assert _format_duration("", "") == ""


def test_fmt_duration_negative_clamps_to_zero():
    assert (
        _format_duration(
            "2024-01-15T08:35:30+08:00",
            "2024-01-15T08:30:00+08:00",
        )
        == "0s"
    )


def test_inject_notify_env_sets_and_restores(monkeypatch: pytest.MonkeyPatch):
    import os

    monkeypatch.delenv("TEST_NOTIFY_FOO", raising=False)
    with _inject_notify_env({"TEST_NOTIFY_FOO": "bar"}):
        assert os.environ.get("TEST_NOTIFY_FOO") == "bar"
    assert os.environ.get("TEST_NOTIFY_FOO") is None


def test_inject_notify_env_restores_original(monkeypatch: pytest.MonkeyPatch):
    import os

    monkeypatch.setenv("TEST_NOTIFY_ORIG", "original")
    with _inject_notify_env({"TEST_NOTIFY_ORIG": "override"}):
        assert os.environ["TEST_NOTIFY_ORIG"] == "override"
    assert os.environ["TEST_NOTIFY_ORIG"] == "original"


def _make_minimal_snapshot():
    return {
        "id": "abc123def456abc123def456abc123def456abc123def456abc123def456abc",
        "short_id": "abc123de",
        "time": "2024-01-15T08:30:45+08:00",
        "hostname": "test-host",
        "tags": ["myapp", "production"],
        "paths": ["/data", "/backup"],
        "parent": "def456abc789def456abc789def456abc789def456abc789def456abc789",
        "summary": {
            "files_new": 10,
            "files_changed": 5,
            "files_unmodified": 100,
            "dirs_new": 2,
            "dirs_changed": 0,
            "dirs_unmodified": 15,
            "data_added": 1572864,
            "total_files_processed": 115,
            "total_bytes_processed": 2684354560,
            "backup_start": "2024-01-15T08:30:00+08:00",
            "backup_end": "2024-01-15T08:35:30+08:00",
        },
    }


def _make_minimal_largest_files():
    return [
        {"name": "/data/bigfile.bin", "type": "file", "size": 524288000},
        {"name": "/data/medium.db", "type": "file", "size": 104857600},
    ]


def _make_minimal_diff_data():
    return {
        "changes": [
            {"message_type": "change", "path": "/data/new.log", "modifier": "+"},
            {"message_type": "change", "path": "/data/old.tmp", "modifier": "-"},
        ],
        "statistics": {
            "message_type": "statistics",
            "source_snapshot": "def456ab",
            "target_snapshot": "abc123de",
            "changed_files": 0,
            "added": {
                "files": 2,
                "dirs": 1,
                "others": 0,
                "data_blobs": 10,
                "tree_blobs": 2,
                "bytes": 5242880,
            },
            "removed": {
                "files": 1,
                "dirs": 0,
                "others": 0,
                "data_blobs": 5,
                "tree_blobs": 1,
                "bytes": 1048576,
            },
        },
    }


def _make_minimal_repo_stats():
    return {
        "total_size": 12884901888,
        "total_file_count": 2048,
        "snapshots_count": 42,
    }


def test_build_success_facts_has_all_keys():
    snapshot = _make_minimal_snapshot()
    largest_files = _make_minimal_largest_files()
    facts = _build_success_facts(snapshot, largest_files, "test-host", "myapp")

    assert facts["host"] == "test-host"
    assert facts["profile"] == "myapp"
    assert facts["short_id"] == "abc123de"
    assert facts["tags"] == ["myapp", "production"]
    assert facts["paths"] == ["/data", "/backup"]
    assert facts["data_added"] == "1.5 MiB"
    assert facts["duration"] == "5m30s"
    assert len(facts["largest_files"]) == 2
    assert facts["diff_has_parent"] is False
    assert facts["repo_snapshots_count"] == 0
    assert facts["repo_total_size"] == "-"


def test_build_success_facts_with_diff_and_repo():
    snapshot = _make_minimal_snapshot()
    largest_files = _make_minimal_largest_files()
    diff_data = _make_minimal_diff_data()
    repo_stats = _make_minimal_repo_stats()

    facts = _build_success_facts(
        snapshot,
        largest_files,
        "test-host",
        "myapp",
        diff_data=diff_data,
        repo_stats=repo_stats,
    )

    assert facts["diff_has_parent"] is True
    assert facts["diff_changed_files"] == 0
    assert facts["diff_added_files"] == 2
    assert facts["diff_added_dirs"] == 1
    assert facts["diff_added_bytes"] == "5.0 MiB"
    assert facts["diff_removed_files"] == 1
    assert facts["diff_removed_dirs"] == 0
    assert facts["diff_removed_bytes"] == "1.0 MiB"
    assert len(facts["diff_changes"]) == 2
    assert facts["diff_changes"][0] == ("+", "/data/new.log")
    assert facts["diff_changes"][1] == ("-", "/data/old.tmp")
    assert facts["repo_snapshots_count"] == 42
    assert facts["repo_total_size"] == "12.0 GiB"


def test_render_success_template_contains_key_info():
    snapshot = _make_minimal_snapshot()
    largest_files = _make_minimal_largest_files()
    diff_data = _make_minimal_diff_data()
    repo_stats = _make_minimal_repo_stats()
    facts = _build_success_facts(
        snapshot,
        largest_files,
        "test-host",
        "myapp",
        diff_data=diff_data,
        repo_stats=repo_stats,
    )
    text = _render_notify_template("notify_success.md.j2", facts)

    assert "restic backup success" in text
    assert "test-host" in text
    assert "abc123de" in text
    assert "/data" in text
    assert "1.5 MiB" in text
    assert "5m30s" in text
    assert "bigfile.bin" in text
    assert "changes" in text
    assert "+2 files" in text
    assert "-1 files" in text
    assert "/data/new.log" in text
    assert "/data/old.tmp" in text
    assert "repository" in text
    assert "42 snapshots" in text
    assert "12.0 GiB" in text


def test_render_success_template_no_diff():
    snapshot = _make_minimal_snapshot()
    largest_files = _make_minimal_largest_files()
    repo_stats = _make_minimal_repo_stats()
    facts = _build_success_facts(
        snapshot,
        largest_files,
        "test-host",
        "myapp",
        repo_stats=repo_stats,
    )
    text = _render_notify_template("notify_success.md.j2", facts)

    assert "changes" not in text
    assert "repository" in text


def test_render_success_no_largest_files():
    snapshot = _make_minimal_snapshot()
    facts = _build_success_facts(snapshot, [], "test-host", "myapp")
    text = _render_notify_template("notify_success.md.j2", facts)

    assert "largest files" not in text.lower()


def test_build_success_facts_applies_diff_limit():
    snapshot = _make_minimal_snapshot()
    diff_data = _make_minimal_diff_data()

    limited = _build_success_facts(snapshot, [], "test-host", "myapp", diff_data=diff_data, diff_limit=1)
    assert limited["diff_changes"] == [("+", "/data/new.log")]

    zero = _build_success_facts(snapshot, [], "test-host", "myapp", diff_data=diff_data, diff_limit=0)
    assert zero["diff_changes"] == []


def test_render_success_no_tags():
    snapshot = _make_minimal_snapshot()
    snapshot["tags"] = []
    facts = _build_success_facts(snapshot, [], "test-host", "myapp")
    text = _render_notify_template("notify_success.md.j2", facts)

    assert "Tags" not in text


def test_build_failure_facts():
    facts = _build_failure_facts("exit 1\nconnection refused", "test-host", "myapp")

    assert facts["host"] == "test-host"
    assert facts["profile"] == "myapp"
    assert "exit 1" in facts["error"]


def test_render_failure_template():
    facts = _build_failure_facts("exit 1", "test-host", "myapp")
    text = _render_notify_template("notify_failure.md.j2", facts)

    assert "restic backup failed" in text
    assert "test-host" in text
    assert "myapp" in text
    assert "exit 1" in text


def test_dispatch_formatted_dingtalk():
    notifier_config = DingTalkNotifyConfig(access_token="tok", secret="sec")

    with patch("restic_profile.notify.DingTalkBot") as bot_cls:
        _dispatch_formatted(
            notifier_config,
            title="test",
            markdown="**markdown**",
        )
    bot_cls.assert_called_once_with(access_token="tok", secret="sec")
    bot_cls.return_value.send_markdown.assert_called_once_with("test", "**markdown**")


def test_dispatch_formatted_telegram():
    notifier_config = TelegramNotifyConfig(
        token="tok",
        chat_id=12345,
        timeout=10.0,
        send_kwargs={"disable_notification": True},
    )

    with patch("restic_profile.notify.TelegramBot") as bot_cls:
        _dispatch_formatted(
            notifier_config,
            title="test",
            markdown="**md**",
        )
    bot_cls.assert_called_once_with(token="tok", chat_id=12345, timeout=10.0)
    bot_cls.return_value.send_rich_message.assert_called_once_with(
        markdown="**md**",
        disable_notification=True,
    )


def test_dispatch_formatted_wechat():
    notifier_config = WechatWorkNotifyConfig(key="wx-key")

    with patch("restic_profile.notify.WechatWorkBot") as bot_cls:
        _dispatch_formatted(
            notifier_config,
            title="test",
            markdown="**md**",
        )
    bot_cls.assert_called_once_with(key="wx-key")
    bot_cls.return_value.send_markdown_v2.assert_called_once_with("**md**")


def test_dispatch_formatted_unsupported_raises_type_error():
    with pytest.raises(TypeError, match="Unsupported notifier config"):
        _dispatch_formatted(
            MagicMock(),  # type: ignore[arg-type]
            title="test",
            markdown="plain",
        )


def test_query_largest_files_returns_top_n_descending():
    stdout = (
        '{"type":"dir","name":"/data","size":0}\n'
        '{"type":"file","name":"/data/small.txt","size":100}\n'
        '{"type":"file","name":"/data/medium.bin","size":2000}\n'
        '{"type":"file","name":"/data/big.bin","size":9000}\n'
    )
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout=stdout, stderr="")
        result = _query_largest_files(
            "snap1",
            env={},
            restic_executable="restic",
            global_args=[],
            limit=2,
        )

    assert [f["name"] for f in result] == ["/data/big.bin", "/data/medium.bin"]


def test_query_largest_files_zero_limit_skips_subprocess():
    with patch("subprocess.run") as mock_run:
        result = _query_largest_files(
            "snap1",
            env={},
            restic_executable="restic",
            global_args=[],
            limit=0,
        )
    assert result == []
    mock_run.assert_not_called()


def test_query_largest_files_handles_oserror():
    with patch("subprocess.run", side_effect=OSError("restic missing")):
        result = _query_largest_files(
            "snap1",
            env={},
            restic_executable="restic",
            global_args=[],
            limit=3,
        )
    assert result == []


def test_render_notify_template_uses_custom_template_dir(tmp_path: Path):
    custom = tmp_path / "notify_failure.md.j2"
    custom.write_text("CUSTOM {{ profile }}: {{ error }}", encoding="utf-8")
    facts = _build_failure_facts("boom", "host1", "myapp")

    rendered = _render_notify_template("notify_failure.md.j2", facts, template_dir=str(tmp_path))
    assert rendered == "CUSTOM myapp: boom"


def test_query_snapshot_diff_returns_parsed_data():
    stdout = (
        '{"message_type":"change","path":"/a","modifier":"+"}\n'
        '{"message_type":"change","path":"/b","modifier":"-"}\n'
        '{"message_type":"statistics","added":{"files":1,"dirs":0,"bytes":100},"removed":{"files":1,"dirs":0,"bytes":200},"changed_files":0}\n'
    )
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout=stdout, stderr="")
        result = _query_snapshot_diff(
            "parent1",
            "snap1",
            env={},
            restic_executable="restic",
            global_args=[],
        )

    assert len(result["changes"]) == 2
    assert result["changes"][0]["path"] == "/a"
    assert result["changes"][1]["modifier"] == "-"
    assert result["statistics"]["added"]["files"] == 1


def test_query_snapshot_diff_nonzero_return():
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="diff failed")
        result = _query_snapshot_diff(
            "parent1",
            "snap1",
            env={},
            restic_executable="restic",
            global_args=[],
        )

    assert result is None


def test_query_snapshot_by_id_returns_single():
    stdout = json.dumps([_make_minimal_snapshot()])
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout=stdout, stderr="")
        result = _query_snapshot(
            snapshot_id="abc123de",
            env={},
            restic_executable="restic",
            global_args=[],
        )

    assert result["short_id"] == "abc123de"
    assert result["parent"]


def test_query_snapshot_by_tag_host_returns_latest():
    stdout = json.dumps([_make_minimal_snapshot()])
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout=stdout, stderr="")
        result = _query_snapshot(
            tag="myapp",
            host="test-host",
            env={},
            restic_executable="restic",
            global_args=[],
        )

    call_args = mock_run.call_args[0][0]
    assert "--latest" in call_args
    assert "--tag" in call_args
    assert result["short_id"] == "abc123de"


def test_query_snapshot_nonzero_return():
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="query failed")
        result = _query_snapshot(
            snapshot_id="abc",
            env={},
            restic_executable="restic",
            global_args=[],
        )

    assert result is None


def test_query_repo_stats_returns_data():
    stdout = '{"total_size": 1073741824, "snapshots_count": 5}\n'
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout=stdout, stderr="")
        result = _query_repo_stats(
            env={},
            restic_executable="restic",
            global_args=[],
        )

    assert result["total_size"] == 1073741824
    assert result["snapshots_count"] == 5


def test_query_repo_stats_nonzero_return():
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="stats failed")
        result = _query_repo_stats(
            env={},
            restic_executable="restic",
            global_args=[],
        )

    assert result is None


def test_try_notify_success_no_notifier():
    profile = MagicMock()
    profile.resolved_notifier = None

    try_notify_success(
        profile,
        snapshot_id="abc",
        env={},
        restic_executable="restic",
        global_args=[],
    )


def test_try_notify_failure_no_notifier():
    profile = MagicMock()
    profile.resolved_notifier = None

    try_notify_failure(profile, "error")


def test_try_notify_success_end_to_end_respects_top_files_limit():
    repo = Repository(name="r1", repository="rest:https://example.com/", password="secret")
    profile = Profile(
        name="myapp",
        repository_ref="r1",
        resolved_repository=repo,
        resolved_notifier=DingTalkNotifyConfig(access_token="tok", top_files_limit=1),
        backup=BackupConfig(sources=["/data"]),
    )

    with (
        patch("restic_profile.notify.socket.gethostname", return_value="test-host"),
        patch("restic_profile.notify._query_snapshot", return_value=_make_minimal_snapshot()),
        patch("restic_profile.notify._query_largest_files", return_value=_make_minimal_largest_files()[:1]),
        patch("restic_profile.notify._query_snapshot_diff", return_value=_make_minimal_diff_data()),
        patch("restic_profile.notify._query_repo_stats", return_value=_make_minimal_repo_stats()),
        patch("restic_profile.notify.DingTalkBot") as bot_cls,
    ):
        try_notify_success(
            profile,
            snapshot_id="abc123de",
            env={},
            restic_executable="restic",
            global_args=[],
        )

    bot_cls.return_value.send_markdown.assert_called_once()
    title, body = bot_cls.return_value.send_markdown.call_args.args
    assert "myapp" in title
    assert "/data/new.log" in body
    assert "/data/old.tmp" not in body


def test_try_notify_success_swallows_template_errors(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A broken custom template must not fail a succeeded backup."""
    (tmp_path / "notify_success.md.j2").write_text("{% invalid jinja", encoding="utf-8")
    repo = Repository(name="r1", repository="rest:https://example.com/", password="secret")
    profile = Profile(
        name="myapp",
        repository_ref="r1",
        resolved_repository=repo,
        resolved_notifier=DingTalkNotifyConfig(access_token="tok"),
        resolved_template_dir=str(tmp_path),
        backup=BackupConfig(sources=["/data"]),
    )

    with (
        patch("restic_profile.notify.socket.gethostname", return_value="test-host"),
        patch("restic_profile.notify._query_snapshot", return_value=_make_minimal_snapshot()),
        patch("restic_profile.notify._query_largest_files", return_value=[]),
        patch("restic_profile.notify._query_snapshot_diff", return_value=None),
        patch("restic_profile.notify._query_repo_stats", return_value=None),
    ):
        try_notify_success(
            profile,
            snapshot_id="abc123de",
            env={},
            restic_executable="restic",
            global_args=[],
        )

    assert "Failed to send success notification" in caplog.text


def test_try_notify_failure_with_notifier():
    repo = Repository(name="r1", repository="rest:https://example.com/", password="secret")
    profile = Profile(
        name="myapp",
        repository_ref="r1",
        resolved_repository=repo,
        resolved_notifier=DingTalkNotifyConfig(access_token="tok"),
        backup=BackupConfig(sources=["/data"]),
    )

    with (
        patch("restic_profile.notify.socket.gethostname", return_value="test-host"),
        patch("restic_profile.notify.DingTalkBot") as bot_cls,
    ):
        try_notify_failure(profile, "exit 1")
    bot_cls.return_value.send_markdown.assert_called_once()


def test_try_notify_failure_swallows_template_errors(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A broken custom failure template must not mask the original backup error."""
    (tmp_path / "notify_failure.md.j2").write_text("{% invalid jinja", encoding="utf-8")
    repo = Repository(name="r1", repository="rest:https://example.com/", password="secret")
    profile = Profile(
        name="myapp",
        repository_ref="r1",
        resolved_repository=repo,
        resolved_notifier=DingTalkNotifyConfig(access_token="tok"),
        resolved_template_dir=str(tmp_path),
        backup=BackupConfig(sources=["/data"]),
    )

    with patch("restic_profile.notify.socket.gethostname", return_value="test-host"):
        try_notify_failure(profile, "exit 1")

    assert "Failed to send failure notification" in caplog.text


def test_try_notify_failure_does_not_mask_error_when_dispatch_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A notifier transport error is logged instead of replacing the backup error."""
    repo = Repository(name="r1", repository="rest:https://example.com/", password="secret")
    profile = Profile(
        name="myapp",
        repository_ref="r1",
        resolved_repository=repo,
        resolved_notifier=DingTalkNotifyConfig(access_token="tok"),
        backup=BackupConfig(sources=["/data"]),
    )

    with (
        patch("restic_profile.notify.socket.gethostname", return_value="test-host"),
        patch(
            "restic_profile.notify._dispatch_formatted",
            side_effect=RuntimeError("network down"),
        ),
    ):
        try_notify_failure(profile, "exit 1")

    assert "Failed to send failure notification" in caplog.text
