# -*- coding: utf-8 -*-
"""Render pipeline: turns a Project's timeline into a single output video.

Order of operations (mirrors the video-brand-kit skill's own notes on
sequencing — grade once, uniformly, after segment replacement, before
branded overlays are drawn on top):

1. Split the base source into segments at each "segment"-kind item (PiP).
   PiP segments are rendered via core.effects.pip_circle straight from the
   ORIGINAL source (ungraded); normal segments are trimmed+normalized.
2. Concatenate all segments back into one full-duration timeline.
3. Apply the brand grade (color + optional skin smoothing) once, to the
   whole assembled timeline.
4. Composite every "overlay"-kind item (hook, keyword, badge) on top, each
   visible only during its [start, start+duration) window.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Callable

from core import ffmpeg_utils as fu
from core import app_settings as appset
from core import script_parser
from core.effects import EFFECTS
from core.project import Project, TimelineItem, LOGO_BASE_WIDTH
from core.script_parser import Scene

ProgressFn = Callable[[str], None]


def _words_to_scene_durations(
    words: list[dict], scenes: list[Scene], total_duration: float,
) -> list[float]:
    """Map a list of timed words to scenes, returning per-scene durations
    that include the pause/gap between consecutive scenes."""
    n = len(scenes)
    scene_word_counts = [max(1, len(s.narration.split())) for s in scenes]
    total_scene_words = sum(scene_word_counts)
    total_words = len(words)

    scene_starts: list[float] = []
    idx = 0
    for i in range(n):
        scene_starts.append(words[idx]["start"] if idx < total_words else total_duration)
        share = round(total_words * scene_word_counts[i] / total_scene_words)
        share = max(1, share)
        end_idx = min(idx + share, total_words)
        if i == n - 1:
            end_idx = total_words
        idx = end_idx

    durations: list[float] = []
    for i in range(n):
        if i < n - 1:
            dur = scene_starts[i + 1] - scene_starts[i]
        else:
            dur = total_duration - scene_starts[i]
        durations.append(max(0.1, dur))
    return durations


def _speech_scene_durations(
    voiceover_path: Path, scenes: list[Scene], on_progress: ProgressFn,
) -> list[float] | None:
    """Transcribe voiceover with Whisper and map words to scenes for accurate
    cut timing. Returns per-scene durations (including gaps) or None."""
    try:
        from core import stt as stt_pkg
        on_progress("Phân tích giọng nói để khớp nhịp cắt video…")
        words = stt_pkg.PROVIDERS["whisper_local"]["module"].transcribe_words(
            str(voiceover_path), model_size="base",
        )
        if not words or len(words) < len(scenes):
            return None
    except Exception:
        return None
    voice_dur = fu.probe_duration(voiceover_path)
    return _words_to_scene_durations(words, scenes, voice_dur)


def _caption_scene_durations(
    project: Project, scenes: list[Scene],
) -> list[float] | None:
    """Use existing caption word timestamps to determine per-scene durations.
    Avoids re-running Whisper — uses the timestamps from caption generation."""
    caption_items = sorted(
        [i for i in project.items if i.type == "caption"],
        key=lambda i: i.start,
    )
    if not caption_items:
        return None

    words: list[dict] = []
    for c in caption_items:
        for w in c.params.get("words", []):
            words.append({
                "start": c.start + w["start"],
                "end": c.start + w["end"],
            })
    if len(words) < len(scenes):
        return None

    voice_end = words[-1]["end"] + 0.3
    if project.voiceover_path:
        try:
            voice_end = fu.probe_duration(project.voiceover_path)
        except fu.FfmpegError:
            pass
    return _words_to_scene_durations(words, scenes, voice_end)


def _noop(_msg: str) -> None:
    pass


def render(project: Project, on_progress: ProgressFn = _noop) -> tuple[Path, fu.RunLog]:
    sources = project.source_paths
    if not sources:
        raise FileNotFoundError("Chưa có video nguồn cho dự án này.")

    log = fu.RunLog()
    pw, ph = fu.resolution(project.aspect_ratio, project.output_quality)
    segment_items = [i for i in project.sorted_items() if EFFECTS[i.type]["kind"] == "segment"]
    overlay_items = [i for i in project.sorted_items() if EFFECTS[i.type]["kind"] == "overlay"]

    full_script = project.script_text or ""
    if not full_script and project.script_path:
        try:
            full_script = project.script_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    scenes = script_parser.parse_script(full_script)

    with tempfile.TemporaryDirectory(prefix="trumai_render_") as tmp:
        tmp = Path(tmp)

        # 0. Combine source clips — with script-based proportional cutting
        # when a script with scenes is detected.
        if len(sources) == 1:
            source = sources[0]
        elif scenes and len(sources) > 1:
            n = min(len(sources), len(scenes))

            src_durations: list[float] = []
            for src in sources[:n]:
                try:
                    src_durations.append(fu.probe_duration(src))
                except fu.FfmpegError:
                    src_durations.append(0.0)

            voice_dur = 0.0
            if project.voiceover_path:
                try:
                    voice_dur = fu.probe_duration(project.voiceover_path)
                except fu.FfmpegError:
                    pass
            total_src = sum(d for d in src_durations if d > 0)
            target = voice_dur if voice_dur > 0 else total_src

            scene_durs: list[float] | None = None
            if project.voiceover_path and voice_dur > 0:
                scene_durs = _speech_scene_durations(
                    project.voiceover_path, scenes[:n], on_progress,
                )
            if scene_durs is None:
                scene_durs = _caption_scene_durations(project, scenes[:n])

            on_progress(f"Cắt {n} video theo kịch bản → tổng {target:.1f}s…")
            normalized_sources: list[Path] = []
            remaining = target
            for i in range(n):
                if src_durations[i] <= 0:
                    continue
                if scene_durs:
                    use = scene_durs[i]
                else:
                    text_lengths = [max(1, len(scenes[j].narration)) for j in range(n)]
                    total_text = sum(text_lengths)
                    share = target * (text_lengths[i] / total_text)
                    if i == n - 1:
                        share = remaining
                    use = max(0.1, share)
                    use = min(src_durations[i], use)
                clip_dur = min(src_durations[i], use)
                min_dur = use if scene_durs and use > src_durations[i] else 0.0
                norm_path = tmp / f"src_{i:03d}.mp4"
                on_progress(f"Cảnh {i+1}/{n}: {sources[i].name} → {use:.1f}s")
                fu.trim_and_normalize(
                    sources[i], 0.0, clip_dur, norm_path, log,
                    w=pw, h=ph, min_duration=min_dur,
                )
                normalized_sources.append(norm_path)
                remaining -= use

            if not normalized_sources:
                raise FileNotFoundError("Không thể cắt video — tất cả file gốc đều lỗi.")
            if len(normalized_sources) == 1:
                source = normalized_sources[0]
            else:
                on_progress("Ghép các đoạn đã cắt thành 1 timeline…")
                source = tmp / "source_combined.mp4"
                fu.concat_segments(normalized_sources, source, log)
        else:
            on_progress(f"Ghép {len(sources)} video gốc lại thành 1 timeline…")
            normalized_sources = []
            for i, src in enumerate(sources):
                dur = fu.probe_duration(src)
                norm_path = tmp / f"src_{i:03d}.mp4"
                fu.trim_and_normalize(src, 0.0, dur, norm_path, log, w=pw, h=ph)
                normalized_sources.append(norm_path)
            source = tmp / "source_combined.mp4"
            fu.concat_segments(normalized_sources, source, log)

        total_duration = fu.probe_duration(source)

        # 1. Build the segment list covering the whole timeline.
        cursor = 0.0
        segment_paths: list[Path] = []
        bounds: list[tuple[float, float]] = []
        for i, item in enumerate(segment_items):
            start, dur = item.start, item.duration
            end = start + dur
            if start > cursor + 0.01:
                bounds.append((cursor, start - cursor))
            bounds.append((start, dur))
            cursor = end
        if cursor < total_duration - 0.01:
            bounds.append((cursor, total_duration - cursor))
        if not bounds:
            bounds = [(0.0, total_duration)]

        seg_item_by_start = {round(i.start, 3): i for i in segment_items}

        for idx, (seg_start, seg_dur) in enumerate(bounds):
            if seg_dur <= 0.01:
                continue
            out_path = tmp / f"seg_{idx:03d}.mp4"
            item = seg_item_by_start.get(round(seg_start, 3))
            if item is not None:
                on_progress(f"Dựng PiP #{idx+1} ({seg_start:.1f}s → {seg_start+seg_dur:.1f}s)…")
                pip_params = {**item.params, "_w": pw, "_h": ph}
                EFFECTS["pip"]["module"].build(pip_params, str(source), str(out_path), log)
            else:
                on_progress(f"Cắt đoạn gốc #{idx+1} ({seg_start:.1f}s → {seg_start+seg_dur:.1f}s)…")
                fu.trim_and_normalize(source, seg_start, seg_dur, out_path, log, w=pw, h=ph)
            segment_paths.append(out_path)

        # 2. Concat.
        on_progress("Ghép các đoạn lại thành 1 video liền mạch…")
        assembled = tmp / "assembled.mp4"
        if len(segment_paths) == 1:
            assembled = segment_paths[0]
        else:
            fu.concat_segments(segment_paths, assembled, log)

        # 3. Grade.
        on_progress("Áp bảng màu thương hiệu" + (" + làm mịn da…" if project.skin_smooth else "…"))
        graded = tmp / "graded.mp4"
        fu.apply_grade(assembled, graded, project.skin_smooth, project.skin_smooth_strength, log)

        # 4. Overlays.
        overlay_specs: list[tuple[str, float, float]] = []
        if overlay_items:
            on_progress(f"Dựng {len(overlay_items)} lớp hiệu ứng chữ/huy hiệu…")

        caption_items = [i for i in overlay_items if i.type == "caption"]
        uniform_font_size: int | None = None
        if caption_items:
            from core.effects.caption_word import fit_font_size
            max_line_w = int(pw * 0.92)
            base_size = project.caption_font_size
            font_name = project.caption_font_name
            uniform_font_size = base_size
            for ci in caption_items:
                words = ci.params.get("words", [])
                if words:
                    needed = fit_font_size(words, font_name, base_size, max_line_w)
                    uniform_font_size = min(uniform_font_size, needed)

        for item in overlay_items:
            mov_path = tmp / f"ov_{item.id}.mov"
            ov_params = {**item.params, "_w": pw, "_h": ph}
            if item.type == "caption":
                ov_params["_caption_y"] = project.caption_y_position
                ov_params["_font_name"] = project.caption_font_name
                ov_params["_font_size"] = project.caption_font_size
                if uniform_font_size is not None:
                    ov_params["_uniform_font_size"] = uniform_font_size

                from core.effects.caption_word import CAPTION_PRESETS
                preset_key = getattr(project, "caption_preset", "")
                if preset_key and preset_key in CAPTION_PRESETS:
                    ps = CAPTION_PRESETS[preset_key]
                    ov_params["_stroke_width"] = ps["stroke_w"]
                    ov_params["_stroke_color"] = ps["stroke"]
                    ov_params["_text_color"] = ps["text"]
                    ov_params["_highlight_color"] = ps["highlight"]
                    if ps["bg"]:
                        ov_params["_caption_bg_rgba"] = ps["bg"]
                else:
                    _COLOR_MAP = {
                        "Đỏ đậm": (220, 30, 30), "Trắng": (255, 255, 255),
                        "Neon vàng": (255, 240, 0), "Đen": (0, 0, 0),
                        "Cam": (255, 140, 0), "Xanh dương": (30, 120, 255),
                        "Xanh lá": (30, 200, 80), "Tím": (160, 50, 240),
                        "Vàng gold": (218, 165, 32), "Hồng": (255, 80, 150),
                    }
                    ov_params["_stroke_width"] = getattr(project, "caption_stroke_width", 2)
                    stroke_name = getattr(project, "caption_stroke_color", "Đen")
                    ov_params["_stroke_color"] = _COLOR_MAP.get(stroke_name, (0, 0, 0))
                    text_name = getattr(project, "caption_text_color", "Trắng")
                    ov_params["_text_color"] = _COLOR_MAP.get(text_name, (255, 255, 255))
                    hl_name = getattr(project, "caption_highlight_color", "Neon vàng")
                    ov_params["_highlight_color"] = _COLOR_MAP.get(hl_name, (255, 240, 0))

                    bg_name = getattr(project, "caption_bg_color", "Không")
                    if bg_name and bg_name != "Không":
                        bg_rgb = _COLOR_MAP.get(bg_name)
                        if bg_rgb:
                            ov_params["_caption_bg_rgba"] = bg_rgb + (180,)
            EFFECTS[item.type]["module"].build(ov_params, str(mov_path), log)
            overlay_specs.append((str(mov_path), item.start, item.duration))

        on_progress("Ghép các lớp hiệu ứng vào video…")
        final_tmp = tmp / "final.mp4"
        fu.overlay_clips(graded, overlay_specs, final_tmp, log)
        current = final_tmp

        # 5. Watermark (logo).
        # Project logo respects watermark_enabled toggle.
        # Global logo is always applied (user uploaded it for branding).
        logo_path: Path | None = None
        if project.watermark_logo_path:
            if project.watermark_enabled:
                logo_path = project.watermark_logo_path
        else:
            settings_wm = appset.AppSettings.load()
            global_logo = settings_wm.logo_path
            if global_logo and global_logo.exists():
                logo_path = global_logo

        if logo_path:
            on_progress("In watermark logo…")
            watermarked = tmp / "watermarked.mp4"
            fu.apply_watermark(
                current, logo_path, watermarked,
                logo_width=max(1, int(LOGO_BASE_WIDTH * project.watermark_logo_scale / 100)),
                logo_x=project.watermark_logo_x,
                logo_y=project.watermark_logo_y,
                logo_rotate=project.watermark_logo_rotate,
                log=log,
            )
            current = watermarked

        # 6. Audio mixer: original + AI voiceover + background music.
        extra_tracks: list[tuple[str, float, bool]] = []
        if project.voiceover_path:
            extra_tracks.append((str(project.voiceover_path), project.voiceover_volume, False))
        if project.music_path:
            extra_tracks.append((str(project.music_path), project.music_volume, project.music_loop))

        if extra_tracks:
            on_progress("Trộn âm thanh (giọng gốc + lồng tiếng + nhạc nền)…")
            mixed = tmp / "mixed.mp4"
            fu.mix_audio(current, project.original_audio_volume, extra_tracks, mixed, log)
            current = mixed
        elif project.original_audio_volume != 1.0:
            on_progress("Chỉnh âm lượng giọng gốc…")
            mixed = tmp / "mixed.mp4"
            fu.mix_audio(current, project.original_audio_volume, [], mixed, log)
            current = mixed

        # 7. Cover intro — render first frame + text overlay as 0.5s intro clip.
        if project.cover_enabled and project.cover_lines:
            on_progress("Tạo ảnh bìa đầu video…")
            try:
                from PIL import Image as PILImage
                cover_frame = tmp / "cover_frame.jpg"
                fu.extract_first_frame(current, cover_frame)

                bg = PILImage.open(str(cover_frame)).convert("RGBA")
                bg = bg.resize((pw, ph), PILImage.LANCZOS)

                from core.cover_render import draw_cover_text
                for cline in project.cover_lines:
                    draw_cover_text(bg, cline, pw, ph)

                cover_img = tmp / "cover_rendered.jpg"
                bg.convert("RGB").save(str(cover_img), quality=95)

                cover_clip = tmp / "cover_clip.mp4"
                fu.image_to_video(cover_img, project.cover_duration, cover_clip, w=pw, h=ph, log=log)

                on_progress("Ghép ảnh bìa vào đầu video…")
                with_cover = tmp / "with_cover.mp4"
                fu.concat_segments([cover_clip, current], with_cover, log)
                current = with_cover
            except Exception as e:
                on_progress(f"Cảnh báo: không ghép được ảnh bìa — {e}")

        # Persist to the project's renders dir (outside the tempdir before cleanup).
        out_path = project.renders_dir / _next_render_name(project)
        out_path.write_bytes(current.read_bytes())

    on_progress("Hoàn tất!")
    return out_path, log


def _next_render_name(project: Project) -> str:
    existing = list(project.renders_dir.glob("final_*.mp4"))
    return f"final_{len(existing) + 1:02d}.mp4"
