import json
import subprocess
from pathlib import Path

from kukkiri.mux import LiveMuxer
from kukkiri.video_io import mp4_subtitle_args
from kukkiri.video_io_gpu import gpu_readable_source, repair_source


def _srt(path: Path, text: str = "hello") -> Path:
    path.write_text(f"1\n00:00:00,100 --> 00:00:01,900\n{text}\n", encoding="utf-8")
    return path


def _mkv_with_subs(path: Path, subs: int = 1, audio: str = "flac") -> Path:
    """64x64 2 s mkv; `audio` defaults to a codec mp4 cannot mux, forcing the readable remux path."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=30:duration=2",
           "-f", "lavfi", "-i", "sine=frequency=440:duration=2"]
    for i in range(subs):
        cmd += ["-i", str(_srt(path.parent / f"s{i}.srt"))]
    cmd += ["-map", "0", "-map", "1"] + [arg for i in range(subs) for arg in ["-map", str(2 + i)]]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", audio, "-c:s", "srt"]
    for i in range(subs):
        cmd += [f"-metadata:s:s:{i}", f"language={'eng deu'.split()[i] if i < 2 else 'und'}"]
    cmd += [str(path)]
    subprocess.run(cmd, check=True)
    return path


def _subtitle_streams(path: Path) -> list[dict]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "s", "-show_entries", "stream=codec_name:stream_tags=language",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout).get("streams", [])


def test_helper_maps_text_subs_and_skips_mp4_incompatible(tmp_path, monkeypatch):
    mkv = _mkv_with_subs(tmp_path / "a.mkv", subs=1)
    assert mp4_subtitle_args(mkv) == ["-map", "0:s:0", "-c:s", "mov_text"]
    assert mp4_subtitle_args(mkv, input=1) == ["-map", "1:s:0", "-c:s", "mov_text"]
    quiet = tmp_path / "quiet.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=30:duration=1",
                    "-c:v", "libx264", str(quiet)], check=True)
    assert mp4_subtitle_args(quiet) == []


def test_helper_skips_image_subtitles(tmp_path, monkeypatch):
    from kukkiri import video_io

    real = subprocess.run
    calls = []

    def fake_run(cmd, *a, **kw):
        calls.append(cmd)
        class R:
            returncode, stdout, stderr = 0, "ass\nhdmv_pgs_subtitle\nsubrip\n", ""
        return R()

    monkeypatch.setattr(video_io.subprocess, "run", fake_run)
    assert mp4_subtitle_args(tmp_path / "x.mkv") == ["-map", "0:s:0", "-map", "0:s:2", "-c:s", "mov_text"]


def test_readable_keeps_subs(tmp_path):
    mkv = _mkv_with_subs(tmp_path / "a.mkv")
    work = tmp_path / "work"
    work.mkdir()
    out = gpu_readable_source(mkv, work)
    assert out != mkv  # the flac track forces the remux
    subs = _subtitle_streams(out)
    assert [s["codec_name"] for s in subs] == ["mov_text"]
    assert subs[0]["tags"]["language"] == "eng"


def test_repair_keeps_subs(tmp_path):
    mkv = _mkv_with_subs(tmp_path / "a.mkv")
    work = tmp_path / "work"
    work.mkdir()
    out = repair_source(mkv, work)
    assert [s["codec_name"] for s in _subtitle_streams(out)] == ["mov_text"]


def test_cut_section_keeps_subs(tmp_path):
    from kukkiri.video_io import cut_section

    mkv = _mkv_with_subs(tmp_path / "a.mkv", audio="aac")
    out = cut_section(mkv, tmp_path / "sec.mp4", 0, None)
    subs = _subtitle_streams(out)
    assert [s["codec_name"] for s in subs] == ["mov_text"]
    assert subs[0]["tags"]["language"] == "eng"


def _h264_es(src: Path, out: Path) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-an", "-sn", "-c:v", "copy", "-f", "h264",
                    str(out)], check=True)
    return out


def test_live_muxer_final_carries_subs(tmp_path):
    # aac: LiveMuxer copies audio with -c copy, so mp4 needs an mp4-native track like in production
    mkv = _mkv_with_subs(tmp_path / "a.mkv", subs=2, audio="aac")
    es = _h264_es(mkv, tmp_path / "a.h264")
    dst = tmp_path / "out" / "final.mp4"
    mux = LiveMuxer(mkv, dst, 30.0, 2.0)
    mux.stdin.write(es.read_bytes())
    mux.close()
    subs = _subtitle_streams(dst)
    assert [s["codec_name"] for s in subs] == ["mov_text", "mov_text"]
    assert [s["tags"]["language"] for s in subs] == ["eng", "deu"]


def test_live_muxer_final_without_subs_still_works(tmp_path):
    mkv = _mkv_with_subs(tmp_path / "a.mkv", subs=0, audio="aac")
    es = _h264_es(mkv, tmp_path / "a.h264")
    dst = tmp_path / "out" / "final.mp4"
    mux = LiveMuxer(mkv, dst, 30.0, 2.0)
    mux.stdin.write(es.read_bytes())
    mux.close()
    assert _subtitle_streams(dst) == []
