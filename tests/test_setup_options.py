import pytest

from kukkiri import cli


def _args(monkeypatch, argv):
    seen = {}
    monkeypatch.setattr(cli, "_restore", lambda a: seen.setdefault("args", a) and 0)
    monkeypatch.setattr(cli, "env_problem", lambda: None)
    with pytest.raises(SystemExit):
        cli.main(argv)
    return seen["args"]


def test_the_log_shows_every_option(monkeypatch):
    a = _args(monkeypatch, ["restore", "in.mp4", "-o", "/tmp/out.mp4", "--sensitivity", "high", "--ltx-strength", "0.9",
                            "--keep-fps", "--start", "1:00"])
    opts = cli._options(a).split()
    for o in ("keep-fps=on", "ltx-strength=0.9", "sensitivity=high", "start=1:00", "ltx-min-size=9", "max-1080p=off",
              "threshold=auto"):
        assert o in opts


def test_paths_are_left_out(monkeypatch):
    a = _args(monkeypatch, ["restore", "in.mp4", "-o", "/tmp/out.mp4", "--weights", "/some/folder"])
    assert "/" not in cli._options(a) and "weights" not in cli._options(a)


def test_add_mosaic_runs_the_restore_checks(monkeypatch):
    a = _args(monkeypatch, ["add-mosaic", "in.mp4", "-o", "/tmp/out.mp4"])
    assert a.full_frame is False and a.cmd == "add-mosaic"
