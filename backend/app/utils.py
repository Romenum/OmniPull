from __future__ import annotations

import ipaddress
import re
import shutil
import socket
import unicodedata
from typing import Optional
from urllib.parse import urlparse


def normalize_url(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    # Extract first URL if the user pasted text containing a link (common on mobile share sheets)
    match = re.search(r"https?://[^\s<>\"')\]}]+", text, flags=re.IGNORECASE)
    if match:
        return match.group(0).rstrip(".,;:!?")
    if re.match(r"^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(/.*)?$", text):
        return f"https://{text}"
    return text


def is_valid_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.hostname)
    except Exception:
        return False


def is_safe_public_url(url: str) -> bool:
    """Basic SSRF protection: blocks localhost, loopback, link-local and private IP ranges."""
    if not is_valid_http_url(url):
        return False
    try:
        hostname = urlparse(url).hostname or ""
        if hostname.lower() in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return False
        infos = socket.getaddrinfo(hostname, None)
        for info in infos:
            ip_str = info[4][0]
            ip = ipaddress.ip_address(ip_str)
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_reserved
                or ip.is_multicast
            ):
                return False
        return True
    except Exception:
        # If DNS resolution fails here, let the actual HTTP client report the error
        return True


def sanitize_filename(name: str, max_len: int = 80, fallback: str = "media") -> str:
    if not name:
        return fallback
    # Strip accents lightly only if problematic? Keep unicode letters/digits readable, remove forbidden chars
    normalized = unicodedata.normalize("NFKC", name).strip()
    # Replace whitespace/slashes/control chars
    normalized = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", normalized)
    normalized = re.sub(r"\s+", "_", normalized)
    normalized = re.sub(r"_+", "_", normalized).strip("._- ")
    if not normalized:
        return fallback
    return normalized[:max_len].strip("._- ") or fallback


def build_media_filename(
    *,
    platform_id: str,
    author: Optional[str] = None,
    site_name: Optional[str] = None,
    title: Optional[str] = None,
    quality_label: Optional[str] = None,
    ext: str = "mp4",
    index: Optional[int] = None,
    is_audio: bool = False,
) -> str:
    ext_clean = re.sub(r"[^a-zA-Z0-9]", "", (ext or "mp4").lower()) or "mp4"
    parts: list[str] = []

    if platform_id == "webpage":
        if site_name:
            parts.append(sanitize_filename(site_name, max_len=32, fallback="site"))
        if title:
            parts.append(sanitize_filename(title, max_len=48, fallback="pagina"))
    else:
        if author:
            handle = author.strip()
            if not handle.startswith("@") and platform_id in (
                "instagram",
                "tiktok",
                "twitter",
                "threads",
                "bluesky",
                "youtube",
                "twitch",
            ):
                handle = f"@{handle}"
            parts.append(sanitize_filename(handle, max_len=32, fallback=platform_id))
        else:
            parts.append(sanitize_filename(platform_id, max_len=20, fallback="social"))

        if title:
            parts.append(sanitize_filename(title, max_len=48, fallback="midia"))

    if not parts:
        parts.append("download")

    if index is not None:
        parts.append(f"{index:02d}")

    if is_audio:
        parts.append("audio")
    elif quality_label:
        q_clean = sanitize_filename(quality_label, max_len=16, fallback="")
        if q_clean and q_clean.lower() not in ("original", "padrao", "melhor"):
            parts.append(q_clean)

    stem = "_".join(p for p in parts if p)
    return f"{stem[:120]}.{ext_clean}"


def build_zip_filename(
    *,
    platform_id: str,
    author: Optional[str] = None,
    site_name: Optional[str] = None,
    title: Optional[str] = None,
    count: int = 1,
) -> str:
    origin = (
        sanitize_filename(author or platform_id, max_len=32, fallback="social")
        if platform_id != "webpage"
        else sanitize_filename(site_name or "web", max_len=32, fallback="web")
    )
    short_title = sanitize_filename(title or "lote", max_len=40, fallback="lote")
    return f"{origin}_{short_title}_{count}-itens.zip"


def format_duration(seconds: Optional[float | int]) -> Optional[str]:
    if seconds is None:
        return None
    try:
        total = int(round(float(seconds)))
    except Exception:
        return None
    if total <= 0:
        return None
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def format_bytes(size: Optional[int | float]) -> Optional[str]:
    if not size or size <= 0:
        return None
    units = ("B", "KB", "MB", "GB")
    val = float(size)
    for unit in units:
        if val < 1024 or unit == units[-1]:
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024
    return None


def get_ffmpeg_path() -> Optional[str]:
    found = shutil.which("ffmpeg")
    if found:
        return found
    # Check common Windows install locations (e.g., winget before terminal restart)
    import glob
    import os

    candidates: list[str] = []
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(os.path.join(local_app, "Microsoft", "WinGet", "Links", "ffmpeg.exe"))
        candidates.extend(
            glob.glob(
                os.path.join(local_app, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "*", "bin", "ffmpeg.exe")
            )
        )
    candidates.extend(
        [
            r"C:\ffmpeg\bin\ffmpeg.exe",
            r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        ]
    )
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def has_ffmpeg() -> bool:
    return get_ffmpeg_path() is not None


def guess_ext_from_url_or_ct(url: str, content_type: Optional[str] = None, default: str = "bin") -> str:
    ct_map = {
        "image/jpeg": "jpg",
        "image/jpg": "jpg",
        "image/png": "png",
        "image/webp": "webp",
        "image/gif": "gif",
        "image/avif": "avif",
        "image/svg+xml": "svg",
        "video/mp4": "mp4",
        "video/webm": "webm",
        "video/quicktime": "mov",
        "video/x-matroska": "mkv",
        "audio/mpeg": "mp3",
        "audio/mp4": "m4a",
        "audio/x-m4a": "m4a",
        "audio/webm": "webm",
        "audio/ogg": "ogg",
    }
    if content_type:
        ct_clean = content_type.split(";")[0].strip().lower()
        if ct_clean in ct_map:
            return ct_map[ct_clean]
    path = urlparse(url).path.lower()
    m = re.search(r"\.(mp4|webm|mov|mkv|m4v|jpg|jpeg|png|webp|gif|avif|mp3|m4a|ogg|wav)$", path)
    if m:
        ext = m.group(1)
        return "jpg" if ext == "jpeg" else ext
    return default


def upgrade_image_url(url: str) -> str:
    """Attempts to upgrade well-known CDN image URLs to their highest quality version."""
    if not url:
        return url
    # X / Twitter pbs.twimg.com -> name=orig
    if "pbs.twimg.com/media/" in url:
        if "name=" in url:
            return re.sub(r"name=[a-zA-Z0-9_]+", "name=orig", url)
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}name=orig"
    # Pinterest pinimg.com -> originals when safe
    if "i.pinimg.com/" in url:
        return re.sub(r"i\.pinimg\.com/\d+x(?:_RS)?/", "i.pinimg.com/originals/", url)
    # Reddit preview/i.redd.it stays as-is (avoid stripping auth signature params on preview.redd.it)
    return url
