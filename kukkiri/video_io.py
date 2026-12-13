from __future__ import annotations

import functools
import json
import re
import subprocess
from fractions import Fraction
import tempfile
import threading
from pathlib import Path

import cv2
import numpy as np

from kukkiri.errors import FFmpegError
from kukkiri.constants import DEFAULT_CRF, FRAME_EXT
from kukkiri.tools import tool


@functools.cache
def _ffmpeg_version(ffmpeg: str) -> tuple[int, int]:
    try:
        out = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, errors="replace", timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return 0, 0
    m = re.match(r"ffmpeg version n?(\d+)\.(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


@functools.cache
def _has_fps_mode(ffmpeg: str) -> bool:
    try:
        r = subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "nullsrc=s=16x16:d=0.1", "-fps_mode", "cfr",
                            "-f", "null", "-"], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return True
    return r.returncode == 0


def frame_rate_mode(ffmpeg: str, mode: str) -> list[str]:
    version = _ffmpeg_version(ffmpeg)
    if (0, 0) < version < (5, 1) or (version == (0, 0) and not _has_fps_mode(ffmpeg)):
        return ["-vsync", {"passthrough": "0"}.get(mode, mode)]
    return ["-fps_mode", mode]


ACCURATE = "flags=bicubic+accurate_rnd+full_chroma_int+full_chroma_inp"
TO_BGR = f"scale=in_color_matrix=bt601:out_range=pc:{ACCURATE},format=bgr24"
FROM_BGR = (f"scale=out_color_matrix=bt601:out_range=tv:{ACCURATE},format=yuv420p,"
            "setparams=colorspace=unknown:color_primaries=unknown:color_trc=unknown")

EVEN = "pad=ceil(iw/2)*2:ceil(ih/2)*2,"
MP4_AUDIO = {"aac", "mp3", "ac3", "eac3"}



ENCODE_MAX_SIDE = 4096

def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise FFmpegError(f"{' '.join(cmd)}\n{proc.stderr[-2000:]}")


def probe(video: Path) -> dict:
    proc = subprocess.run(
        [
            tool("ffprobe"),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream:format=duration,bit_rate",
            "-of",
            "json",
            str(video),
        ],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise FFmpegError(f"ffprobe could not read {Path(video).name}: {proc.stderr.strip()[-300:]}")
    j = json.loads(proc.stdout, strict=False)
    s, f = j["streams"][0], j.get("format", {})
    num, den = s["r_frame_rate"].split("/")
    sar = tuple(int(x) for x in s.get("sample_aspect_ratio", "").split(":") if x.isdigit())
    return {
        "width": int(s["width"]),
        "height": int(s["height"]),
        "fps": float(num) / float(den),
        "nb_frames": int(s.get("nb_frames") or 0),
        "duration": float(f.get("duration") or 0.0),
        "video_duration": float(s.get("duration") or f.get("duration") or 0.0),
        "bit_rate": int(s.get("bit_rate") or f.get("bit_rate") or 0),
        "sar": sar if len(sar) == 2 and 0 not in sar and sar[0] != sar[1] else None,
        "rotation": next((float(d["rotation"]) for d in s.get("side_data_list", []) if "rotation" in d), 0.0),
    }


# subtitle codecs with no mp4 equivalent: mov_text can only carry text subs, so these get dropped
SUBS_NOT_IN_MP4 = {"hdmv_pgs_subtitle", "pgssub", "dvd_subtitle", "dvdsub", "dvb_subtitle", "dvb_teletext", "xsub",
                   "eia_608", "eia_708", "arib_caption"}


def mp4_subtitle_args(video: Path, input: int = 0) -> list[str]:
    """ffmpeg args that carry a source's text subtitles onto an mp4 output: one -map per convertible
    subtitle stream plus the mov_text conversion (language tags ride along). Image and caption
    subtitles have no mp4 codec and are skipped; returns [] when there is nothing to carry."""
    proc = subprocess.run(
        [tool("ffprobe"), "-v", "error", "-select_streams", "s", "-show_entries", "stream=codec_name", "-of",
         "csv=p=0", str(video)],
        capture_output=True, text=True,
    )
    args = []
    for n, codec in enumerate(proc.stdout.split()):
        if codec.strip() not in SUBS_NOT_IN_MP4:
            args += ["-map", f"{input}:s:{n}"]
    if args:
        args += ["-c:s", "mov_text"]
    return args

STANDARD_FPS = (24000 / 1001, 24.0, 25.0, 30000 / 1001, 30.0, 48.0, 50.0, 60000 / 1001, 60.0, 72.0, 90.0, 100.0,
                120000 / 1001, 120.0, 144.0)


def _cadence_fps(video: Path) -> float | None:
    try:
        proc = subprocess.run(
            [tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of",
             "csv=p=0", str(video)],
            capture_output=True, text=True, check=True,
        )
        pts = np.unique([float(t) for t in proc.stdout.split() if t not in ("", "N/A")])
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None
    if len(pts) < 2 or pts[-1] <= pts[0]:
        return None
    rate = (len(pts) - 1) / (pts[-1] - pts[0])
    off = np.abs((pts - pts[0]) - np.arange(len(pts)) / rate).max()
    return rate if off <= max(0.1, 2 / rate) else None


def plausible_fps(declared: float, n_frames: int, duration: float, video: Path | None = None) -> float:
    if not (declared and n_frames and duration):
        return declared
    avg = n_frames / duration
    if 1.1 * declared > avg and declared <= 1.5 * avg:
        return declared
    if declared < avg:
        cadence = _cadence_fps(video) if video is not None else None
        if cadence is None or abs(cadence - avg) > 0.02 * avg:
            return declared
        near = min(STANDARD_FPS, key=lambda r: abs(r - cadence))
        return near if n_frames * abs(1 / near - 1 / cadence) <= 0.1 else cadence
    near = min(STANDARD_FPS, key=lambda r: abs(r - avg))
    return near if abs(near - avg) <= 0.01 * avg else avg


def frame_repeats(video: Path, fps: float, n_frames: int, duration: float) -> list[int] | None:
    if not (fps and n_frames and duration) or abs(n_frames - duration * fps) <= fps / 2:
        return None
    proc = subprocess.run(
        [tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0",
         str(video)],
        capture_output=True, text=True, check=True,
    )
    pts = np.sort([float(t) for t in proc.stdout.split() if t not in ("", "N/A")])
    if len(pts) != n_frames:
        return None
    slots = np.round((pts - pts[0]) * fps).astype(np.int64)
    if slots[-1] + 1 > 2 * n_frames:
        return None
    repeats = np.diff(slots, append=slots[-1] + 1)
    return None if (repeats == 1).all() else repeats.tolist()


def extract_frames(video: Path, frames_dir: Path) -> list[Path]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), *frame_rate_mode("ffmpeg", "passthrough"),
          str(frames_dir / f"%06d{FRAME_EXT}")])
    return sorted(frames_dir.glob(f"*{FRAME_EXT}"))


def extract_audio(video: Path, audio_out: Path, ffmpeg: str = "ffmpeg") -> Path | None:
    proc = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(video), "-vn", "-acodec", "copy", str(audio_out)],
        capture_output=True,
        text=True,
    )
    return audio_out if proc.returncode == 0 and audio_out.exists() and audio_out.stat().st_size > 0 else None


def encode_video(frames_dir: Path, fps: float, out: Path, audio: Path | None = None, crf: int = DEFAULT_CRF) -> Path:
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", f"{fps:.6f}", "-i", str(frames_dir / f"%06d{FRAME_EXT}")]
    if audio is not None:
        cmd += ["-i", str(audio), "-c:a", "copy", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(crf), str(out)]
    _run(cmd)
    return out


def cut_section(video: Path, out: Path, start: float, duration: float | None, ffmpeg: str = "ffmpeg") -> Path:
    info = probe(video)
    big = max(int(info.get("width") or 0), int(info.get("height") or 0)) > ENCODE_MAX_SIDE
    vcodec = ["libx265", "-preset", "veryfast", "-crf", "17", "-tag:v", "hvc1"] if big else ["libx264", "-preset", "veryfast", "-crf", "14"]
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-nostdin", "-ss", f"{start:.3f}", "-i", str(video)]
    cmd += ["-t", f"{duration:.3f}"] if duration else []
    cmd += ["-map", "0:v:0", "-map", "0:a:0?", *mp4_subtitle_args(video), "-c:v", *vcodec]
    cmd += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
    _run(cmd)
    return out


def start_decode(video: Path, ffmpeg: str = "ffmpeg") -> dict:
    import fcntl

    info = probe(video)
    proc = subprocess.Popen(
        [ffmpeg, "-loglevel", "error", "-i", str(video), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    )
    assert proc.stdout is not None
    try:
        fcntl.fcntl(proc.stdout.fileno(), 1031, 1 << 20)
    except OSError:
        pass
    handle = {"proc": proc, "info": info, "result": None, "error": None}
    th = threading.Thread(target=_drain_decode, args=(handle,), daemon=True)
    th.start()
    handle["thread"] = th
    return handle


def _drain_decode(handle: dict) -> None:
    import os

    try:
        proc, info = handle["proc"], handle["info"]
        w, h = int(info["width"]), int(info["height"])
        n = int(info.get("nb_frames") or 0)
        fsz = h * w * 3
        fd = proc.stdout.fileno()
        buf = np.empty((n + 1 if n else 1024, h, w, 3), np.uint8)
        mv = memoryview(buf).cast("B")
        off, total = 0, buf.nbytes
        while True:
            k = os.readv(fd, [mv[off : min(off + (64 << 20), total)]])
            if not k:
                break
            off += k
            if off == total:
                buf = np.concatenate([buf, np.empty_like(buf)])
                mv = memoryview(buf).cast("B")
                total = buf.nbytes
        err = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
        if proc.wait() != 0:
            raise FFmpegError(err)
        handle["result"] = buf[: off // fsz]
    except BaseException as e:
        handle["error"] = e


def finish_decode(handle: dict) -> np.ndarray:
    handle["thread"].join()
    if handle["error"] is not None:
        raise handle["error"]
    return handle["result"]


def upright(video: Path) -> tuple[int, int, Fraction]:
    j = json.loads(subprocess.run(
        [tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,r_frame_rate,avg_frame_rate:stream_tags=rotate:stream_side_data_list", "-of", "json", str(video)],
        capture_output=True, text=True).stdout, strict=False)["streams"][0]
    turn = [d["rotation"] for d in j.get("side_data_list", []) if "rotation" in d] + [j.get("tags", {}).get("rotate", 0)]
    w, h = int(j["width"]), int(j["height"])
    if round(float(turn[0])) % 180 == 90:
        w, h = h, w
    nominal, real = (Fraction(0) if j[k].endswith("/0") else Fraction(j[k]) for k in ("r_frame_rate", "avg_frame_rate"))
    rate = nominal if real == 0 or abs(nominal - real) < real * Fraction(1, 200) else real.limit_denominator(1001)
    return w, h, min(rate, Fraction(240))


def iter_frames(video: Path, ffmpeg: str = "ffmpeg", chunk: int = 16):
    w, h, rate = upright(video)
    fsz = h * w * 3
    errors = tempfile.TemporaryFile()
    proc = subprocess.Popen(
        [ffmpeg, "-loglevel", "error", "-nostdin", "-i", str(video), "-map", "0:v:0", "-vf", TO_BGR,
         *frame_rate_mode(ffmpeg, "cfr"), "-r", str(rate), "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE,
        stderr=errors,
        bufsize=0,
    )
    assert proc.stdout is not None
    try:
        import fcntl

        fcntl.fcntl(proc.stdout.fileno(), 1031, 1 << 20)
    except (ImportError, OSError):
        pass
    try:
        while True:
            buf = np.empty((chunk, h, w, 3), np.uint8)
            mv = memoryview(buf).cast("B")
            off, total = 0, buf.nbytes
            while off < total:
                k = proc.stdout.readinto(mv[off:total])
                if not k:
                    break
                off += k
            n = off // fsz
            for i in range(n):
                yield buf[i]
            if n < chunk:
                break
        if proc.wait() != 0:
            errors.seek(0)
            raise FFmpegError(errors.read().decode(errors="replace")[-2000:])
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.wait()
        errors.close()


class FrameStore:

    def __init__(self, video: Path, ffmpeg: str = "ffmpeg", prefetch: int = 720):
        info = probe(video)
        self.n = int(info.get("nb_frames") or 0)
        self.hw = (int(info["height"]), int(info["width"]))
        self._it = iter_frames(video, ffmpeg)
        self._buf: dict = {}
        self._next = 0
        self.decoded = 0
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._released = 0
        self._prefetch = prefetch
        self._eof = False
        self._th = threading.Thread(target=self._pump, daemon=True)
        self._th.start()

    def _pump(self) -> None:
        while True:
            with self._cv:
                while not self._eof and self._next - self._released >= self._prefetch:
                    self._cv.wait()
                if self._eof:
                    return
            try:
                f = next(self._it)
            except StopIteration:
                with self._cv:
                    self._eof = True
                    self.n = self._next
                    self._cv.notify_all()
                return
            with self._cv:
                self._buf[self._next] = f
                self._next += 1
                self.decoded = self._next
                self._cv.notify_all()

    def __len__(self) -> int:
        return self.n

    def __getitem__(self, i: int) -> np.ndarray:
        with self._cv:
            while i >= self._next:
                if self._eof:
                    raise IndexError(i)
                self._cv.wait()
            return self._buf[i]

    def release(self, i: int) -> None:
        with self._cv:
            self._buf.pop(i, None)
            if i >= self._released:
                self._released = i + 1
            self._cv.notify_all()


def decode_frames(video: Path, ffmpeg: str = "ffmpeg") -> np.ndarray:
    return finish_decode(start_decode(video, ffmpeg))


def encode_frames(
    frames,
    fps: float | Fraction,
    out: Path,
    audio: Path | None = None,
    duration: float | None = None,
    crf: int = DEFAULT_CRF,
    nvenc: bool = False,
    ffmpeg: str = "ffmpeg",
) -> Path:
    first = None
    it = iter(frames)
    first = next(it)
    h, w = first.shape[:2]
    cmd = [
        ffmpeg,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(Fraction(fps).limit_denominator(1001)),
        "-i",
        "-",
    ]
    if audio is not None:
        codec = subprocess.run([tool("ffprobe"), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of",
                                "csv=p=0", str(audio)], capture_output=True, text=True).stdout.strip()
        cmd += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0"]
        cmd += ["-c:a", "copy"] if codec in MP4_AUDIO else ["-c:a", "aac", "-b:a", "192k"]
    if duration:
        cmd += ["-t", f"{duration:.6f}"]
    cmd += ["-vf", EVEN + FROM_BGR]
    if nvenc:
        cmd += [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p4",
            "-cq",
            str(crf),
            "-pix_fmt",
            "yuv420p",
            str(out),
        ]
    else:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-crf", str(crf), str(out)]
    errors = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errors)
    assert proc.stdin is not None
    try:
        proc.stdin.write(np.ascontiguousarray(first).tobytes())
        for f in it:
            proc.stdin.write(np.ascontiguousarray(f).tobytes())
        proc.stdin.close()
    except OSError:
        pass
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    rc = proc.wait()
    errors.seek(0)
    if rc != 0:
        raise FFmpegError(f"ffmpeg could not write {Path(out).name} ({rc}): {errors.read().decode(errors='replace')[-2000:]}")
    return out


def read_frame(path: Path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise FFmpegError(f"unreadable frame {path}")
    return img


def write_frame(path: Path, frame: np.ndarray) -> None:
    cv2.imwrite(str(path), frame)
