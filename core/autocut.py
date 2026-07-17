# -*- coding: utf-8 -*-
"""Auto-cut: trim and distribute source clips to match a target duration.

Two modes:
  1. Proportional (simple) — each clip gets a share proportional to its
     original duration.
  2. Script-based — each clip is mapped 1:1 to a script scene, and shares
     are proportional to the scene's narration text length.
"""
from __future__ import annotations

from pathlib import Path

from core import ffmpeg_utils as fu
from core.script_parser import Scene


def compute_cuts(
    source_paths: list[Path],
    target_duration: float,
) -> list[tuple[Path, float, float]]:
    if not source_paths or target_duration <= 0:
        return []

    durations = []
    for p in source_paths:
        try:
            durations.append(fu.probe_duration(p))
        except fu.FfmpegError:
            durations.append(0.0)

    total_source = sum(durations)
    if total_source <= 0:
        return []

    cuts: list[tuple[Path, float, float]] = []

    if total_source <= target_duration:
        for p, d in zip(source_paths, durations):
            if d > 0:
                cuts.append((p, 0.0, d))
        return cuts

    remaining_target = target_duration
    remaining_source = total_source

    for p, d in zip(source_paths, durations):
        if d <= 0 or remaining_target <= 0:
            continue
        share = remaining_target * (d / remaining_source)
        use = min(d, share)
        cuts.append((p, 0.0, round(use, 3)))
        remaining_target -= use
        remaining_source -= d

    return cuts


def compute_script_cuts(
    source_paths: list[Path],
    scenes: list[Scene],
    target_duration: float,
) -> list[tuple[Path, float, float]]:
    """Distribute target_duration across clips based on scene narration length."""
    n = min(len(source_paths), len(scenes))
    if n == 0 or target_duration <= 0:
        return []

    text_lengths = [max(1, len(scenes[i].narration)) for i in range(n)]
    total_text = sum(text_lengths)

    durations_src = []
    for i in range(n):
        try:
            durations_src.append(fu.probe_duration(source_paths[i]))
        except fu.FfmpegError:
            durations_src.append(0.0)

    cuts: list[tuple[Path, float, float]] = []
    remaining = target_duration

    for i in range(n):
        if durations_src[i] <= 0:
            continue
        share = target_duration * (text_lengths[i] / total_text)
        use = min(durations_src[i], share)
        if i == n - 1:
            use = min(durations_src[i], remaining)
        cuts.append((source_paths[i], 0.0, round(use, 3)))
        remaining -= use

    return cuts


def apply_autocut(
    project,
    target_duration: float,
    on_progress=None,
    scenes: list[Scene] | None = None,
) -> None:
    from core.project import Project
    proj: Project = project

    if scenes and len(scenes) > 0:
        cuts = compute_script_cuts(proj.source_paths, scenes, target_duration)
    else:
        cuts = compute_cuts(proj.source_paths, target_duration)

    if not cuts:
        return

    new_filenames: list[str] = []
    proj.folder.mkdir(parents=True, exist_ok=True)

    tmp_outputs: list[tuple[Path, Path]] = []
    for i, (src_path, ss, dur) in enumerate(cuts):
        out_name = f"autocut_{i:03d}.mp4"
        tmp_name = f"_tmp_autocut_{i:03d}.mp4"
        out_path = proj.folder / out_name
        tmp_path = proj.folder / tmp_name
        if on_progress:
            on_progress(f"Cắt clip {i+1}/{len(cuts)}: {src_path.name} → {dur:.1f}s")
        w, h = fu.resolution(proj.aspect_ratio, proj.output_quality)
        fu.trim_and_normalize(src_path, ss, dur, tmp_path, w=w, h=h)
        tmp_outputs.append((tmp_path, out_path))
        new_filenames.append(out_name)

    for tmp_path, out_path in tmp_outputs:
        if out_path.exists():
            out_path.unlink()
        tmp_path.rename(out_path)

    proj.source_filenames = new_filenames
    proj.save()
