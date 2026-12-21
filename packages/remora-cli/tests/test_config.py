from remora_cli.config import load_config, save_config


def test_cli_config_roundtrip(tmp_path, monkeypatch):
    # Mock get_config_dir to use tmp_path
    monkeypatch.setattr("remora_cli.config.get_config_dir", lambda: tmp_path)

    # Initial load should return default config
    cfg = load_config()
    assert cfg.download.output_template is not None
    assert cfg.download.skip_existing is True

    # Modify and save using model_copy (since DownloadOptions is frozen)
    cfg = cfg.model_copy(
        update={
            "download": cfg.download.model_copy(
                update={"concurrency": 8, "skip_existing": False}
            )
        }
    )
    save_config(cfg)

    # Reload and verify
    cfg2 = load_config()
    assert cfg2.download.concurrency == 8
    assert cfg2.download.skip_existing is False
