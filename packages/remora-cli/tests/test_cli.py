from __future__ import annotations

from remora_cli.commands.app import create


def test_cli_config_commands(tmp_path, monkeypatch):
    monkeypatch.setattr("remora_cli.config.get_config_dir", lambda: tmp_path)

    app = create()

    try:
        app(["config", "init", "--force"])
        app(["config", "path"])
        app(["config", "show"])
    except SystemExit as e:
        assert e.code == 0 or e.code is None


def test_cli_config_flag(tmp_path):
    app = create()
    cfg_file = tmp_path / "custom_config.toml"
    cfg_file.write_text("[download]\nconcurrency = 7\n", encoding="utf-8")

    try:
        app.meta(["--config", str(cfg_file), "config", "show"])
        app.meta(["--config", "false", "config", "show"])
    except SystemExit as e:
        assert e.code == 0 or e.code is None
