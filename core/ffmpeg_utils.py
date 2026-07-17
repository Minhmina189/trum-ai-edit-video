# -*- coding: utf-8 -*-
"""Low-level ffmpeg/ffprobe helpers shared by the render pipeline.

Every function here either shells out to ffmpeg/ffprobe or builds a filter
string. Nothing in this module knows about the UI or the project format —
keep it that way so it stays reusable for future effects.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

W, H = 1920, 1080
FPS = 24

ASPECT_RATIOS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
    "4:3": (1440, 1080),
}

RESOLUTION_PRESETS: dict[str, dict] = {
    "720p": {"label": "HD (720p)", "short_side": 720},
    "1080p": {"label": "Full HD (1080p)", "short_side": 1080},
    "1440p": {"label": "2K (1440p)", "short_side": 1440},
    "4K": {"label": "4K (2160p)", "short_side": 2160},
}


def resolution(aspect_ratio: str, quality: str = "1080p") -> tuple[int, int]:
    base_w, base_h = ASPECT_RATIOS.get(aspect_ratio, (W, H))
    preset = RESOLUTION_PRESETS.get(quality)
    if not preset:
        return base_w, base_h
    target_short = preset["short_side"]
    base_short = min(base_w, base_h)
    if base_short == target_short:
        return base_w, base_h
    scale = target_short / base_short
    w = round(base_w * scale)
    h = round(base_h * scale)
    w += w % 2
    h += h % 2
    return w, h


class FfmpegError(RuntimeError):
    def __init__(self, cmd: list[str], returncode: int, stderr: str):
        self.cmd = cmd
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(f"ffmpeg exited {returncode}: {' '.join(cmd)}\n{stderr[-4000:]}")


@dataclass
class RunLog:
    """Accumulates the ffmpeg commands executed during a render, for display."""
    entries: list[str] = field(default_factory=list)

    def add(self, cmd: list[str]) -> None:
        self.entries.append(" ".join(_quote(c) for c in cmd))


def _quote(arg: str) -> str:
    return f'"{arg}"' if " " in arg else arg


def run(cmd: list[str], log: RunLog | None = None) -> None:
    if log is not None:
        log.add(cmd)
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise FfmpegError(cmd, proc.returncode, proc.stderr or "")


def probe_dimensions(path: str | Path) -> tuple[int, int]:
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "json", str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise FfmpegError(cmd, proc.returncode, proc.stderr or "")
    data = json.loads(proc.stdout)
    stream = data["streams"][0]
    return int(stream["width"]), int(stream["height"])


def probe_duration(path: str | Path) -> float:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "json", str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise FfmpegError(cmd, proc.returncode, proc.stderr or "")
    data = json.loads(proc.stdout)
    return float(data["format"]["duration"])


def extract_thumbnail(src: str | Path, out_path: str | Path, at: float = 1.0) -> None:
    cmd = ["ffmpeg", "-y", "-ss", str(at), "-i", str(src), "-frames:v", "1", "-q:v", "3", str(out_path)]
    run(cmd)


def extract_first_frame(src: str | Path, out_path: str | Path) -> None:
    cmd = ["ffmpeg", "-y", "-i", str(src), "-frames:v", "1", "-q:v", "2", str(out_path)]
    run(cmd)


def image_to_video(
    img_path: str | Path, duration: float, out_path: str | Path,
    w: int = W, h: int = H, log: RunLog | None = None,
) -> None:
    cmd = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(img_path),
        "-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=48000",
        "-t", str(duration),
        "-vf", f"scale={w}:{h},fps={FPS}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(out_path),
    ]
    run(cmd, log)


def build_grade_filter(skin_smooth: bool, strength: float = 1.0) -> str:
    """The brand grade chain from the video-brand-kit skill.

    strength scales the smartblur intensity (1.0 == the SKILL.md default).
    """
    base = "eq=contrast=1.06:brightness=0.0:saturation=1.0,curves=master='0/0 0.25/0.23 0.75/0.77 1/1'"
    if not skin_smooth or strength <= 0:
        return base
    lt = max(0.1, 12.0 * strength)
    return f"{base},smartblur=lr=1.2:ls=0.3:lt={lt:.2f}"


def trim_and_normalize(
    src: str | Path, ss: float, duration: float, out_path: str | Path,
    log: RunLog | None = None, w: int = W, h: int = H,
    min_duration: float = 0.0,
) -> None:
    try:
        src_w, src_h = probe_dimensions(src)
    except FfmpegError:
        src_w, src_h = 0, 0

    if src_w > 0 and src_h > 0:
        src_ratio = src_w / src_h
        target_ratio = w / h
        if abs(src_ratio - target_ratio) < 0.02 and src_w == w and src_h == h:
            vf = f"fps={FPS}"
        elif abs(src_ratio - target_ratio) < 0.02:
            vf = f"scale={w}:{h},fps={FPS}"
        else:
            vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={FPS}"
    else:
        vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={FPS}"

    af: str | None = None
    if min_duration > duration + 0.05:
        pad = min_duration - duration + 1.0
        vf += f",tpad=stop_mode=clone:stop_duration={pad:.3f}"
        af = f"apad=whole_dur={min_duration}"
        out_t = min_duration
    else:
        out_t = duration

    cmd = [
        "ffmpeg", "-y",
        "-ss", str(ss), "-i", str(src),
        "-vf", vf,
    ]
    if af:
        cmd += ["-af", af]
    cmd += [
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-t", str(out_t),
        str(out_path),
    ]
    run(cmd, log)


def concat_segments(segment_paths: list[str | Path], out_path: str | Path, log: RunLog | None = None) -> None:
    list_file = Path(out_path).with_suffix(".concat.txt")
    with open(list_file, "w", encoding="utf-8") as f:
        for p in segment_paths:
            f.write(f"file '{Path(p).resolve().as_posix()}'\n")
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
        "-c", "copy", str(out_path),
    ]
    run(cmd, log)
    list_file.unlink(missing_ok=True)


def apply_grade(src: str | Path, out_path: str | Path, skin_smooth: bool, strength: float, log: RunLog | None = None) -> None:
    filt = build_grade_filter(skin_smooth, strength)
    cmd = [
        "ffmpeg", "-y", "-i", str(src),
        "-vf", filt,
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        str(out_path),
    ]
    run(cmd, log)


def overlay_clips(base: str | Path, overlays: list[tuple[str, float, float]], out_path: str | Path, log: RunLog | None = None) -> None:
    """overlays: list of (mov_path, start_seconds, duration_seconds), applied
    in order (later ones drawn on top). Each overlay clip is a full-frame
    1920x1080 transparent RGBA sequence, so it's composited at x=0,y=0 with
    an `enable` window."""
    if not overlays:
        if str(base) != str(out_path):
            run(["ffmpeg", "-y", "-i", str(base), "-c", "copy", str(out_path)], log)
        return

    cmd = ["ffmpeg", "-y", "-i", str(base)]
    for mov_path, _, _ in overlays:
        cmd += ["-i", str(mov_path)]

    filter_parts = []
    last_label = "0:v"
    for idx, (_, start, dur) in enumerate(overlays, start=1):
        delayed_label = f"d{idx}"
        out_label = f"v{idx}"
        end = start + dur
        # The overlay clip's own PTS starts at 0, so without shifting it here
        # it would composite against [0, dur) of the base video regardless of
        # `start`. Delay it by `start` seconds, then gate visibility with
        # `enable` so it disappears again after `end`.
        filter_parts.append(f"[{idx}:v]setpts=PTS+{start}/TB[{delayed_label}]")
        filter_parts.append(
            f"[{last_label}][{delayed_label}]overlay=x=0:y=0:eof_action=pass:enable='between(t,{start},{end})'[{out_label}]"
        )
        last_label = out_label

    cmd += ["-filter_complex", ";".join(filter_parts)]
    cmd += ["-map", f"[{last_label}]", "-map", "0:a"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "copy", "-movflags", "+faststart"]
    cmd += [str(out_path)]
    run(cmd, log)


def _scale_rotate_filter(stream_idx: int, label: str, width: int, rotate: float) -> str:
    chain = f"[{stream_idx}:v]scale={width}:-1"
    if rotate != 0.0:
        a = f"{rotate}*PI/180"
        chain += f",rotate={a}:c=0x00000000:ow=rotw({a}):oh=roth({a})"
    return f"{chain}[{label}]"


def apply_watermark(
    src: str | Path, logo_path: str | Path, out_path: str | Path,
    logo_width: int = 220, logo_x: int = 40, logo_y: int = 40, logo_rotate: float = 0.0,
    log: RunLog | None = None,
) -> None:
    filter_complex = ";".join([
        _scale_rotate_filter(1, "logo", logo_width, logo_rotate),
        f"[0:v][logo]overlay=x={logo_x}:y={logo_y}[outv]",
    ])
    cmd = [
        "ffmpeg", "-y",
        "-i", str(src), "-i", str(logo_path),
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "0:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        str(out_path),
    ]
    run(cmd, log)


def extract_combined_audio(sources: list[str | Path], out_path: str | Path, log: RunLog | None = None) -> None:
    """Extracts and concatenates just the audio tracks of one or more source
    videos — used for speech-to-text, which doesn't need the (expensive)
    video re-encode that the full render pipeline does."""
    cmd = ["ffmpeg", "-y"]
    for s in sources:
        cmd += ["-i", str(s)]
    if len(sources) == 1:
        cmd += ["-vn", "-c:a", "pcm_s16le", "-ar", "16000", "-ac", "1", str(out_path)]
        run(cmd, log)
        return
    parts = [f"[{i}:a]aformat=sample_rates=16000:channel_layouts=mono[a{i}]" for i in range(len(sources))]
    labels = "".join(f"[a{i}]" for i in range(len(sources)))
    filter_complex = ";".join(parts) + f";{labels}concat=n={len(sources)}:v=0:a=1[aout]"
    cmd += ["-filter_complex", filter_complex, "-map", "[aout]", "-c:a", "pcm_s16le", str(out_path)]
    run(cmd, log)


def mix_audio(video_in: str | Path, original_volume: float, extra_tracks: list[tuple[str, float, bool]], out_path: str | Path, log: RunLog | None = None) -> None:
    """Mixes the video's own audio (at `original_volume`) with any number of
    `extra_tracks` — each (audio_path, volume, loop).  Always extends the
    video stream by cloning the last frame (30s buffer) then trims to the
    target duration so the video never freezes or ends before audio."""
    video_dur = probe_duration(video_in)

    max_audio_dur = 0.0
    for path, _, loop in extra_tracks:
        if not loop:
            try:
                max_audio_dur = max(max_audio_dur, probe_duration(path))
            except FfmpegError:
                pass
    target_dur = max(video_dur, max_audio_dur)

    cmd = ["ffmpeg", "-y", "-i", str(video_in)]
    for path, _, loop in extra_tracks:
        if loop:
            cmd += ["-stream_loop", "-1"]
        cmd += ["-i", str(path)]

    n_inputs = 1 + len(extra_tracks)
    filter_parts = [
        "[0:v]tpad=stop_mode=clone:stop_duration=30[vout]",
        f"[0:a]volume={original_volume}[a0]",
    ]
    labels = ["[a0]"]
    for idx, (_, volume, _) in enumerate(extra_tracks, start=1):
        out_label = f"a{idx}"
        filter_parts.append(f"[{idx}:a]volume={volume}[{out_label}]")
        labels.append(f"[{out_label}]")
    filter_parts.append(f"{''.join(labels)}amix=inputs={n_inputs}:duration=longest:dropout_transition=0:normalize=0[aout]")

    cmd += ["-filter_complex", ";".join(filter_parts)]
    cmd += ["-map", "[vout]", "-map", "[aout]"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    cmd += ["-t", str(target_dur)]
    cmd += [str(out_path)]
    run(cmd, log)
