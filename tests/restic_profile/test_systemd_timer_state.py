"""Unit tests for the systemd_timer_state Ansible module."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

_MODULE_PATH = Path(__file__).resolve().parents[2] / "plugins" / "modules" / "systemd_timer_state.py"


@pytest.fixture(scope="session")
def timer_module() -> Any:
    """Load the systemd_timer_state module directly via importlib."""
    spec = importlib.util.spec_from_file_location("restic_profile_systemd_timer_state", _MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _ExitJson(Exception):
    def __init__(self, kwargs: dict[str, Any]) -> None:
        self.kwargs = kwargs


class _FailJson(Exception):
    def __init__(self, kwargs: dict[str, Any]) -> None:
        self.kwargs = kwargs


def _make_fake_ansible_module(
    params: dict[str, Any],
    run_command_side_effect: Any = None,
) -> MagicMock:
    mod = MagicMock()
    mod.params = params
    mod.get_bin_path.return_value = "/usr/bin/systemctl"
    mod.run_command.side_effect = run_command_side_effect or (
        lambda cmd, **kw: (0, "ActiveState=active\nUnitFileState=enabled\n", "")
    )
    mod.exit_json.side_effect = lambda **kw: (_ for _ in ()).throw(_ExitJson(kw))
    mod.fail_json.side_effect = lambda **kw: (_ for _ in ()).throw(_FailJson(kw))
    return mod


def test_system_scope_queries_units_with_option_terminator(
    timer_module: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(cmd: list[str], *, environ_update: dict[str, str], check_rc: bool) -> tuple[int, str, str]:
        calls.append((cmd, environ_update))
        return 0, "ActiveState=active\nUnitFileState=enabled\n", ""

    fake_mod = _make_fake_ansible_module(
        {"units": ["restic-profile-a.timer", "-weird.timer"], "scope": "system", "runtime_uid": ""},
        run_command_side_effect=fake_run,
    )
    monkeypatch.setattr(timer_module, "AnsibleModule", lambda *a, **kw: fake_mod)

    with pytest.raises(_ExitJson) as exc_info:
        timer_module.main()

    result = exc_info.value.kwargs
    assert result["changed"] is False
    assert result["state"]["restic-profile-a.timer"] == {
        "active_state": "active",
        "unit_file_state": "enabled",
        "rc": 0,
        "stderr": "",
    }
    assert calls[0] == (
        [
            "/usr/bin/systemctl",
            "show",
            "--property=ActiveState",
            "--property=UnitFileState",
            "--",
            "restic-profile-a.timer",
        ],
        {},
    )
    assert calls[1][0][-2:] == ["--", "-weird.timer"]
    fake_mod.get_bin_path.assert_called_once_with("systemctl", required=True)


def test_user_scope_sets_xdg_runtime_dir(
    timer_module: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(cmd: list[str], *, environ_update: dict[str, str], check_rc: bool) -> tuple[int, str, str]:
        calls.append((cmd, environ_update))
        return 0, "ActiveState=inactive\nUnitFileState=disabled\n", ""

    fake_mod = _make_fake_ansible_module(
        {"units": ["restic-profile-u.timer"], "scope": "user", "runtime_uid": "1001"},
        run_command_side_effect=fake_run,
    )
    monkeypatch.setattr(timer_module, "AnsibleModule", lambda *a, **kw: fake_mod)

    with pytest.raises(_ExitJson) as exc_info:
        timer_module.main()

    assert exc_info.value.kwargs["state"]["restic-profile-u.timer"]["active_state"] == "inactive"
    assert calls == [
        (
            [
                "/usr/bin/systemctl",
                "--user",
                "show",
                "--property=ActiveState",
                "--property=UnitFileState",
                "--",
                "restic-profile-u.timer",
            ],
            {"XDG_RUNTIME_DIR": "/run/user/1001"},
        )
    ]


def test_user_scope_rejects_non_numeric_runtime_uid(
    timer_module: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_mod = _make_fake_ansible_module(
        {"units": ["restic-profile-u.timer"], "scope": "user", "runtime_uid": "../root"},
    )
    monkeypatch.setattr(timer_module, "AnsibleModule", lambda *a, **kw: fake_mod)

    with pytest.raises(_FailJson) as exc_info:
        timer_module.main()

    assert "Invalid runtime_uid" in exc_info.value.kwargs["msg"]


def test_nonzero_rc_surfaces_stderr_and_emits_warning(
    timer_module: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_mod = _make_fake_ansible_module(
        {"units": ["restic-profile-u.timer"], "scope": "user", "runtime_uid": "1001"},
        run_command_side_effect=lambda cmd, **kw: (1, "", "Failed to connect to bus: No such file or directory\n"),
    )
    monkeypatch.setattr(timer_module, "AnsibleModule", lambda *a, **kw: fake_mod)

    with pytest.raises(_ExitJson) as exc_info:
        timer_module.main()

    entry = exc_info.value.kwargs["state"]["restic-profile-u.timer"]
    assert entry["rc"] == 1
    assert "Failed to connect to bus" in entry["stderr"]
    fake_mod.warn.assert_called_once()


def test_empty_units_returns_empty_state(
    timer_module: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_mod = _make_fake_ansible_module({"units": [], "scope": "system", "runtime_uid": ""})
    monkeypatch.setattr(timer_module, "AnsibleModule", lambda *a, **kw: fake_mod)

    with pytest.raises(_ExitJson) as exc_info:
        timer_module.main()

    assert exc_info.value.kwargs == {"changed": False, "state": {}}
    fake_mod.run_command.assert_not_called()
