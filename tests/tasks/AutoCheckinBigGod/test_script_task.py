from types import SimpleNamespace
import subprocess

import tasks.AutoCheckinBigGod.script_task as bg_mod


def _make_task():
    task = object.__new__(bg_mod.ScriptTask)
    task._adb_serial = '127.0.0.1:16416'
    task._get_adb_exe = lambda: 'adb'
    task._root_prefix = lambda: ''
    task._adb_shell = lambda cmd, timeout=15: 'android_udid' if 'android_id' in cmd else ''
    task._get_app_version = lambda: '4.30.0'
    task._get_device_id = lambda pid: 'dev_id_123'
    return task


def test_get_urs_credentials_prefers_logged_in_and_latest_account(monkeypatch):
    task = _make_task()
    captured_cmds = []

    def fake_run(cmd, **kwargs):
        captured_cmds.append(cmd)
        return SimpleNamespace(
            stdout='uid_new|tok_new|user2@163.com|urs_tok_new|urs_id_new|10\n',
            stderr='',
            returncode=0,
        )

    monkeypatch.setattr(subprocess, 'run', fake_run)

    creds = task._get_urs_credentials(pid=1234)
    assert len(captured_cmds) == 1
    shell_sql = captured_cmds[0][-1]
    assert 'ORDER BY isLogin DESC, updateTime DESC LIMIT 1' in shell_sql
    assert creds['AUTH_UID'] == 'uid_new'
    assert creds['AUTH_ACCOUNT'] == 'user2@163.com'
    assert creds['AUTH_TYPE'] == '10'
    assert creds['GL_DEVICEID'] == 'dev_id_123'


def test_get_urs_credentials_falls_back_when_columns_missing(monkeypatch):
    task = _make_task()
    captured_cmds = []

    def fake_run(cmd, **kwargs):
        captured_cmds.append(cmd)
        if len(captured_cmds) == 1:
            return SimpleNamespace(
                stdout='',
                stderr='Error: no such column: isLogin',
                returncode=1,
            )
        return SimpleNamespace(
            stdout='uid_old|tok_old|user1@163.com|urs_tok_old|urs_id_old|30\n',
            stderr='',
            returncode=0,
        )

    monkeypatch.setattr(subprocess, 'run', fake_run)

    creds = task._get_urs_credentials(pid=1234)
    assert len(captured_cmds) == 2
    assert 'ORDER BY isLogin DESC, updateTime DESC LIMIT 1' in captured_cmds[0][-1]
    assert 'ORDER BY' not in captured_cmds[1][-1]
    assert creds['AUTH_UID'] == 'uid_old'
    assert creds['AUTH_ACCOUNT'] == 'user1@163.com'
