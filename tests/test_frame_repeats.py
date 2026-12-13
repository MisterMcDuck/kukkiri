import subprocess
from pathlib import Path

from kukkiri import video_io
from kukkiri.video_io import frame_repeats, plausible_fps, probe


def _clip(path: Path, drop_every: int | None) -> Path:
    vf = f"select='not(eq(mod(n\\,{drop_every})\\,{drop_every - 1}))'" if drop_every else "null"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=30:duration=20", "-vf", vf,
         "-fps_mode", "passthrough", "-c:v", "libx264", "-video_track_timescale", "30", str(path)],
        check=True,
    )
    return path


def _repeats(path: Path) -> list[int] | None:
    info = probe(path)
    return frame_repeats(path, info["fps"], info["nb_frames"], info["duration"])


def test_constant_rate_keeps_plain_stamping(tmp_path):
    assert _repeats(_clip(tmp_path / "cfr.mp4", None)) is None


def test_dropped_frames_are_filled(tmp_path):
    repeats = _repeats(_clip(tmp_path / "vfr.mp4", 30))
    assert repeats is not None and sum(repeats) == 600 - 1 and repeats.count(2) == 19


def test_a_declared_rate_far_above_the_real_one_falls_back_to_the_average():
    assert abs(plausible_fps(60000 / 1001, 184737, 6164.0) - 30000 / 1001) < 1e-9
    assert abs(plausible_fps(479.52, 138942, 4636.0) - 30000 / 1001) < 1e-9
    assert plausible_fps(30.0, 13980, 600.0) == 30.0
    assert plausible_fps(30.0, 18000, 600.0) == 30.0
    assert abs(plausible_fps(1000.0, 1300, 100.0) - 13.0) < 1e-9


def test_a_declared_rate_far_below_the_real_one_falls_back_to_the_average(monkeypatch):
    monkeypatch.setattr(video_io, "_cadence_fps", lambda v: 144.0)
    assert plausible_fps(96000 / 1001, 142727, 991.2, Path("x.mp4")) == 144.0
    assert plausible_fps(48000 / 1001, 142727, 991.2, Path("x.mp4")) == 144.0
    assert plausible_fps(96000 / 1001, 142727, 991.2) == 96000 / 1001


def test_a_low_declared_rate_stays_when_the_timestamps_keep_it(monkeypatch):
    monkeypatch.setattr(video_io, "_cadence_fps", lambda v: 30.0)
    assert plausible_fps(30.0, 300, 7.4833, Path("x.mp4")) == 30.0
    assert plausible_fps(30.0, 3, 0.066667, Path("x.mp4")) == 30.0
    monkeypatch.setattr(video_io, "_cadence_fps", lambda v: 30000 / 1001)
    assert plausible_fps(30000 / 1001, 572, 12.15, Path("x.mp4")) == 30000 / 1001
    monkeypatch.setattr(video_io, "_cadence_fps", lambda v: None)
    assert plausible_fps(96000 / 1001, 142727, 991.2, Path("x.mp4")) == 96000 / 1001


def test_audio_running_past_the_picture_keeps_the_declared_rate(tmp_path):
    src = tmp_path / "long_audio.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=30:duration=10", "-f", "lavfi",
                    "-i", "sine=duration=40", "-c:v", "libx264", "-c:a", "aac", str(src)], check=True)
    info = probe(src)
    assert info["duration"] > 39 and abs(info["video_duration"] - 10) < 0.1
    assert plausible_fps(info["fps"], info["nb_frames"], info["video_duration"]) == 30.0


def test_the_timestamps_must_keep_one_rate_from_start_to_end(tmp_path):
    a, b, lst, out = tmp_path / "a.mp4", tmp_path / "b.mp4", tmp_path / "l.txt", tmp_path / "vfr.mp4"
    for f, rate, n in ((a, 30, 150), (b, 60, 8850)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=size=32x32:rate={rate}", "-frames:v", str(n),
                        "-c:v", "libx264", str(f)], check=True)
    lst.write_text(f"file '{a}'\nfile '{b}'\n")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-video_track_timescale", "600", str(out)], check=True)
    info = probe(out)
    assert info["nb_frames"] / info["video_duration"] > 1.1 * info["fps"]
    assert video_io._cadence_fps(out) is None
    assert plausible_fps(info["fps"], info["nb_frames"], info["video_duration"], out) == info["fps"]


def test_a_corrected_rate_comes_from_the_timestamps_not_the_duration(monkeypatch):
    monkeypatch.setattr(video_io, "_cadence_fps", lambda v: 144.0)
    assert plausible_fps(96000 / 1001, 144000, 1015.0, Path("x.mp4")) == 144.0
    monkeypatch.setattr(video_io, "_cadence_fps", lambda v: 143.5)
    assert plausible_fps(96000 / 1001, 144000, 1015.0, Path("x.mp4")) == 143.5
