# -*- coding: utf-8 -*-
"""Trùm AI edit video — entry point.

Single-file Streamlit app organized as a list of tabs (TABS below). To add
a new feature page later: write a `render_xxx(...)` function and add a tab
for it — no other wiring needed. To add a new *effect* (overlay/segment
type) see core/effects/__init__.py; to add a new *TTS provider* see
core/tts/__init__.py.
"""
from __future__ import annotations

import base64
import datetime as dt
from pathlib import Path

import streamlit as st

from core.project import Project, PROJECTS_DIR, LOGO_BASE_WIDTH
from core.effects import EFFECTS, CAPTION_STYLES
from core import ffmpeg_utils as fu
from core import pipeline
from core import app_settings as appset
from core import branding
from core import tts
from core import stt
from core import captions as captions_mod
from core import autocut as autocut_mod
from core import script_parser
from core import telegram_bot as tg
from core.effects.caption_word import AVAILABLE_FONTS
from core.ffmpeg_utils import ASPECT_RATIOS, RESOLUTION_PRESETS

st.set_page_config(page_title="Mina - Auto edit video", page_icon="🎬", layout="wide")

TIMELINE_COLORS = {"hook": "#a855f7", "keyword": "#3b82f6", "badge": "#f59e0b", "pip": "#ef4444", "caption": "#14b8a6"}

PARAM_LABELS = {
    "text": "Nội dung chữ",
    "start": "Bắt đầu tại (giây)",
    "duration": "Thời lượng (giây)",
    "font_size": "Cỡ chữ",
    "center_x": "Vị trí X (tâm)",
    "center_y": "Vị trí Y (tâm)",
    "big_text": "Chữ lớn (nổi bật)",
    "label_text": "Nhãn phụ (nhỏ hơn)",
    "anchor_x": "Vị trí X (góc)",
    "anchor_y": "Vị trí Y (góc)",
    "title": "Tiêu đề",
    "accent": "Dòng phụ (accent)",
    "cx": "Tâm X",
    "cy": "Tâm Y",
    "img_d": "Đường kính khung tròn (px)",
    "ring_t": "Độ dày viền neon",
    "ring_alpha": "Độ đậm viền (0-255)",
    "crop": "Vùng crop khuôn mặt (w:h:x:y)",
}


PREVIEW_MAX_H = 480

_CAP_COLOR_MAP = {
    "Trắng": (255, 255, 255), "Đen": (0, 0, 0),
    "Neon vàng": (255, 240, 0), "Đỏ đậm": (220, 30, 30),
    "Cam": (255, 140, 0), "Xanh dương": (30, 120, 255),
    "Xanh lá": (30, 200, 80), "Tím": (160, 50, 240),
    "Vàng gold": (218, 165, 32), "Hồng": (255, 80, 150),
}


def _preview_thumb(img, max_h: int = PREVIEW_MAX_H):
    """Scale a PIL image down so its height <= max_h, keeping aspect ratio.
    Returns an RGB image safe for st.image."""
    from PIL import Image as _PILImg
    if img.mode == "RGBA":
        bg = _PILImg.new("RGB", img.size, (20, 20, 30))
        bg.paste(img, mask=img.split()[3])
        img = bg
    if img.height <= max_h:
        return img
    ratio = max_h / img.height
    return img.resize((max(1, int(img.width * ratio)), max_h), _PILImg.LANCZOS)


# ----------------------------------------------------------------- styling
def inject_css() -> None:
    st.markdown(
        """
        <style>
        :root {
            --neon: #FFF000;
            --neon-dim: #b3a800;
        }
        .block-container { padding-top: 3.5rem; max-width: 1200px; }

        .tai-header {
            display: flex; align-items: center; justify-content: space-between;
            padding: 14px 22px; border-radius: 16px; margin-bottom: 8px;
            background: linear-gradient(90deg, rgba(255,240,0,0.08), rgba(255,240,0,0.0) 60%);
            border: 1px solid rgba(255,240,0,0.25);
        }
        .tai-header-left { display: flex; align-items: center; gap: 14px; }
        .tai-header-left img { height: 44px; }
        p.tai-header-title {
            font-size: 1.5rem !important; font-weight: 800 !important; margin: 0 !important;
            letter-spacing: -0.02em; line-height: 1.3 !important; color: #fafafa !important;
        }
        p.tai-header-sub {
            font-size: 0.82rem !important; opacity: 0.65; margin: 0 !important; line-height: 1.3 !important;
        }
        .tai-header-right { display: flex; align-items: center; gap: 10px; }
        .tai-header-right img { height: 42px; width: 42px; border-radius: 50%; }
        span.tai-header-user { font-size: 0.85rem !important; font-weight: 600 !important; opacity: 0.9; }

        .tai-badge {
            display: inline-block; padding: 2px 10px; border-radius: 999px;
            font-size: 0.72rem; font-weight: 700; background: rgba(255,240,0,0.15);
            color: var(--neon); border: 1px solid rgba(255,240,0,0.4);
        }

        div[data-testid="stTabs"] button[role="tab"] { font-weight: 600; }

        .tai-project-card {
            border: 1px solid rgba(255,255,255,0.12); border-radius: 14px;
            padding: 12px; transition: border-color 0.15s;
        }
        .tai-project-card:hover { border-color: rgba(255,240,0,0.5); }

        /* Primary buttons use the neon-yellow brand color as background —
           white text on that is low-contrast, so force dark text instead. */
        button[kind="primary"], button[kind="primaryFormSubmit"] {
            color: #14140f !important;
            font-weight: 700 !important;
            border: none !important;
        }
        button[kind="primary"] p, button[kind="primaryFormSubmit"] p {
            color: #14140f !important;
        }

        .stElementContainer:has(.sticky-preview) {
            position: sticky !important;
            top: 3.2rem;
            z-index: 10;
        }
        .sticky-preview {
            background: rgb(14, 17, 23);
            padding: 8px 0 12px 0;
            border-radius: 10px;
        }
        .sticky-preview img {
            max-width: 100%;
            border-radius: 8px;
            display: block;
            margin: 0 auto;
        }
        .sticky-preview .caption {
            text-align: center;
            font-size: 0.78rem;
            opacity: 0.55;
            margin: 6px 0 0 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def render_header(settings: appset.AppSettings) -> None:
    avatar_b64 = _b64(appset.avatar_display_path(settings))
    st.markdown(
        f"""
        <div class="tai-header">
          <div class="tai-header-left">
            <div>
              <p class="tai-header-title">🎬 Mina - Auto edit video</p>
              <p class="tai-header-sub">Biên tập video theo bộ nhận diện thương hiệu — dễ thao tác, kiểm soát từng lựa chọn.</p>
            </div>
          </div>
          <div class="tai-header-right">
            <span class="tai-header-user">{settings.display_name}</span>
            <img src="data:image/png;base64,{avatar_b64}" />
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------- helpers
def param_form(effect_key: str, key_prefix: str) -> dict:
    """Generic form built from an effect module's DEFAULT_PARAMS — this is
    what makes new effect types "just work" in the UI without custom code."""
    defaults = EFFECTS[effect_key]["module"].DEFAULT_PARAMS
    values: dict = {}
    for field, default in defaults.items():
        label = PARAM_LABELS.get(field, field)
        widget_key = f"{key_prefix}_{field}"
        if isinstance(default, bool):
            values[field] = st.checkbox(label, value=default, key=widget_key)
        elif isinstance(default, int):
            values[field] = st.number_input(label, value=default, step=1, key=widget_key)
        elif isinstance(default, float):
            values[field] = st.number_input(label, value=default, step=0.1, format="%.2f", key=widget_key)
        else:
            values[field] = st.text_input(label, value=str(default), key=widget_key)
    return values


def timeline_bar(project: Project, total_duration: float) -> None:
    if total_duration <= 0:
        return
    blocks = []
    for item in project.sorted_items():
        left_pct = max(0.0, min(100.0, item.start / total_duration * 100))
        width_pct = max(0.4, min(100.0 - left_pct, item.duration / total_duration * 100))
        color = TIMELINE_COLORS.get(item.type, "#6b7280")
        label = EFFECTS[item.type]["label"]
        blocks.append(
            f'<div title="{label}: {item.start:.1f}s–{item.start+item.duration:.1f}s" '
            f'style="position:absolute;left:{left_pct}%;width:{width_pct}%;top:2px;bottom:2px;'
            f'background:{color};border-radius:4px;"></div>'
        )
    html = (
        '<div style="position:relative;height:28px;background:#1e293b;border-radius:6px;'
        f'margin:8px 0;">{"".join(blocks)}</div>'
    )
    st.markdown(html, unsafe_allow_html=True)


def pct_to_vol(pct: float) -> float:
    return round(pct / 100.0, 3)


def upload_key(base: str) -> str:
    """Streamlit's file_uploader keeps returning the same file(s) on every
    rerun until its widget key changes — without this, any upload handler
    that runs on `if uploaded is not None` re-processes (and, for handlers
    that append rather than overwrite, re-duplicates) the same file on every
    single interaction anywhere in the app, forever. Call bump_upload_key()
    right after successfully handling an upload to force a fresh widget."""
    counter_key = f"{base}__n"
    return f"{base}__{st.session_state.get(counter_key, 0)}"


def bump_upload_key(base: str) -> None:
    counter_key = f"{base}__n"
    st.session_state[counter_key] = st.session_state.get(counter_key, 0) + 1


# ----------------------------------------------------------------- sidebar
def sidebar_project_picker() -> str | None:
    st.sidebar.markdown("#### 📂 Dự án")
    st.sidebar.caption("Chọn dự án để bắt đầu biên tập.")

    existing = Project.list_all()
    choice = st.sidebar.selectbox("Dự án", ["— Chọn dự án —"] + existing + ["+ Tạo dự án mới"])

    if choice == "+ Tạo dự án mới":
        new_name = st.sidebar.text_input("Tên dự án mới", placeholder="VD: Video tuần 1")
        if st.sidebar.button("Tạo dự án", type="primary", disabled=not new_name.strip()):
            proj = Project.create(new_name.strip())
            st.session_state["project_slug"] = proj.slug
            st.rerun()
    elif choice != "— Chọn dự án —":
        st.session_state["project_slug"] = choice

    return st.session_state.get("project_slug")


def render_resolution_section(project: Project) -> None:
    st.markdown("### 📐 Tỉ lệ & độ phân giải")
    ratio_labels = {
        "16:9": "16:9 — Ngang (YouTube)",
        "9:16": "9:16 — Dọc (TikTok / Reels / Shorts)",
        "1:1": "1:1 — Vuông (Instagram)",
        "4:5": "4:5 — Đứng (Instagram)",
        "4:3": "4:3 — Cổ điển",
    }
    ratio_keys = list(ratio_labels.keys())
    current_idx = ratio_keys.index(project.aspect_ratio) if project.aspect_ratio in ratio_keys else 0

    chosen_ratio = st.selectbox(
        "Tỉ lệ khung hình", ratio_keys,
        format_func=lambda k: ratio_labels[k], index=current_idx, key="aspect_ratio_sel",
    )
    quality_keys = list(RESOLUTION_PRESETS.keys())
    quality_idx = quality_keys.index(project.output_quality) if project.output_quality in quality_keys else 1
    chosen_quality = st.selectbox(
        "Độ phân giải", quality_keys,
        format_func=lambda k: RESOLUTION_PRESETS[k]["label"], index=quality_idx, key="quality_sel",
    )

    changed = False
    if chosen_ratio != project.aspect_ratio:
        project.aspect_ratio = chosen_ratio
        changed = True
    if chosen_quality != project.output_quality:
        project.output_quality = chosen_quality
        changed = True
    if changed:
        project.save()
        st.rerun()

    rw, rh = fu.resolution(chosen_ratio, chosen_quality)
    st.caption(f"Độ phân giải xuất: **{rw} × {rh}**")


def _build_unified_preview(project: Project):
    """Composite preview: video frame + watermark + caption + cover text."""
    from PIL import Image as PILImage, ImageDraw as PILDraw, ImageFont as PILFont

    thumb = project.thumbnail_path()
    if not thumb or not thumb.exists():
        return None

    pw, ph = fu.resolution(project.aspect_ratio, project.output_quality)
    bg = PILImage.open(str(thumb)).convert("RGBA")
    bg = bg.resize((pw, ph), PILImage.LANCZOS)

    if project.watermark_enabled:
        logo_path = project.watermark_logo_path
        if logo_path is None:
            _s = appset.AppSettings.load()
            lp = _s.logo_path
            if lp and lp.exists():
                logo_path = lp
        if logo_path and logo_path.exists():
            logo_img = PILImage.open(str(logo_path)).convert("RGBA")
            lw = max(1, int(LOGO_BASE_WIDTH * project.watermark_logo_scale / 100))
            r = lw / logo_img.width if logo_img.width > 0 else 1
            lh = max(1, int(logo_img.height * r))
            logo_img = logo_img.resize((lw, lh), PILImage.LANCZOS)
            if abs(project.watermark_logo_rotate) > 0.1:
                logo_img = logo_img.rotate(-project.watermark_logo_rotate, expand=True, resample=PILImage.BICUBIC)
            px = max(0, min(project.watermark_logo_x, pw - 1))
            py = max(0, min(project.watermark_logo_y, ph - 1))
            bg.alpha_composite(logo_img, (px, py))

    caption_items = [i for i in project.items if i.type == "caption"]
    if caption_items:
        try:
            from core.effects.caption_word import _font_path, CAPTION_PRESETS, PAD_H, PAD_V, RADIUS
            cap_font = project.caption_font_name
            cap_size = project.caption_font_size
            cap_y = project.caption_y_position
            sample_text = "Xem trước phụ đề"
            font = PILFont.truetype(_font_path(cap_font), cap_size)
            bbox = PILDraw.Draw(bg).textbbox((0, 0), sample_text, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

            preset_key = getattr(project, "caption_preset", "")
            if preset_key and preset_key in CAPTION_PRESETS:
                ps = CAPTION_PRESETS[preset_key]
                hl_rgb = ps["highlight"]
                sw = ps["stroke_w"]
                s_rgb = ps["stroke"]
                plate_fill = ps["bg"] if ps["bg"] else (12, 12, 12, 165)
            else:
                hl_rgb = _CAP_COLOR_MAP.get(getattr(project, "caption_highlight_color", "Neon vàng"), (255, 240, 0))
                sw = getattr(project, "caption_stroke_width", 2)
                s_rgb = _CAP_COLOR_MAP.get(getattr(project, "caption_stroke_color", "Đen"), (0, 0, 0))
                plate_fill = (12, 12, 12, 165)
                bg_name = getattr(project, "caption_bg_color", "Không")
                if bg_name and bg_name != "Không":
                    bg_rgb = _CAP_COLOR_MAP.get(bg_name, (12, 12, 12))
                    plate_fill = bg_rgb + (180,)

            ep = sw * 2
            plate = PILImage.new("RGBA", (tw + PAD_H * 2 + ep, th + PAD_V * 2 + ep), (0, 0, 0, 0))
            pd = PILDraw.Draw(plate)
            pd.rounded_rectangle([0, 0, plate.width - 1, plate.height - 1], radius=RADIUS, fill=plate_fill)
            pd.text(
                (PAD_H + sw - bbox[0], PAD_V + sw - bbox[1]),
                sample_text, font=font, fill=hl_rgb + (255,),
                stroke_width=sw, stroke_fill=s_rgb + (255,) if sw > 0 else None,
            )
            cx = pw // 2
            cy = int(ph * cap_y)
            bg.alpha_composite(plate, (max(0, int(cx - plate.width / 2)), max(0, int(cy - plate.height / 2))))
        except Exception:
            pass

    cover_lines = st.session_state.get("cover_lines") or getattr(project, "cover_lines", None)
    if cover_lines and getattr(project, "cover_enabled", False):
        from core.cover_render import draw_cover_text as _dcv
        for line in cover_lines:
            _dcv(bg, line, pw, ph)

    return bg


def render_unified_preview(project: Project) -> None:
    if not project.source_paths:
        return
    try:
        img = _build_unified_preview(project)
        if img:
            import io as _io

            pct = st.session_state.get("preview_size_pct", 100)
            thumb = _preview_thumb(img, max_h=600)
            if thumb.mode == "RGBA":
                from PIL import Image as _PI
                bg = _PI.new("RGB", thumb.size, (14, 17, 23))
                bg.paste(thumb, mask=thumb.split()[3])
                thumb = bg
            buf = _io.BytesIO()
            thumb.save(buf, format="JPEG", quality=85)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            st.markdown(
                f'<div class="sticky-preview">'
                f'<img src="data:image/jpeg;base64,{b64}"'
                f' style="width:{pct}%;">'
                f'<p class="caption">Preview tổng hợp</p>'
                f'</div>',
                unsafe_allow_html=True,
            )
            st.slider(
                "Cỡ preview",
                min_value=30, max_value=100, value=pct, step=5,
                key="preview_size_pct",
                format="%d%%",
            )
    except Exception:
        pass


# ----------------------------------------------------------------- tab: editor
def tab_editor(project: Project) -> None:
    st.subheader(f"Dự án: {project.name}")

    main_col, side_col = st.columns([2, 1], gap="large")
    with side_col:
        render_unified_preview(project)
        st.divider()
        render_resolution_section(project)
        st.divider()
        render_watermark_section(project)
        st.divider()
        render_cover_image_section(project)
        st.divider()
        render_music_section(project)

    with main_col:
        _render_editor_main(project)


def _render_editor_main(project: Project) -> None:
    st.markdown("#### 🎬 Video gốc")
    st.caption("Tải lên một hoặc nhiều video — khi render, chúng được ghép nối theo đúng thứ tự liệt kê dưới đây.")
    uploaded_files = st.file_uploader(
        "Video gốc (có thể chọn nhiều file cùng lúc)", type=["mp4", "mov", "mkv"],
        accept_multiple_files=True, key=upload_key("source_upload"),
    )
    if uploaded_files:
        added = 0
        for uf in uploaded_files:
            ext = Path(uf.name).suffix or ".mp4"
            dest = project.folder
            dest.mkdir(parents=True, exist_ok=True)
            idx = len(project.source_filenames) + added
            out_path = dest / f"source_{idx:02d}{ext}"
            out_path.write_bytes(uf.getbuffer())
            project.add_source(out_path.name)
            added += 1
        project.save()
        bump_upload_key("source_upload")
        st.success(f"Đã thêm {added} video.")
        st.rerun()

    total_duration = 0.0
    if project.source_paths:
        total_duration = project.total_source_duration()
        st.caption(f"📼 {len(project.source_paths)} video gốc · tổng thời lượng ghép: **{total_duration:.1f}s**")
        for i, sp in enumerate(project.source_paths):
            row = st.columns([6, 1, 1, 1])
            row[0].write(f"**{i+1}.** {sp.name}")
            if row[1].button("⬆️", key=f"src_up_{i}", disabled=i == 0):
                fl = project.source_filenames
                fl[i - 1], fl[i] = fl[i], fl[i - 1]
                project.save()
                st.rerun()
            if row[2].button("⬇️", key=f"src_down_{i}", disabled=i == len(project.source_paths) - 1):
                fl = project.source_filenames
                fl[i], fl[i + 1] = fl[i + 1], fl[i]
                project.save()
                st.rerun()
            if row[3].button("🗑️", key=f"src_del_{i}"):
                project.remove_source(sp.name)
                project.save()
                st.rerun()
        if st.button("🗑️ Xóa toàn bộ video", key="del_all_sources"):
            for sp in list(project.source_paths):
                sp.unlink(missing_ok=True)
            project.source_filenames.clear()
            project.save()
            st.rerun()
        with st.expander("👁️ Xem trước từng video"):
            for sp in project.source_paths:
                st.caption(sp.name)
                st.video(str(sp))
    else:
        st.warning("Chưa có video nguồn — tải lên ở trên để bắt đầu.")

    st.divider()
    render_script_section(project)

    st.divider()
    render_autocaption_section(project)

    st.divider()
    render_voiceover_section(project)

    st.divider()
    render_autocut_section(project)

    st.divider()
    render_volume_section(project)

    st.divider()
    render_export_section(project)


def _get_script_text(project: Project) -> str:
    if project.script_text:
        return project.script_text
    if project.script_path and project.script_path.suffix.lower() in (".txt", ".md"):
        return project.script_path.read_text(encoding="utf-8", errors="replace")
    return ""


def render_script_section(project: Project) -> None:
    st.markdown("### 📜 Kịch bản edit")
    st.caption(
        "Dán hoặc tải kịch bản theo format cảnh (Cảnh 1: \"lời thoại\", Prompt, Style Lock, Scene). "
        "Hệ thống sẽ phân tích cảnh và ghép với video tương ứng."
    )

    uploaded_script = st.file_uploader(
        "Tải file kịch bản (txt, md)", type=["txt", "md"], key=upload_key("script_upload")
    )
    if uploaded_script is not None:
        ext = Path(uploaded_script.name).suffix or ".txt"
        out_path = project.folder / f"script{ext}"
        project.folder.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(uploaded_script.getbuffer())
        project.script_filename = out_path.name
        raw_text = uploaded_script.getvalue().decode("utf-8", errors="replace")
        if raw_text.strip():
            project.script_text = raw_text
        project.save()
        bump_upload_key("script_upload")
        st.success(f"Đã lưu kịch bản: {out_path.name}")
        st.rerun()

    text = st.text_area(
        "…hoặc dán kịch bản trực tiếp", value=project.script_text, height=160, key="script_text_input",
        placeholder='Cảnh 1: "Lời thoại cảnh đầu tiên"\nPrompt:\nMô tả hình ảnh...\n\nCảnh 2: "Lời thoại cảnh hai"',
    )
    if st.button("💾 Lưu kịch bản"):
        project.script_text = text
        project.save()
        st.success("Đã lưu.")

    if project.script_path:
        st.caption(f"📎 File đính kèm: {project.script_path.name}")
        if st.button("🗑️ Xóa file kịch bản"):
            project.script_path.unlink(missing_ok=True)
            project.script_filename = None
            project.save()
            st.rerun()

    full_text = _get_script_text(project)
    scenes = script_parser.parse_script(full_text)
    if scenes:
        st.markdown(f"**Phân tích kịch bản: {len(scenes)} cảnh**")
        n_videos = len(project.source_filenames)
        if n_videos < len(scenes):
            st.warning(f"Có {len(scenes)} cảnh nhưng chỉ {n_videos} video — cần tải thêm {len(scenes) - n_videos} video.")
        elif n_videos > len(scenes):
            st.info(f"Có {n_videos} video cho {len(scenes)} cảnh — {n_videos - len(scenes)} video dư sẽ không dùng.")

        for i, scene in enumerate(scenes):
            vid_name = project.source_filenames[i] if i < n_videos else "⚠️ Chưa có video"
            with st.expander(f"Cảnh {scene.index} → {vid_name}", expanded=False):
                st.markdown(f"**Lời thoại:** {scene.narration}")
                if scene.prompt:
                    st.markdown(f"**Prompt:** {scene.prompt}")
                if scene.style:
                    st.markdown(f"**Style:** {scene.style}")
                if scene.description:
                    st.markdown(f"**Mô tả:** {scene.description}")


def render_autocaption_section(project: Project) -> None:
    st.markdown("### 📝 Phụ đề tự động")
    st.caption("Tự nhận diện giọng nói rồi tạo phụ đề động theo từng từ — chọn 1 kiểu bên dưới, giống thư viện caption của CapCut.")

    style_keys = list(CAPTION_STYLES.keys())
    if "caption_style_choice" not in st.session_state:
        st.session_state["caption_style_choice"] = project.captions_style or style_keys[0]

    cols = st.columns(len(style_keys))
    for i, sk in enumerate(style_keys):
        with cols[i]:
            selected = st.session_state["caption_style_choice"] == sk
            if st.button(
                ("✅ " if selected else "") + CAPTION_STYLES[sk]["label"],
                key=f"cap_style_{sk}", type="primary" if selected else "secondary", use_container_width=True,
            ):
                st.session_state["caption_style_choice"] = sk
                st.rerun()

    chosen_style = st.session_state["caption_style_choice"]
    st.caption(CAPTION_STYLES[chosen_style]["help"])

    whisper_mod = stt.PROVIDERS["whisper_local"]["module"]
    model_size = st.selectbox(
        "Độ chính xác Whisper", whisper_mod.MODEL_SIZES,
        index=whisper_mod.MODEL_SIZES.index(whisper_mod.DEFAULT_MODEL_SIZE),
        help="Model lớn hơn chính xác hơn nhưng chậm hơn, tải nặng hơn ở lần dùng đầu tiên.",
        key="caption_model_size",
    )

    from core.effects.caption_word import CAPTION_PRESETS, _font_path, WORD_GAP, PAD_H, PAD_V, RADIUS

    if "cap_preset_sel" not in st.session_state:
        st.session_state["cap_preset_sel"] = project.caption_preset or ""

    with st.expander("🎨 Style phụ đề có sẵn", expanded=False):
        preset_keys = list(CAPTION_PRESETS.keys())
        n_cols = 4
        rows = [preset_keys[i:i + n_cols] for i in range(0, len(preset_keys), n_cols)]
        for row_keys in rows:
            cols = st.columns(n_cols)
            for ci, pk in enumerate(row_keys):
                ps = CAPTION_PRESETS[pk]
                with cols[ci]:
                    try:
                        from PIL import Image as PILImage, ImageDraw as PILDraw, ImageFont as PILFont
                        chip = PILImage.new("RGBA", (200, 50), (30, 30, 30, 255))
                        cd = PILDraw.Draw(chip)
                        if ps["bg"]:
                            cd.rounded_rectangle([0, 0, 199, 49], radius=8, fill=ps["bg"])
                        chip_font = PILFont.truetype(_font_path("segoeuib"), 22)
                        cd.text(
                            (12, 10), ps["label"], font=chip_font,
                            fill=ps["text"] + (255,),
                            stroke_width=ps["stroke_w"],
                            stroke_fill=ps["stroke"] + (255,) if ps["stroke_w"] > 0 else None,
                        )
                        st.image(chip, use_container_width=True)
                    except Exception:
                        st.write(ps["label"])
                    is_active = st.session_state["cap_preset_sel"] == pk
                    if st.button(
                        "✅ Đang chọn" if is_active else "Chọn",
                        key=f"cap_preset_{pk}",
                        type="primary" if is_active else "secondary",
                        use_container_width=True,
                    ):
                        st.session_state["cap_preset_sel"] = "" if is_active else pk
                        st.rerun()

    cap_preset = st.session_state["cap_preset_sel"]

    st.markdown("##### Tùy chỉnh phụ đề")
    font_keys = list(AVAILABLE_FONTS.keys())
    cur_font_idx = font_keys.index(project.caption_font_name) if project.caption_font_name in font_keys else 0
    cap_col1, cap_col2, cap_col3 = st.columns(3)
    with cap_col1:
        cap_font = st.selectbox(
            "Font chữ", font_keys, index=cur_font_idx,
            format_func=lambda k: AVAILABLE_FONTS[k]["label"],
            key="cap_font_sel",
        )
    with cap_col2:
        cap_size = st.number_input("Cỡ chữ", min_value=16, max_value=120, value=project.caption_font_size, step=2, key="cap_font_size")
    with cap_col3:
        cap_y = st.slider("Vị trí Y (%)", 0.0, 1.0, value=project.caption_y_position, step=0.01, key="cap_y_pos",
                          help="0.0 = đầu video, 1.0 = cuối video. Mặc định 0.87 (gần cuối).")

    _cap_color_keys = list(_CAP_COLOR_MAP.keys())

    if not cap_preset:
        col_s1, col_s2 = st.columns(2)
        with col_s1:
            cap_stroke_w = st.number_input("Độ dày viền", min_value=0, max_value=10, value=project.caption_stroke_width, step=1, key="cap_stroke_w")
        with col_s2:
            stroke_idx = _cap_color_keys.index(project.caption_stroke_color) if project.caption_stroke_color in _cap_color_keys else 1
            cap_stroke_color = st.selectbox("Màu viền", _cap_color_keys, index=stroke_idx, key="cap_stroke_color_sel")

        col_t1, col_t2 = st.columns(2)
        with col_t1:
            text_idx = _cap_color_keys.index(project.caption_text_color) if project.caption_text_color in _cap_color_keys else 0
            cap_text_color = st.selectbox("Màu chữ", _cap_color_keys, index=text_idx, key="cap_text_color_sel")
        with col_t2:
            hl_idx = _cap_color_keys.index(project.caption_highlight_color) if project.caption_highlight_color in _cap_color_keys else 2
            cap_hl_color = st.selectbox("Màu highlight", _cap_color_keys, index=hl_idx, key="cap_hl_color_sel")

        cap_bg_options = ["Không"] + _cap_color_keys
        cap_bg_cur = 0
        if hasattr(project, "caption_bg_color") and project.caption_bg_color in cap_bg_options:
            cap_bg_cur = cap_bg_options.index(project.caption_bg_color)
        cap_bg_color = st.selectbox("Nền chữ phụ đề", cap_bg_options, index=cap_bg_cur, key="cap_bg_color")
    else:
        ps = CAPTION_PRESETS[cap_preset]
        st.info(f"Đang dùng preset: **{ps['label']}** — bỏ chọn preset để tùy chỉnh màu thủ công.")
        cap_stroke_w = ps["stroke_w"]
        cap_stroke_color = "Đen"
        cap_text_color = "Trắng"
        cap_hl_color = "Neon vàng"
        cap_bg_color = "Không"

    if st.button("💾 Lưu tùy chỉnh phụ đề"):
        project.caption_font_name = cap_font
        project.caption_font_size = cap_size
        project.caption_y_position = cap_y
        project.caption_preset = cap_preset
        if not cap_preset:
            project.caption_stroke_width = cap_stroke_w
            project.caption_stroke_color = cap_stroke_color
            project.caption_text_color = cap_text_color
            project.caption_highlight_color = cap_hl_color
            project.caption_bg_color = cap_bg_color
        project.save()
        st.success("Đã lưu.")

    col_a, col_b = st.columns(2)
    with col_a:
        can_generate = bool(project.source_paths or project.voiceover_path)
        if st.button("📝 Tạo phụ đề tự động", type="primary", disabled=not can_generate):
            status = st.empty()
            try:
                with st.spinner("Đang tạo phụ đề…"):
                    n = captions_mod.generate_captions(project, chosen_style, model_size, on_progress=status.info)
                st.success(f"Đã tạo {n} cụm phụ đề.")
                st.rerun()
            except (stt.STTError, FileNotFoundError) as e:
                status.error(str(e))
    with col_b:
        n_captions = len([i for i in project.items if i.type == "caption"])
        if n_captions and st.button(f"🗑️ Xóa {n_captions} phụ đề hiện tại"):
            project.clear_captions()
            project.captions_style = ""
            project.save()
            st.rerun()


def render_voiceover_section(project: Project) -> None:
    st.markdown("### 🎙️ Giọng nói AI")
    settings = appset.AppSettings.load()

    provider_labels = {k: v["label"] for k, v in tts.PROVIDERS.items()}
    provider = st.selectbox("Nhà cung cấp", list(provider_labels.keys()), format_func=lambda k: provider_labels[k], key="vo_provider")
    st.caption(tts.PROVIDERS[provider]["help"])

    voices = tts.PROVIDERS[provider]["module"].VOICES
    voice_id = st.selectbox("Giọng đọc", list(voices.keys()), format_func=lambda k: voices[k], key="vo_voice")
    custom_voice_id = st.text_input("Voice ID tùy chỉnh (bỏ trống để dùng lựa chọn ở trên)", value="", key="vo_custom_voice")

    full_text = _get_script_text(project)
    scenes = script_parser.parse_script(full_text)
    default_vo_text = ""
    if scenes:
        default_vo_text = script_parser.scenes_to_narration(scenes)
        st.caption(f"📜 Đã phát hiện {len(scenes)} cảnh trong kịch bản — lời thoại được điền tự động bên dưới.")

    script = st.text_area(
        "Kịch bản lồng tiếng", height=100, key="vo_script",
        placeholder="Nhập nội dung muốn đọc…",
        value=default_vo_text if default_vo_text else "",
    )

    col_a, col_b = st.columns([1, 1])
    with col_a:
        if st.button("🎙️ Tạo giọng nói", type="primary", disabled=not script.strip()):
            try:
                out_path = project.folder / "voiceover.mp3"
                project.folder.mkdir(parents=True, exist_ok=True)
                with st.spinner("Đang tạo giọng nói…"):
                    module = tts.PROVIDERS[provider]["module"]
                    module.synthesize(settings, script.strip(), custom_voice_id.strip() or voice_id, str(out_path))
                project.voiceover = {
                    "provider": provider,
                    "voice_id": custom_voice_id.strip() or voice_id,
                    "script": script.strip(),
                    "filename": out_path.name,
                }
                project.save()
                st.success("Đã tạo giọng nói.")
                st.rerun()
            except tts.TTSError as e:
                st.error(str(e))

    st.markdown("###### … hoặc tải sẵn 1 file audio lồng tiếng")
    uploaded_audio = st.file_uploader("Tải audio (mp3/wav/m4a)", type=["mp3", "wav", "m4a"], key=upload_key("vo_upload"))
    if uploaded_audio is not None:
        ext = Path(uploaded_audio.name).suffix or ".mp3"
        out_path = project.folder / f"voiceover{ext}"
        project.folder.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(uploaded_audio.getbuffer())
        project.voiceover = {"provider": "upload", "voice_id": "", "script": "", "filename": out_path.name}
        project.save()
        bump_upload_key("vo_upload")
        st.success("Đã lưu audio lồng tiếng.")
        st.rerun()

    if project.voiceover_path:
        with col_b:
            if st.button("🗑️ Xóa giọng nói hiện tại"):
                project.voiceover_path.unlink(missing_ok=True)
                project.voiceover = None
                project.save()
                st.rerun()
        st.audio(str(project.voiceover_path))
        provider_key = project.voiceover.get("provider", "upload")
        if provider_key in tts.PROVIDERS:
            st.caption(f"Đang dùng: {tts.PROVIDERS[provider_key]['label']} — giọng {project.voiceover['voice_id']}")
        else:
            st.caption("Đang dùng: audio tải lên")


def render_autocut_section(project: Project) -> None:
    st.markdown("### ✂️ Cắt tự động khớp voice")

    has_sources = bool(project.source_paths)
    has_voice = project.voiceover_path is not None
    full_text = _get_script_text(project)
    scenes = script_parser.parse_script(full_text)
    has_script = len(scenes) > 0

    if not has_sources:
        st.warning("Cần tải video gốc lên trước.")
        return

    if has_voice:
        try:
            voice_dur = fu.probe_duration(project.voiceover_path)
        except fu.FfmpegError:
            voice_dur = 0.0
    else:
        voice_dur = 0.0

    if has_script and has_voice and voice_dur > 0:
        st.info(
            f"Chế độ: **Cắt theo kịch bản** · {len(scenes)} cảnh · {len(project.source_paths)} video · "
            f"voice: **{voice_dur:.1f}s** · tổng gốc: **{project.total_source_duration():.1f}s**"
        )
        st.caption("Phân bổ thời lượng mỗi video theo độ dài lời thoại của từng cảnh trong kịch bản.")
    elif has_voice and voice_dur > 0:
        st.info(
            f"Chế độ: **Cắt tỉ lệ** · {len(project.source_paths)} video · "
            f"voice: **{voice_dur:.1f}s** · tổng gốc: **{project.total_source_duration():.1f}s**"
        )
        st.caption("Phân bổ thời lượng đều theo tỉ lệ gốc vì không có kịch bản cảnh.")
    else:
        st.info("Chưa có voice — tạo giọng nói AI hoặc tải audio ở mục 🎙️ Giọng nói AI bên trên.")

    can_cut = has_sources and has_voice and voice_dur > 0
    btn_label = "✂️ Cắt theo kịch bản" if has_script else "✂️ Cắt tự động"
    if st.button(btn_label, type="primary", disabled=not can_cut):
        status = st.empty()
        try:
            with st.spinner("Đang cắt tự động…"):
                autocut_mod.apply_autocut(
                    project, voice_dur,
                    on_progress=status.info,
                    scenes=scenes if has_script else None,
                )
            status.success(f"Đã cắt {len(project.source_filenames)} clip khớp {voice_dur:.1f}s voice.")
            st.rerun()
        except fu.FfmpegError as e:
            status.error(f"Lỗi ffmpeg: {e.stderr[-500:]}")
        except Exception as e:  # noqa: BLE001
            status.error(f"Lỗi: {e}")


def render_music_section(project: Project) -> None:
    st.markdown("### 🎵 Nhạc nền")

    library = appset.list_music_library()

    with st.expander("📚 Thư viện nhạc nền", expanded=not bool(project.music_path)):
        if library:
            lib_names = [p.stem for p in library]
            current_idx = 0
            if project.music_path:
                for idx, p in enumerate(library):
                    if p.name == project.music_path.name or p.stem == project.music_path.stem:
                        current_idx = idx + 1
                        break
            options = ["— Chưa chọn —"] + lib_names
            chosen = st.selectbox("Chọn nhạc từ thư viện", options, index=current_idx, key="music_lib_select")
            if chosen != "— Chưa chọn —":
                sel_idx = lib_names.index(chosen)
                sel_path = library[sel_idx]
                st.audio(str(sel_path))
                if st.button("✅ Dùng bản nhạc này", key="use_lib_music"):
                    import shutil
                    dest = project.folder / sel_path.name
                    project.folder.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(sel_path, dest)
                    project.music_filename = dest.name
                    project.save()
                    st.rerun()
        else:
            st.caption("Thư viện trống — tải nhạc lên bên dưới để lưu vào thư viện.")

        st.divider()
        st.caption("Tải nhạc mới vào thư viện")
        lib_upload = st.file_uploader("Tải nhạc (mp3/wav/m4a)", type=["mp3", "wav", "m4a"],
                                       key=upload_key("music_lib_upload"), accept_multiple_files=True)
        if lib_upload:
            for f in lib_upload:
                appset.add_music_to_library(f.name, f.getbuffer())
            bump_upload_key("music_lib_upload")
            st.success(f"Đã thêm {len(lib_upload)} bản nhạc vào thư viện.")
            st.rerun()

        if library:
            del_name = st.selectbox("Xóa nhạc khỏi thư viện", ["—"] + [p.name for p in library], key="del_lib_music")
            if del_name != "—" and st.button("🗑️ Xóa khỏi thư viện", key="del_lib_btn"):
                appset.remove_music_from_library(del_name)
                st.rerun()

    uploaded = st.file_uploader("Hoặc tải nhạc nền trực tiếp (mp3/wav)", type=["mp3", "wav", "m4a"],
                                key=upload_key("music_upload"))
    if uploaded is not None:
        ext = Path(uploaded.name).suffix or ".mp3"
        out_path = project.folder / f"music{ext}"
        project.folder.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(uploaded.getbuffer())
        project.music_filename = out_path.name
        project.save()
        bump_upload_key("music_upload")
        appset.add_music_to_library(uploaded.name, out_path.read_bytes())
        st.success(f"Đã lưu nhạc nền + thêm vào thư viện: {out_path.name}")
        st.rerun()

    if project.music_path:
        st.audio(str(project.music_path))
        col1, col2, col3 = st.columns([2, 1, 1])
        with col1:
            vol_pct = st.slider("Âm lượng nhạc nền (%)", 0, 150, value=int(project.music_volume * 100), key="music_vol")
        with col2:
            loop = st.checkbox("Lặp nếu ngắn hơn video", value=project.music_loop, key="music_loop")
        with col3:
            st.write("")
            st.write("")
            if st.button("💾 Lưu"):
                project.music_volume = pct_to_vol(vol_pct)
                project.music_loop = loop
                project.save()
                st.success("Đã lưu.")
            if st.button("🗑️ Xóa nhạc"):
                project.music_path.unlink(missing_ok=True)
                project.music_filename = None
                project.save()
                st.rerun()


def render_volume_section(project: Project) -> None:
    st.markdown("### 🎚️ Âm lượng giọng gốc")
    orig_pct = st.slider("Âm lượng giọng gốc trong video (%)", 0, 150, value=int(project.original_audio_volume * 100), key="orig_vol")
    if st.button("💾 Lưu âm lượng", type="primary", key="save_volume"):
        project.original_audio_volume = pct_to_vol(orig_pct)
        project.save()
        st.success("Đã lưu.")


def render_watermark_section(project: Project) -> None:
    st.markdown("### 🏷️ Watermark logo")
    wm = st.checkbox("In watermark lên video xuất ra", value=project.watermark_enabled, key="watermark_toggle")

    logo_display = project.watermark_logo_path
    if logo_display is None:
        settings_wm = appset.AppSettings.load()
        logo_display = appset.logo_display_path(settings_wm)
    if logo_display and logo_display.exists():
        st.image(str(logo_display), width=120)

    logo_up = st.file_uploader(
        "Tải logo cho dự án này (PNG trong suốt khuyến nghị)", type=["png", "jpg", "jpeg"],
        key=upload_key("wm_logo_up"),
    )
    if logo_up is not None:
        project.folder.mkdir(parents=True, exist_ok=True)
        dest = project.folder / f"logo_wm{Path(logo_up.name).suffix}"
        dest.write_bytes(logo_up.getbuffer())
        project.watermark_logo_filename = dest.name
        project.watermark_enabled = True
        project.save()
        bump_upload_key("wm_logo_up")
        st.rerun()

    st.markdown("##### Transform")
    logo_scale = st.slider("Scale (%)", 10, 300, value=project.watermark_logo_scale, key="wm_logo_scale")
    logo_x = st.number_input("Position X", min_value=-500, max_value=4000, value=project.watermark_logo_x, step=10, key="wm_logo_x")
    logo_y = st.number_input("Position Y", min_value=-500, max_value=4000, value=project.watermark_logo_y, step=10, key="wm_logo_y")
    logo_rotate = st.slider("Rotate (°)", -180.0, 180.0, value=project.watermark_logo_rotate, step=0.5, key="wm_logo_rotate")

    if st.button("💾 Lưu watermark", type="primary", key="save_watermark"):
        project.watermark_enabled = wm
        project.watermark_logo_scale = logo_scale
        project.watermark_logo_x = logo_x
        project.watermark_logo_y = logo_y
        project.watermark_logo_rotate = logo_rotate
        project.save()
        st.success("Đã lưu.")



from core.cover_render import COLOR_PRESETS, draw_cover_text as _draw_cover_text

TEXT_EFFECTS = {
    "none": "Không effect",
    "heavy_stroke": "Viền đậm",
    "shadow": "Bóng đổ",
    "long_shadow": "Bóng dài",
    "3d": "3D nổi",
    "neon": "Neon phát sáng",
    "plate": "Nền chữ",
    "gradient_stroke": "Viền + Gradient",
}




def render_cover_image_section(project: Project) -> None:
    st.markdown("### 🖼️ Tạo ảnh bìa")
    st.caption("Thêm text tùy chỉnh lên thumbnail video — chọn effect giống CapCut để tạo ảnh bìa chuyên nghiệp.")

    if not project.source_paths:
        st.info("Cần có ít nhất 1 video nguồn để tạo ảnh bìa.")
        return

    thumb = project.thumbnail_path()
    if not thumb or not thumb.exists():
        st.warning("Chưa tạo được thumbnail — cần video nguồn hợp lệ.")
        return

    _DEFAULT_COVER = [
        {"text": "TIÊU ĐỀ VIDEO", "font": "impact", "size": 90, "color": "Trắng",
         "x": 50, "y": 45, "stroke": 3, "stroke_color": "Đen", "effect": "3d",
         "line_spacing": 1.2, "text_bg": "Không"},
    ]

    cover_lines: list[dict] = st.session_state.get("cover_lines", _DEFAULT_COVER)
    for ln in cover_lines:
        ln.setdefault("text_bg", "Không")

    templates = appset.list_cover_templates()
    with st.expander("💾 Mẫu ảnh bìa đã lưu", expanded=False):
        if templates:
            tpl_names = [t["name"] for t in templates]
            chosen_tpl = st.selectbox("Chọn mẫu", ["—"] + tpl_names, key="cover_tpl_select")
            if chosen_tpl != "—":
                idx = tpl_names.index(chosen_tpl)
                if st.button("📂 Tải mẫu này", key="load_tpl"):
                    loaded = templates[idx]["lines"]
                    for ln in loaded:
                        ln.setdefault("text_bg", "Không")
                    st.session_state["cover_lines"] = loaded
                    st.rerun()
                if st.button("🗑️ Xóa mẫu", key="del_tpl"):
                    appset.delete_cover_template(templates[idx]["_filename"])
                    st.rerun()
        else:
            st.caption("Chưa có mẫu nào — thiết lập bên dưới rồi bấm 'Lưu mẫu'.")

        tpl_name = st.text_input("Tên mẫu mới", value="", key="cover_tpl_name")
        if st.button("💾 Lưu mẫu hiện tại", key="save_tpl"):
            name = tpl_name.strip() or f"Mẫu {len(templates) + 1}"
            save_lines = [{k: v for k, v in ln.items()} for ln in cover_lines]
            appset.save_cover_template(name, save_lines)
            st.success(f"Đã lưu mẫu: {name}")
            st.rerun()

    for i, line in enumerate(cover_lines):
        first_line = line["text"].split("\n")[0] if line["text"] else ""
        with st.expander(f"Dòng {i+1}: {first_line[:30]}", expanded=(i == 0)):
            c1, c2 = st.columns([3, 1])
            with c1:
                line["text"] = st.text_area("Nội dung (Enter để xuống dòng)", value=line["text"],
                                            height=80, key=f"cov_text_{i}")
            with c2:
                if len(cover_lines) > 1 and st.button("🗑️", key=f"cov_del_{i}"):
                    cover_lines.pop(i)
                    st.session_state["cover_lines"] = cover_lines
                    st.rerun()

            ef1, ef2 = st.columns([2, 1])
            with ef1:
                effect_keys = list(TEXT_EFFECTS.keys())
                cur_eff = effect_keys.index(line.get("effect", "none")) if line.get("effect") in effect_keys else 0
                line["effect"] = st.selectbox(
                    "Effect", effect_keys, index=cur_eff,
                    format_func=lambda k: TEXT_EFFECTS[k],
                    key=f"cov_effect_{i}",
                )
            with ef2:
                line["line_spacing"] = st.slider(
                    "Khoảng cách dòng", 0.8, 2.5,
                    value=float(line.get("line_spacing", 1.2)),
                    step=0.1, key=f"cov_lsp_{i}",
                )

            fc1, fc2 = st.columns(2)
            with fc1:
                font_keys = list(AVAILABLE_FONTS.keys())
                cur_idx = font_keys.index(line["font"]) if line["font"] in font_keys else 2
                line["font"] = st.selectbox("Font", font_keys, index=cur_idx,
                                            format_func=lambda k: AVAILABLE_FONTS[k]["label"],
                                            key=f"cov_font_{i}")
            with fc2:
                line["size"] = st.number_input("Cỡ chữ", 20, 200, value=line["size"], step=5, key=f"cov_size_{i}")
            fc3, fc4 = st.columns(2)
            with fc3:
                color_keys = list(COLOR_PRESETS.keys())
                cur_c = color_keys.index(line["color"]) if line["color"] in color_keys else 0
                line["color"] = st.selectbox("Màu chữ", color_keys, index=cur_c, key=f"cov_color_{i}")
            with fc4:
                bg_options = ["Không"] + list(COLOR_PRESETS.keys())
                cur_bg = bg_options.index(line.get("text_bg", "Không")) if line.get("text_bg") in bg_options else 0
                line["text_bg"] = st.selectbox("Nền chữ", bg_options, index=cur_bg, key=f"cov_tbg_{i}")

            pc1, pc2 = st.columns(2)
            with pc1:
                line["x"] = st.slider("X (%)", 0, 100, value=line["x"], key=f"cov_x_{i}")
            with pc2:
                line["y"] = st.slider("Y (%)", 0, 100, value=line["y"], key=f"cov_y_{i}")
            pc3, pc4 = st.columns(2)
            with pc3:
                line["stroke"] = st.number_input("Viền", 0, 10, value=line["stroke"], key=f"cov_stroke_{i}")
            with pc4:
                stroke_keys = list(COLOR_PRESETS.keys())
                cur_sc = stroke_keys.index(line["stroke_color"]) if line.get("stroke_color") in stroke_keys else 3
                line["stroke_color"] = st.selectbox("Màu viền", stroke_keys, index=cur_sc, key=f"cov_scolor_{i}")

    st.session_state["cover_lines"] = cover_lines

    if st.button("+ Thêm dòng chữ"):
        cover_lines.append({"text": "DÒNG MỚI", "font": "impact", "size": 60, "color": "Trắng",
                            "x": 50, "y": 70, "stroke": 2, "stroke_color": "Đen", "effect": "shadow",
                            "line_spacing": 1.2, "text_bg": "Không"})
        st.session_state["cover_lines"] = cover_lines
        st.rerun()

    st.divider()
    cv_c1, cv_c2, cv_c3 = st.columns([2, 1, 1])
    with cv_c1:
        cover_on = st.checkbox("Ghép ảnh bìa vào đầu video khi render",
                               value=project.cover_enabled, key="cover_enabled")
    with cv_c2:
        cover_dur = st.number_input("Thời lượng (giây)", 0.1, 3.0,
                                     value=project.cover_duration, step=0.1, key="cover_dur")
    with cv_c3:
        if st.button("💾 Lưu cài đặt bìa", key="save_cover_cfg"):
            project.cover_enabled = cover_on
            project.cover_duration = cover_dur
            project.cover_lines = cover_lines
            project.save()
            st.success("Đã lưu cấu hình ảnh bìa.")

    try:
        from PIL import Image as PILImage
        import io

        pw_cv, ph_cv = fu.resolution(project.aspect_ratio, project.output_quality)
        bg = PILImage.open(str(thumb)).convert("RGBA")
        bg = bg.resize((pw_cv, ph_cv), PILImage.LANCZOS)

        settings_cv = appset.AppSettings.load()
        logo_cv = project.watermark_logo_path
        if logo_cv is None:
            lp = settings_cv.logo_path
            if lp and lp.exists():
                logo_cv = lp
        if logo_cv and logo_cv.exists():
            logo_img = PILImage.open(str(logo_cv)).convert("RGBA")
            lw = max(1, int(LOGO_BASE_WIDTH * project.watermark_logo_scale / 100))
            ratio = lw / logo_img.width if logo_img.width > 0 else 1
            lh = max(1, int(logo_img.height * ratio))
            logo_img = logo_img.resize((lw, lh), PILImage.LANCZOS)
            lx = max(0, min(project.watermark_logo_x, pw_cv - 1))
            ly = max(0, min(project.watermark_logo_y, ph_cv - 1))
            bg.alpha_composite(logo_img, (lx, ly))

        for line in cover_lines:
            _draw_cover_text(bg, line, pw_cv, ph_cv)

        buf = io.BytesIO()
        bg.convert("RGB").save(buf, format="JPEG", quality=95)
        cover_bytes = buf.getvalue()
        cv_dl, cv_tg = st.columns(2)
        with cv_dl:
            st.download_button("⬇️ Tải ảnh bìa", data=cover_bytes,
                               file_name=f"{project.slug}_cover.jpg", mime="image/jpeg",
                               use_container_width=True)
        with cv_tg:
            _tg_s = appset.AppSettings.load()
            if _tg_s.telegram_bot_token and _tg_s.telegram_chat_id:
                if st.button("📨 Gửi ảnh bìa qua Telegram", key="tg_send_cover", use_container_width=True):
                    with st.spinner("Đang gửi…"):
                        try:
                            tg.send_photo(
                                _tg_s.telegram_bot_token,
                                _tg_s.telegram_chat_id,
                                cover_bytes,
                                filename=f"{project.slug}_cover.jpg",
                                caption=f"🖼 Ảnh bìa: {project.name}",
                            )
                            st.success("Đã gửi ảnh bìa!")
                        except Exception as e:
                            st.error(f"Lỗi gửi: {e}")
    except Exception as e:
        st.error(f"Lỗi tạo preview: {e}")


def render_export_section(project: Project) -> None:
    st.markdown("### 🚀 Xuất video hoàn chỉnh")
    can_render = bool(project.source_paths)
    if st.button("🚀 Render video hoàn chỉnh", type="primary", disabled=not can_render):
        status_box = st.empty()
        log_box = st.expander("Nhật ký lệnh ffmpeg", expanded=False)

        def on_progress(msg: str) -> None:
            status_box.info(msg)

        try:
            n_captions = len([i for i in project.items if i.type == "caption"])
            if n_captions == 0 and (project.source_paths or project.voiceover_path):
                on_progress("Tự động tạo phụ đề…")
                try:
                    style = project.captions_style or "word_highlight"
                    captions_mod.generate_captions(project, style, "base", on_progress=on_progress)
                except Exception:
                    on_progress("Không thể tạo phụ đề tự động — tiếp tục render không phụ đề…")

            with st.spinner("Đang dựng video…"):
                out_path, log = pipeline.render(project, on_progress=on_progress)
            status_box.success(f"Hoàn tất: {out_path.name}")
            with log_box:
                for entry in log.entries:
                    st.code(entry, language="bash")
            vid_col, dl_col, tg_col = st.columns([3, 1, 1])
            with vid_col:
                st.video(str(out_path))
            with dl_col:
                st.download_button(
                    "⬇️ Tải video về máy",
                    data=out_path.read_bytes(),
                    file_name=out_path.name,
                    mime="video/mp4",
                    use_container_width=True,
                )
            with tg_col:
                _tg_settings = appset.AppSettings.load()
                if _tg_settings.telegram_bot_token and _tg_settings.telegram_chat_id:
                    if st.button("📨 Gửi qua Telegram", key="tg_send_render", use_container_width=True):
                        with st.spinner("Đang gửi video…"):
                            try:
                                file_mb = out_path.stat().st_size / (1024 * 1024)
                                if file_mb > 50:
                                    tg.send_document(
                                        _tg_settings.telegram_bot_token,
                                        _tg_settings.telegram_chat_id,
                                        out_path,
                                        caption=f"🎬 {project.name}",
                                    )
                                else:
                                    tg.send_video(
                                        _tg_settings.telegram_bot_token,
                                        _tg_settings.telegram_chat_id,
                                        out_path,
                                        caption=f"🎬 {project.name}",
                                    )
                                st.success("Đã gửi!")
                            except Exception as e:
                                st.error(f"Lỗi gửi: {e}")
                else:
                    st.caption("⚙️ Cài Telegram trong tab Cài đặt")
        except fu.FfmpegError as e:
            status_box.error("ffmpeg báo lỗi khi render — xem chi tiết bên dưới.")
            st.code(e.stderr[-4000:], language="text")
        except Exception as e:  # noqa: BLE001
            status_box.error(f"Lỗi: {e}")

    prev_renders = sorted(project.renders_dir.glob("final_*.mp4")) if project.folder.exists() else []
    if prev_renders:
        with st.expander(f"📁 Các bản render trước ({len(prev_renders)})"):
            for p in reversed(prev_renders):
                pcol, _ = st.columns([3, 2])
                with pcol:
                    st.caption(p.name)
                    st.video(str(p))


# ----------------------------------------------------------------- tab: gallery
def tab_gallery() -> None:
    st.subheader("📁 Những dự án đã làm")
    slugs = Project.list_all()
    if not slugs:
        st.info("Chưa có dự án nào. Tạo dự án đầu tiên ở thanh bên trái.")
        return

    projects = [Project.load(s) for s in slugs]
    projects.sort(key=lambda p: p.last_modified(), reverse=True)

    cols = st.columns(3)
    for i, proj in enumerate(projects):
        with cols[i % 3]:
            with st.container(border=True):
                thumb = proj.thumbnail_path()
                if thumb:
                    st.image(str(thumb), use_container_width=True)
                else:
                    st.markdown("*(chưa có video nguồn)*")
                st.markdown(f"**{proj.name}**")
                modified = dt.datetime.fromtimestamp(proj.last_modified()).strftime("%d/%m/%Y %H:%M") if proj.last_modified() else "—"
                st.caption(f"Sửa lần cuối: {modified} · {proj.render_count()} bản render · {len(proj.items)} hiệu ứng")
                c1, c2 = st.columns(2)
                with c1:
                    if st.button("Mở", key=f"open_{proj.slug}", use_container_width=True):
                        st.session_state["project_slug"] = proj.slug
                        st.session_state["jump_to_editor"] = True
                        st.rerun()
                with c2:
                    confirm_key = f"confirm_del_{proj.slug}"
                    if st.session_state.get(confirm_key):
                        if st.button("Xác nhận xóa", key=f"del_yes_{proj.slug}", type="primary", use_container_width=True):
                            proj.delete()
                            st.rerun()
                    else:
                        if st.button("🗑️ Xóa", key=f"del_{proj.slug}", use_container_width=True):
                            st.session_state[confirm_key] = True
                            st.rerun()


# ----------------------------------------------------------------- tab: settings
def tab_settings(project: Project | None) -> None:
    settings = appset.AppSettings.load()

    st.subheader("🎨 Thương hiệu")
    st.caption("Logo và ảnh đại diện hiển thị trên giao diện app, và có thể in vào video (bật ở tab Biên tập).")
    col1, col2 = st.columns(2)
    with col1:
        st.image(str(appset.logo_display_path(settings)), width=200)
        logo_up = st.file_uploader("Tải logo mới (nền trong suốt PNG khuyến nghị)", type=["png", "jpg", "jpeg"], key=upload_key("logo_up"))
        if logo_up is not None:
            appset.BRANDING_DIR.mkdir(parents=True, exist_ok=True)
            dest = appset.BRANDING_DIR / f"logo{Path(logo_up.name).suffix}"
            dest.write_bytes(logo_up.getbuffer())
            settings.logo_filename = dest.name
            settings.save()
            bump_upload_key("logo_up")
            st.rerun()
    with col2:
        st.image(str(appset.avatar_display_path(settings)), width=140)
        avatar_up = st.file_uploader("Tải ảnh đại diện mới", type=["png", "jpg", "jpeg"], key=upload_key("avatar_up"))
        if avatar_up is not None:
            appset.BRANDING_DIR.mkdir(parents=True, exist_ok=True)
            raw = appset.BRANDING_DIR / f"_raw_avatar{Path(avatar_up.name).suffix}"
            raw.write_bytes(avatar_up.getbuffer())
            circular = appset.BRANDING_DIR / "avatar.png"
            branding.circularize(raw, circular)
            settings.avatar_filename = circular.name
            settings.save()
            bump_upload_key("avatar_up")
            st.rerun()

    display_name = st.text_input("Tên hiển thị", value=settings.display_name, key="display_name")
    if st.button("💾 Lưu tên hiển thị"):
        settings.display_name = display_name
        settings.save()
        st.success("Đã lưu.")

    st.divider()
    st.subheader("🔌 Kết nối API (giọng nói AI)")
    st.caption("API key được lưu cục bộ trên máy bạn (app_data/settings.json), không gửi đi đâu khác ngoài gọi thẳng tới nhà cung cấp khi bạn bấm Tạo giọng nói.")

    with st.form("api_keys_form"):
        el_key = st.text_input("ElevenLabs API key", value=settings.elevenlabs_api_key, type="password")
        google_key = st.text_input("Google API key", value=settings.google_api_key, type="password")
        mm_key = st.text_input("MiniMax API key", value=settings.minimax_api_key, type="password")
        mm_group = st.text_input("MiniMax Group ID", value=settings.minimax_group_id, type="password")
        if st.form_submit_button("💾 Lưu API key", type="primary"):
            settings.elevenlabs_api_key = el_key
            settings.google_api_key = google_key
            settings.minimax_api_key = mm_key
            settings.minimax_group_id = mm_group
            settings.save()
            st.success("Đã lưu.")

    if project is not None:
        st.divider()
        st.subheader(f"⚙️ Cài đặt màu cho dự án: {project.name}")
        skin = st.checkbox("Làm mịn da nhẹ (skin smoothing)", value=project.skin_smooth)
        strength = st.slider(
            "Mức độ làm mịn", 0.0, 2.0, value=project.skin_smooth_strength, step=0.1,
            help="1.0 = mặc định theo skill gốc (smartblur lt=12). Kéo cao hơn để mịn hơn.",
            disabled=not skin,
        )
        if st.button("💾 Lưu cài đặt màu"):
            project.skin_smooth = skin
            project.skin_smooth_strength = strength
            project.save()
            st.success("Đã lưu.")

    st.divider()
    st.subheader("📨 Kết nối Telegram Bot")
    st.caption("Gửi video/ảnh bìa đã render trực tiếp tới Telegram. Token và Chat ID được lưu cục bộ.")

    with st.form("telegram_form"):
        tg_token = st.text_input("Bot Token", value=settings.telegram_bot_token, type="password",
                                 help="Lấy từ @BotFather trên Telegram")
        tg_chat = st.text_input("Chat ID", value=settings.telegram_chat_id,
                                help="ID của chat/group/channel nhận tin. Bấm 'Tự tìm Chat ID' bên dưới.")
        tg_col1, tg_col2, tg_col3 = st.columns(3)
        with tg_col1:
            save_tg = st.form_submit_button("💾 Lưu cài đặt Telegram", type="primary")
        with tg_col2:
            test_tg = st.form_submit_button("🧪 Gửi tin nhắn thử")
        with tg_col3:
            detect_tg = st.form_submit_button("🔍 Tự tìm Chat ID")

    if save_tg:
        settings.telegram_bot_token = tg_token
        settings.telegram_chat_id = tg_chat
        settings.save()
        st.success("Đã lưu cài đặt Telegram.")
    if detect_tg:
        if not tg_token:
            st.error("Chưa nhập Bot Token.")
        else:
            ok, info = tg.validate_token(tg_token)
            if not ok:
                st.error(f"Token không hợp lệ: {info}")
            else:
                st.info(f"Bot: {info} — Đang tìm chat…")
                chats = tg.detect_chat_ids(tg_token)
                if chats:
                    for c in chats:
                        st.success(f"Tìm thấy: **{c['name']}** (ID: `{c['id']}`, loại: {c['type']})")
                    settings.telegram_bot_token = tg_token
                    settings.telegram_chat_id = chats[0]["id"]
                    settings.save()
                    st.success(f"Đã tự động lưu Chat ID: **{chats[0]['id']}**")
                    st.rerun()
                else:
                    st.warning("Chưa tìm thấy chat nào. Hãy gửi 1 tin nhắn bất kỳ tới bot trên Telegram rồi bấm lại.")
    if test_tg:
        if not tg_token or not tg_chat:
            st.error("Chưa nhập Token hoặc Chat ID.")
        else:
            settings.telegram_bot_token = tg_token
            settings.telegram_chat_id = tg_chat
            settings.save()
            ok, info = tg.validate_token(tg_token)
            if ok:
                try:
                    tg.send_message(tg_token, tg_chat,
                                    f"✅ <b>Mina - Auto edit video</b> đã kết nối thành công!\nBot: {info}")
                    st.success(f"Đã gửi tin nhắn thử tới chat {tg_chat} qua bot {info}")
                except Exception as e:
                    st.error(f"Gửi thất bại: {e}")
            else:
                st.error(f"Token không hợp lệ: {info}")

    st.divider()
    st.caption(
        "🔧 Đây là khung mở rộng — các cài đặt/tab tính năng khác sẽ được thêm vào đây sau."
    )


# ----------------------------------------------------------------- tab: about
def tab_about() -> None:
    st.subheader("Về Mina - Auto edit video")
    st.markdown(
        """
Ứng dụng biên tập video dựa trên bộ kỹ năng thương hiệu cá nhân (**editvideoskill**):

- **Hook mở đầu** — chữ động ~2s mở đầu video, luôn ở giây 0.
- **Keyword callout** — chữ nổi bật ngắn đồng bộ với lời nói, thay cho phụ đề đầy đủ.
- **Corner badge** — huy hiệu góc màn hình cho số liệu ngắn.
- **Circular PiP** — khung tròn người nói trên nền thương hiệu, dùng cho đoạn có hoạt hình dài.
- **Làm mịn da + bảng màu thương hiệu** — áp dụng đồng nhất toàn video.
- **Giọng nói AI** — lồng tiếng bằng ElevenLabs hoặc MiniMax (mặc định giọng "Adam").
- **Nhạc nền** — chỉnh âm lượng, tự lặp nếu ngắn hơn video.
- **Watermark** — logo + ảnh đại diện in trực tiếp lên video (tùy chọn).

Mỗi lựa chọn (vị trí, thời điểm, thời lượng, nội dung chữ, giọng đọc, âm lượng...) đều có thể chỉnh tay.

**Kiến trúc mở rộng:**
- Hiệu ứng hình ảnh mới → `core/effects/` + đăng ký trong `core/effects/__init__.py`.
- Nhà cung cấp giọng nói mới → `core/tts/` + đăng ký trong `core/tts/__init__.py`.
- Tab/tính năng mới → thêm hàm `render_xxx()` + gọi trong khối `st.tabs(...)` ở `app.py`.
        """
    )


# ----------------------------------------------------------------- main
def main() -> None:
    inject_css()
    settings = appset.AppSettings.load()
    render_header(settings)

    slug = sidebar_project_picker()
    project = Project.load(slug) if slug else None

    if st.session_state.pop("jump_to_editor", False) and project:
        st.toast(f"Đã mở dự án '{project.name}' — chuyển sang tab 🎬 Biên tập để tiếp tục.", icon="🎬")

    tab_names = ["📁 Dự án của tôi", "🎬 Biên tập", "⚙️ Cài đặt chung", "ℹ️ Giới thiệu"]
    tabs = st.tabs(tab_names)

    with tabs[0]:
        tab_gallery()
    with tabs[1]:
        if project is None:
            st.info("Chọn hoặc tạo một dự án ở thanh bên trái, hoặc mở một dự án từ tab **Dự án của tôi**.")
        else:
            tab_editor(project)
    with tabs[2]:
        tab_settings(project)
    with tabs[3]:
        tab_about()


main()
