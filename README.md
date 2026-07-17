# Trùm AI edit video

Web app cục bộ (Streamlit) để biên tập video talking-head theo bộ nhận diện
thương hiệu cá nhân, dựa trên skill `editvideoskill`. Kiểm soát từng lựa
chọn: hook mở đầu, keyword callout, corner badge, circular PiP, làm mịn da,
phụ đề tự động, giọng nói AI, nhạc nền, watermark.

## Chạy app

```bash
cd "trum-ai-edit-video"
pip install -r requirements.txt
streamlit run app.py
```

Cần có `ffmpeg`/`ffprobe` trong PATH (đã cài qua winget: `Gyan.FFmpeg`).
Lần đầu dùng phụ đề tự động, `faster-whisper` sẽ tải model nhận diện giọng
nói (~150MB-1.5GB tùy độ chính xác chọn) về máy, chỉ tải 1 lần.

## Tính năng

- **Hiệu ứng hình ảnh**: hook mở đầu, keyword callout, corner badge, circular PiP.
- **Phụ đề tự động**: nhận diện giọng nói bằng Whisper (chạy local, miễn phí),
  tự gom thành từng cụm và tạo animation — 2 kiểu: "Từ nổi bật (karaoke)"
  và "Khối chữ đơn giản".
- **Làm mịn da + bảng màu thương hiệu**, áp dụng đồng nhất toàn video.
- **Giọng nói AI**: lồng tiếng bằng ElevenLabs (mặc định giọng "Adam"),
  Google, hoặc MiniMax — hoặc tải sẵn file audio có sẵn. Cần cấu hình API
  key ở tab Cài đặt chung → Kết nối API (trừ khi tải audio sẵn có).
- **Nhạc nền**: tải lên, chỉnh âm lượng, tự lặp nếu ngắn hơn video.
- **Mixer âm thanh**: chỉnh riêng âm lượng giọng gốc / giọng AI / nhạc nền.
- **Watermark**: logo + ảnh đại diện, mỗi cái chọn được vị trí (4 góc),
  kích thước, khoảng cách mép riêng — tùy chọn in vào video xuất ra.
- **Nhiều video gốc**: tải nhiều clip, sắp xếp lại thứ tự, tự ghép nối
  thành 1 timeline khi render.
- **Kịch bản edit**: lưu kịch bản/lời thoại làm tài liệu tham khảo cho dự án.
- **Dự án của tôi**: xem lại toàn bộ dự án đã làm, mở lại hoặc xóa.

## Cấu trúc

```
app.py                  # Giao diện Streamlit (1 file, chia theo tab)
core/
  ffmpeg_utils.py         # Hàm dựng lệnh ffmpeg dùng chung (probe, trim, concat, grade, overlay, mix audio, watermark)
  project.py               # Project/TimelineItem — lưu ở projects/<slug>/project.json
  pipeline.py               # Điều phối render: cắt đoạn → ghép → grade → overlay → watermark → mix audio
  captions.py               # Điều phối auto-caption: STT → gom cụm từ → thêm vào timeline
  app_settings.py            # Cài đặt toàn app: logo/avatar, API key — lưu ở app_data/settings.json
  branding.py                 # Cắt ảnh đại diện thành hình tròn viền neon
  effects/
    __init__.py               # EFFECTS registry — nơi đăng ký hiệu ứng hình ảnh mới
    keyword_tag.py, corner_badge.py, hook_overlay.py, pip_circle.py, caption_word.py
  tts/
    __init__.py               # PROVIDERS registry — nơi đăng ký nhà cung cấp giọng nói mới
    elevenlabs.py, google.py, minimax.py
  stt/
    __init__.py               # PROVIDERS registry cho speech-to-text
    whisper_local.py
projects/                # Dữ liệu từng dự án (video gốc + bản render) — không commit
app_data/                # Cài đặt toàn app + logo/avatar + API key — không commit
```

## Thêm tính năng mới

- **Hiệu ứng hình ảnh mới** (overlay hoặc segment): tạo file trong `core/effects/`
  theo khuôn của các file hiện có (`DEFAULT_PARAMS` + `build(params, out_path, log)`),
  rồi đăng ký trong `core/effects/__init__.py`. Đặt `"manual": False` nếu
  hiệu ứng được tạo tự động (như caption) thay vì qua form "+ Thêm hiệu ứng".
- **Nhà cung cấp giọng nói mới**: tạo file trong `core/tts/` theo khuôn của
  `elevenlabs.py`/`google.py`/`minimax.py` (`VOICES` + `synthesize(settings, text, voice_id, out_path)`),
  rồi đăng ký trong `core/tts/__init__.py`.
- **Kiểu phụ đề mới**: thêm logic vẽ trong `core/effects/caption_word.py`
  (nhánh theo `style`), đăng ký nhãn/mô tả trong `CAPTION_STYLES` ở
  `core/effects/__init__.py`.
- **Tab/tính năng mới**: thêm một hàm `render_xxx()` và gọi trong khối
  `st.tabs(...)` ở `app.py`.

## Lưu ý về chất lượng nhận diện giọng nói

`faster-whisper` mặc định ép ngôn ngữ tiếng Việt (`language="vi"`) và tắt
VAD filter — thử nghiệm cho thấy để tự nhận diện ngôn ngữ + bật VAD trên
audio ngắn có thể khiến Whisper nhận nhầm hoàn toàn sang ngôn ngữ khác.
