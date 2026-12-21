from __future__ import annotations

import logging
from typing import Any, Optional

import yt_dlp

from ..cookies_store import get_cookies_file_path
from ..utils import (
    build_media_filename,
    format_bytes,
    format_duration,
    has_ffmpeg,
    upgrade_image_url,
)

logger = logging.getLogger(__name__)


def _estimate_size(fmt: dict[str, Any], duration: Optional[float]) -> Optional[int]:
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if size:
        return int(size)
    tbr = fmt.get("tbr")
    if tbr and duration:
        return int((float(tbr) * 1000 / 8) * float(duration))
    return None


def _is_watermarked(fmt: dict[str, Any]) -> bool:
    note = f"{fmt.get('format_id', '')} {fmt.get('format_note', '')} {fmt.get('format', '')}".lower()
    if (
        "no watermark" in note
        or "nowm" in note
        or "no_watermark" in note
        or "without watermark" in note
    ):
        return False
    return "watermark" in note or str(fmt.get("format_note", "")).lower().strip() == "wm"


def _is_direct_http_proto(fmt: dict[str, Any]) -> bool:
    proto = (fmt.get("protocol") or "").lower()
    if proto in ("http", "https"):
        return True
    if not proto:
        url = (fmt.get("url") or "").lower()
        return url.startswith(("http://", "https://")) and ".m3u8" not in url and ".mpd" not in url
    return False


def _height_from_fmt(fmt: dict[str, Any]) -> int:
    h = fmt.get("height")
    if h:
        return int(h)
    fid = str(fmt.get("format_id") or "").lower()
    if fid == "hd":
        return 720
    if fid == "sd":
        return 480
    # Parse hints like "url1080", "http-2176", "720p"
    import re

    m = re.search(r"(\d{3,4})p?\b", fid)
    if m and int(m.group(1)) in (144, 240, 360, 480, 540, 720, 1080, 1440, 2160):
        return int(m.group(1))
    return 0


def _resolution_label(height: Optional[int], width: Optional[int] = None, fmt_id: str = "") -> str:
    fid_low = (fmt_id or "").lower()
    if not height:
        if fid_low == "hd":
            return "HD (MP4)"
        if fid_low == "sd":
            return "SD (MP4)"
        if width:
            return f"{width}w"
        return "Melhor"
    if height >= 2160:
        return f"4K ({height}p)"
    if height >= 1440:
        return f"2K ({height}p)"
    return f"{height}p"


def _build_video_qualities(
    info: dict[str, Any],
    platform_id: str,
    ffmpeg_available: bool,
) -> tuple[list[dict[str, Any]], bool]:
    """
    Returns (qualities_list, has_watermark_free_option).
    Correctly distinguishes codec=None (unknown progressive video+audio MP4)
    from codec="none" (explicitly absent track).
    """
    formats = info.get("formats") or []
    duration = info.get("duration")

    progressive: list[dict[str, Any]] = []
    video_only: list[dict[str, Any]] = []
    audio_only: list[dict[str, Any]] = []

    for f in formats:
        url = f.get("url")
        if not url:
            continue
        ext = (f.get("ext") or "").lower()
        if ext in ("mhtml", "storyboard", "jpg", "jpeg", "png", "webp"):
            continue

        vcodec = f.get("vcodec")
        acodec = f.get("acodec")

        # Explicitly neither video nor audio
        if vcodec == "none" and acodec == "none":
            continue
        # Audio-only stream
        if vcodec == "none" and acodec != "none":
            audio_only.append(f)
        # Video-only stream (needs audio merge)
        elif vcodec != "none" and acodec == "none":
            video_only.append(f)
        # Progressive (both codecs present OR None meaning unknown muxed container like IG/FB/X/VK)
        else:
            progressive.append(f)

    # For TikTok, strongly prefer formats without watermark
    watermark_free_found = False
    if platform_id == "tiktok":
        clean_prog = [f for f in progressive if not _is_watermarked(f)]
        if clean_prog:
            progressive = clean_prog
            watermark_free_found = True
        clean_vo = [f for f in video_only if not _is_watermarked(f)]
        if clean_vo:
            video_only = clean_vo
            watermark_free_found = True

    def score_fmt(f: dict[str, Any]) -> tuple:
        ext = (f.get("ext") or "").lower()
        vcodec = (f.get("vcodec") or "").lower()
        is_direct = 1 if _is_direct_http_proto(f) else 0
        is_mp4 = 1 if ext == "mp4" else 0
        is_h264 = 1 if ("avc" in vcodec or "h264" in vcodec or vcodec == "") else 0
        is_clean = 0 if _is_watermarked(f) else 1
        fps = float(f.get("fps") or 0)
        tbr = float(f.get("tbr") or f.get("vbr") or 0)
        return (is_clean, is_direct, is_mp4, is_h264, fps, tbr)

    # Best direct HTTP audio stream (prefer m4a/mp4 for fast FFmpeg `-c copy` muxing!)
    best_audio = None
    if audio_only:
        best_audio = max(
            audio_only,
            key=lambda f: (
                1 if _is_direct_http_proto(f) else 0,
                1 if (f.get("ext") or "").lower() in ("m4a", "mp4") else 0,
                float(f.get("abr") or f.get("tbr") or 0),
            ),
        )
    best_audio_size = _estimate_size(best_audio, duration) if best_audio else 0
    best_audio_direct = (
        best_audio.get("url")
        if best_audio and _is_direct_http_proto(best_audio)
        else None
    )

    # Pick best format per resolution bucket
    # Key: height (or special negative key for unlabelled progressive like IG `1`/`2`/`3`)
    best_by_key: dict[str, dict[str, Any]] = {}

    for f in progressive:
        fid = str(f.get("format_id") or "")
        h = _height_from_fmt(f)
        if h > 0:
            key = f"h_{h}"
        elif fid.lower() in ("hd", "sd"):
            key = f"lbl_{fid.lower()}"
        else:
            key = f"prog_{len(best_by_key)}" if not f.get("width") else f"w_{f.get('width')}"

        # Skip tiny duplicate progressive variants if we already have several unlabelled ones
        is_direct = _is_direct_http_proto(f)
        candidate = {
            "fmt": f,
            "height": h,
            "needs_merge": False,
            "score": score_fmt(f) + (1,),
            "is_direct": is_direct,
        }
        existing = best_by_key.get(key)
        if existing is None or candidate["score"] > existing["score"]:
            best_by_key[key] = candidate

    # If ffmpeg is installed, also include DASH/video-only formats merged with best audio
    # (gives 1080p / 1440p / 2K / 4K on Instagram, Facebook, YouTube, VK, etc.!)
    if ffmpeg_available and (audio_only or platform_id in ("youtube", "reddit", "vimeo", "twitch", "facebook", "instagram", "vk")):
        for f in video_only:
            h = _height_from_fmt(f)
            if h <= 0:
                continue
            key = f"h_{h}"
            is_direct = _is_direct_http_proto(f)
            candidate = {
                "fmt": f,
                "height": h,
                "needs_merge": True,
                "score": score_fmt(f) + (0,),
                "is_direct": is_direct,
            }
            existing = best_by_key.get(key)
            # Keep progressive over video-only at the same height unless video-only is direct HTTP and progressive wasn't
            if existing is None or (not existing["is_direct"] and is_direct):
                best_by_key[key] = candidate

    # Deduplicate unlabelled Instagram `1`, `2`, `3` progressive formats (keep highest format_id / best one)
    prog_keys = [k for k in best_by_key if k.startswith("prog_")]
    if len(prog_keys) > 1:
        def prog_rank(k: str) -> tuple:
            f = best_by_key[k]["fmt"]
            sz = _estimate_size(f, duration) or 0
            fid = str(f.get("format_id") or "")
            num = int(fid) if fid.isdigit() else 0
            return (sz, num, float(f.get("tbr") or 0))
        best_prog = max(prog_keys, key=prog_rank)
        for k in prog_keys:
            if k != best_prog:
                del best_by_key[k]

    # Sort descending by height (direct HTTP preferred on ties)
    ordered_entries = sorted(
        best_by_key.values(),
        key=lambda e: (e["height"], 1 if e["is_direct"] else 0, 1 if not e["needs_merge"] else 0),
        reverse=True,
    )

    qualities: list[dict[str, Any]] = []
    for idx, entry in enumerate(ordered_entries):
        f = entry["fmt"]
        needs_merge = entry["needs_merge"]
        is_direct = entry["is_direct"]
        fid = str(f.get("format_id") or "")
        ext = "mp4" if needs_merge else (f.get("ext") or "mp4").lower()
        if ext not in ("mp4", "webm", "mov", "mkv"):
            ext = "mp4"

        height = f.get("height") or (entry["height"] if entry["height"] > 0 else None)
        width = f.get("width") or None
        fps = f.get("fps") or None
        label = _resolution_label(height, width, fid)
        if fps and float(fps) >= 50:
            label = f"{label} {int(round(float(fps)))}fps"

        size = _estimate_size(f, duration)
        if needs_merge and size and best_audio_size:
            size += best_audio_size

        if needs_merge:
            if best_audio and best_audio.get("format_id"):
                ytdlp_selector = (
                    f"{fid}+{best_audio['format_id']}/"
                    f"bestvideo[height<={height or 4320}]+bestaudio/best"
                )
            else:
                ytdlp_selector = f"{fid}+bestaudio/best"
        else:
            ytdlp_selector = fid or "best"

        note_parts: list[str] = []
        if platform_id == "tiktok" and not _is_watermarked(f):
            note_parts.append("Sem marca d'água")
        elif _is_watermarked(f):
            note_parts.append("Com marca d'água")
        if ext:
            note_parts.append(ext.upper())
        if needs_merge:
            note_parts.append("HD + áudio")
        elif is_direct:
            note_parts.append("Direto")

        # Keep direct_url whenever the stream is direct HTTP(S) so download doesn't re-scrape IG/FB/VK!
        direct_video_url = f.get("url") if is_direct else None
        direct_audio_url = best_audio_direct if (needs_merge and is_direct) else None

        qualities.append(
            {
                "id": f"v_{idx}_{fid or height or idx}",
                "kind": "video",
                "label": label,
                "short_label": f"{height}p" if height else (fid.upper() if fid.lower() in ("hd", "sd") else "Melhor"),
                "format_id": ytdlp_selector,
                "ext": ext,
                "width": int(width) if width else None,
                "height": int(height) if height else None,
                "fps": int(round(float(fps))) if fps else None,
                "filesize": size,
                "filesize_label": format_bytes(size),
                "note": " • ".join(note_parts),
                "direct_url": direct_video_url,
                "direct_audio_url": direct_audio_url,
                "recommended": idx == 0,
                "watermarked": _is_watermarked(f),
                "needs_ffmpeg": needs_merge,
            }
        )

    # Fallback if yt-dlp returned a single direct URL without `formats`
    if not qualities and info.get("url"):
        ext = (info.get("ext") or "mp4").lower()
        height = info.get("height")
        width = info.get("width")
        label = _resolution_label(height, width)
        size = _estimate_size(info, duration)
        qualities.append(
            {
                "id": "v_0_direct",
                "kind": "video",
                "label": label,
                "short_label": f"{height}p" if height else "Melhor",
                "format_id": str(info.get("format_id") or "best"),
                "ext": ext if ext in ("mp4", "webm", "mov", "mkv") else "mp4",
                "width": int(width) if width else None,
                "height": int(height) if height else None,
                "fps": None,
                "filesize": size,
                "filesize_label": format_bytes(size),
                "note": ("Sem marca d'água • " if platform_id == "tiktok" else "") + ext.upper(),
                "direct_url": info.get("url") if _is_direct_http_proto(info) else None,
                "direct_audio_url": None,
                "recommended": True,
                "watermarked": False,
                "needs_ffmpeg": False,
            }
        )
        if platform_id == "tiktok":
            watermark_free_found = True

    # Audio-only options
    has_any_audio = bool(audio_only) or any(f.get("acodec") != "none" for f in progressive)
    if has_any_audio:
        if ffmpeg_available:
            qualities.append(
                {
                    "id": "a_mp3_320",
                    "kind": "audio",
                    "label": "Áudio MP3 (Alta)",
                    "short_label": "MP3",
                    "format_id": "bestaudio/best",
                    "ext": "mp3",
                    "width": None,
                    "height": None,
                    "fps": None,
                    "filesize": int((320 * 1000 / 8) * duration) if duration else None,
                    "filesize_label": format_bytes(int((320 * 1000 / 8) * duration)) if duration else None,
                    "note": "Somente áudio • MP3 320 kbps",
                    "direct_url": best_audio_direct,
                    "direct_audio_url": None,
                    "recommended": False,
                    "watermarked": False,
                    "needs_ffmpeg": True,
                }
            )
        if best_audio:
            a_ext = (best_audio.get("ext") or "m4a").lower()
            if a_ext == "mp4":
                a_ext = "m4a"
            abr = int(round(float(best_audio.get("abr") or best_audio.get("tbr") or 0))) or None
            qualities.append(
                {
                    "id": f"a_direct_{best_audio.get('format_id', 'best')}",
                    "kind": "audio",
                    "label": f"Áudio {a_ext.upper()}" + (f" ({abr} kbps)" if abr else ""),
                    "short_label": a_ext.upper(),
                    "format_id": str(best_audio.get("format_id") or "bestaudio"),
                    "ext": a_ext,
                    "width": None,
                    "height": None,
                    "fps": None,
                    "filesize": best_audio_size or None,
                    "filesize_label": format_bytes(best_audio_size) if best_audio_size else None,
                    "note": f"Somente áudio • Original {a_ext.upper()}",
                    "direct_url": best_audio_direct,
                    "direct_audio_url": None,
                    "recommended": False,
                    "watermarked": False,
                    "needs_ffmpeg": False,
                }
            )

    return qualities, watermark_free_found


def _entry_to_media_item(
    entry: dict[str, Any],
    platform_id: str,
    author: Optional[str],
    index: Optional[int],
    ffmpeg_available: bool,
) -> Optional[dict[str, Any]]:
    source_url = entry.get("webpage_url") or entry.get("original_url") or entry.get("url")
    title = (entry.get("title") or "").strip() or None
    thumbnail = entry.get("thumbnail")
    if not thumbnail and entry.get("thumbnails"):
        thumbs = [t for t in entry["thumbnails"] if t.get("url")]
        if thumbs:
            thumbnail = max(thumbs, key=lambda t: (t.get("width") or 0) * (t.get("height") or 0)).get("url")

    ext = (entry.get("ext") or "").lower()
    is_image = ext in ("jpg", "jpeg", "png", "webp", "avif") or (
        entry.get("vcodec") == "none" and entry.get("acodec") == "none" and ext in ("jpg", "jpeg", "png", "webp", "gif")
    )

    if is_image:
        img_url = upgrade_image_url(entry.get("url") or thumbnail or "")
        if not img_url:
            return None
        w = entry.get("width")
        h = entry.get("height")
        dim_label = f"{w}×{h}" if w and h else "Original"
        norm_ext = "jpg" if ext == "jpeg" else (ext or "jpg")
        filename = build_media_filename(
            platform_id=platform_id,
            author=author,
            title=title,
            quality_label="orig",
            ext=norm_ext,
            index=index,
        )
        return {
            "id": str(entry.get("id") or f"img_{index or 0}"),
            "type": "image",
            "title": title or f"Imagem {index or 1}",
            "thumbnail": img_url,
            "source_url": source_url or img_url,
            "duration": None,
            "duration_label": None,
            "width": w,
            "height": h,
            "engine": "direct",
            "watermarked": False,
            "suggested_filename": filename,
            "qualities": [
                {
                    "id": "img_orig",
                    "kind": "image",
                    "label": f"Original ({dim_label})" if w and h else "Qualidade Original",
                    "short_label": dim_label,
                    "format_id": "direct",
                    "ext": norm_ext,
                    "width": w,
                    "height": h,
                    "filesize": entry.get("filesize") or None,
                    "filesize_label": format_bytes(entry.get("filesize")),
                    "note": norm_ext.upper(),
                    "direct_url": img_url,
                    "direct_audio_url": None,
                    "recommended": True,
                    "watermarked": False,
                    "needs_ffmpeg": False,
                }
            ],
        }

    qualities, wm_free = _build_video_qualities(entry, platform_id, ffmpeg_available)
    if not qualities:
        return None

    best_q = qualities[0]
    duration = entry.get("duration")
    filename = build_media_filename(
        platform_id=platform_id,
        author=author,
        title=title,
        quality_label=best_q.get("short_label"),
        ext=best_q.get("ext") or "mp4",
        index=index,
    )
    return {
        "id": str(entry.get("id") or f"vid_{index or 0}"),
        "type": "video",
        "title": title or f"Vídeo {index or 1}",
        "thumbnail": thumbnail,
        "source_url": source_url,
        "duration": duration,
        "duration_label": format_duration(duration),
        "width": best_q.get("width"),
        "height": best_q.get("height"),
        "engine": "ytdlp",
        "watermarked": False if wm_free else any(q.get("watermarked") for q in qualities if q["kind"] == "video"),
        "suggested_filename": filename,
        "qualities": qualities,
    }


def extract_with_ytdlp(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    platform_id = platform["id"]
    ffmpeg_available = has_ffmpeg()

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "noplaylist": False,
        "playlistend": 30,
        "socket_timeout": 20,
        "geo_bypass": True,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    }
    try:
        import curl_cffi  # noqa: F401
        from yt_dlp.networking.impersonate import ImpersonateTarget

        ydl_opts["impersonate"] = ImpersonateTarget("chrome")
    except Exception:
        pass

    cookie_path = get_cookies_file_path()
    if cookie_path:
        ydl_opts["cookiefile"] = cookie_path

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("Nenhuma informação encontrada para este link.")

    author = (
        info.get("uploader_id")
        or info.get("uploader")
        or info.get("channel")
        or info.get("creator")
    )
    if isinstance(author, str):
        author = author.strip()
        if author.startswith("http"):
            author = info.get("uploader") or info.get("channel")

    title = (info.get("title") or info.get("description") or "").strip()
    if len(title) > 120:
        title = title[:117] + "..."

    items: list[dict[str, Any]] = []
    if info.get("_type") == "playlist" and info.get("entries"):
        entries = [e for e in info["entries"] if e]
        for idx, entry in enumerate(entries, start=1):
            entry_author = (
                entry.get("uploader_id")
                or entry.get("uploader")
                or entry.get("channel")
                or author
            )
            media = _entry_to_media_item(
                entry,
                platform_id=platform_id,
                author=entry_author,
                index=idx if len(entries) > 1 else None,
                ffmpeg_available=ffmpeg_available,
            )
            if media:
                items.append(media)
    else:
        media = _entry_to_media_item(
            info,
            platform_id=platform_id,
            author=author,
            index=None,
            ffmpeg_available=ffmpeg_available,
        )
        if media:
            items.append(media)

    if not items:
        raise ValueError("Nenhuma mídia baixável encontrada neste link.")

    has_wm_free_video = platform_id == "tiktok" and any(
        not m.get("watermarked", False) for m in items if m["type"] == "video"
    )

    return {
        "url": url,
        "platform": platform,
        "mode": "social",
        "engine": "ytdlp",
        "title": title or items[0].get("title") or platform["name"],
        "author": author,
        "site_name": platform["name"],
        "thumbnail": info.get("thumbnail") or items[0].get("thumbnail"),
        "description": (info.get("description") or "")[:300] or None,
        "no_watermark": has_wm_free_video,
        "ffmpeg_available": ffmpeg_available,
        "items": items,
    }
