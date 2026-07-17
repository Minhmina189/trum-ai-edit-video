# -*- coding: utf-8 -*-
"""Telegram Bot integration — send videos, images, and messages."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
import mimetypes

API_BASE = "https://api.telegram.org/bot{token}"


def _api_url(token: str, method: str) -> str:
    return f"{API_BASE.format(token=token)}/{method}"


def _multipart_encode(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = "----TrumAIBotBoundary"
    body = b""
    for key, val in fields.items():
        body += f"--{boundary}\r\n".encode()
        body += f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode()
        body += f"{val}\r\n".encode()
    for key, (filename, data, content_type) in files.items():
        body += f"--{boundary}\r\n".encode()
        body += f'Content-Disposition: form-data; name="{key}"; filename="{filename}"\r\n'.encode()
        body += f"Content-Type: {content_type}\r\n\r\n".encode()
        body += data
        body += b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def get_me(token: str) -> dict:
    url = _api_url(token, "getMe")
    req = Request(url, method="GET")
    with urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def send_message(token: str, chat_id: str, text: str) -> dict:
    url = _api_url(token, "sendMessage")
    data = urlencode({"chat_id": chat_id, "text": text, "parse_mode": "HTML"}).encode()
    req = Request(url, data=data, method="POST")
    with urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())


def send_photo(token: str, chat_id: str, photo_bytes: bytes,
               filename: str = "cover.jpg", caption: str = "") -> dict:
    url = _api_url(token, "sendPhoto")
    fields = {"chat_id": chat_id}
    if caption:
        fields["caption"] = caption
    ct = mimetypes.guess_type(filename)[0] or "image/jpeg"
    files = {"photo": (filename, photo_bytes, ct)}
    body, content_type = _multipart_encode(fields, files)
    req = Request(url, data=body, method="POST",
                  headers={"Content-Type": content_type})
    with urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def send_video(token: str, chat_id: str, video_path: Path,
               caption: str = "") -> dict:
    url = _api_url(token, "sendVideo")
    fields = {"chat_id": chat_id}
    if caption:
        fields["caption"] = caption
    video_bytes = video_path.read_bytes()
    ct = mimetypes.guess_type(str(video_path))[0] or "video/mp4"
    files = {"video": (video_path.name, video_bytes, ct)}
    body, content_type = _multipart_encode(fields, files)
    req = Request(url, data=body, method="POST",
                  headers={"Content-Type": content_type})
    with urlopen(req, timeout=120) as resp:
        return json.loads(resp.read())


def send_document(token: str, chat_id: str, doc_path: Path,
                  caption: str = "") -> dict:
    url = _api_url(token, "sendDocument")
    fields = {"chat_id": chat_id}
    if caption:
        fields["caption"] = caption
    doc_bytes = doc_path.read_bytes()
    ct = mimetypes.guess_type(str(doc_path))[0] or "application/octet-stream"
    files = {"document": (doc_path.name, doc_bytes, ct)}
    body, content_type = _multipart_encode(fields, files)
    req = Request(url, data=body, method="POST",
                  headers={"Content-Type": content_type})
    with urlopen(req, timeout=120) as resp:
        return json.loads(resp.read())


def get_updates(token: str) -> dict:
    url = _api_url(token, "getUpdates")
    req = Request(url, method="GET")
    with urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def detect_chat_ids(token: str) -> list[dict]:
    result = get_updates(token)
    if not result.get("ok"):
        return []
    seen: dict[str, dict] = {}
    for update in result.get("result", []):
        msg = update.get("message") or update.get("channel_post")
        if not msg:
            continue
        chat = msg["chat"]
        cid = str(chat["id"])
        if cid not in seen:
            name = chat.get("title") or chat.get("first_name", "") + " " + chat.get("last_name", "")
            seen[cid] = {"id": cid, "name": name.strip(), "type": chat.get("type", "")}
    return list(seen.values())


def validate_token(token: str) -> tuple[bool, str]:
    try:
        result = get_me(token)
        if result.get("ok"):
            bot = result["result"]
            return True, f"@{bot.get('username', '???')}"
        return False, result.get("description", "Unknown error")
    except Exception as e:
        return False, str(e)
