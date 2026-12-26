"""Per-user preferences, DeepSeek credentials and text-only conversations."""
import json
import os
import re
from pathlib import Path

import win32crypt
import pywintypes

ROOT = Path(os.environ["LOCALAPPDATA"]) / "MiniSkydive"
DEFAULTS = {"exit_on_close": False, "hover": True, "motion": True}
SECRET = re.compile(r"sk-[a-zA-Z0-9_-]{12,}", re.I)
TAG = re.compile(r"[A-F0-9]{4}")
UI_FORBIDDEN = 1


def write_private(path, value):
    payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
    try:
        blob = win32crypt.CryptProtectData(payload, "MiniSkydive", None, None, None, UI_FORBIDDEN)
        if win32crypt.CryptUnprotectData(blob, None, None, None, UI_FORBIDDEN)[1] != payload:
            raise OSError("加密校验失败")
    except pywintypes.error:
        raise OSError("Windows 加密失败") from None
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".pending")
    pending.write_bytes(blob)
    pending.replace(path)


def read_private(path):
    try:
        blob = path.read_bytes()
        data = win32crypt.CryptUnprotectData(blob, None, None, None, UI_FORBIDDEN)[1]
        return json.loads(data.decode("utf-8"))
    except (pywintypes.error, ValueError):
        raise OSError("当前用户无法读取记录") from None


def preferences():
    try:
        data = read_private(ROOT / "preferences.dpapi")
    except OSError:
        return DEFAULTS.copy()
    return {name: data[name] if isinstance(data, dict) and type(data.get(name)) is bool else default
            for name, default in DEFAULTS.items()}


def save_key(text):
    key = text.strip()
    if not SECRET.fullmatch(key):
        raise ValueError("请粘贴完整的 sk- 开头的 DeepSeek 密钥")
    write_private(ROOT / "deepseek.dpapi", key)


def credential():
    try:
        value = read_private(ROOT / "deepseek.dpapi")
        if isinstance(value, str) and SECRET.fullmatch(value):
            return value, "本机加密存储"
    except OSError:
        pass
    value = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if value:
        return value, "环境变量"
    return None, "未配置"


def cloud_key():
    return credential()[0]


def conversation_path(tag):
    if not TAG.fullmatch(tag):
        raise ValueError("会话编号无效")
    return ROOT / "sessions" / (tag + ".dpapi")


def conversation_ids():
    folder = ROOT / "sessions"
    return [p.stem for p in sorted(folder.glob("*.dpapi"), key=lambda p: p.stat().st_mtime, reverse=True)
            if TAG.fullmatch(p.stem)]
