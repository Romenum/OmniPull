from __future__ import annotations

import json
import re
from typing import Any, Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from ..utils import build_media_filename, format_bytes, format_duration, has_ffmpeg, upgrade_image_url

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}


async def extract_tiktok_tikwm(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """
    Fallback/primary watermark-free extractor for TikTok via TikWM public API.
    Handles both videos (HD/SD without watermark + MP3) and photo slideshows.
    """
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=DEFAULT_HEADERS) as client:
        resp = await client.get(
            "https://www.tikwm.com/api/",
            params={"url": url, "hd": "1"},
        )
        resp.raise_for_status()
        payload = resp.json()

    if payload.get("code") != 0 or not payload.get("data"):
        raise ValueError(payload.get("msg") or "Não foi possível extrair este vídeo do TikTok.")

    data = payload["data"]
    author_obj = data.get("author") or {}
    author = author_obj.get("unique_id") or author_obj.get("nickname") or "tiktok"
    title = (data.get("title") or "").strip() or f"tiktok_{data.get('id', '')}"
    cover = data.get("origin_cover") or data.get("cover")
    duration = data.get("duration")

    items: list[dict[str, Any]] = []

    # TikTok photo slideshow
    images = data.get("images") or []
    if images:
        for idx, img_url in enumerate(images, start=1):
            filename = build_media_filename(
                platform_id="tiktok",
                author=author,
                title=title,
                quality_label="orig",
                ext="jpg",
                index=idx,
            )
            items.append(
                {
                    "id": f"tt_img_{idx}",
                    "type": "image",
                    "title": f"{title[:60]} ({idx}/{len(images)})",
                    "thumbnail": img_url,
                    "source_url": url,
                    "duration": None,
                    "duration_label": None,
                    "width": None,
                    "height": None,
                    "engine": "direct",
                    "watermarked": False,
                    "suggested_filename": filename,
                    "qualities": [
                        {
                            "id": f"tt_img_orig_{idx}",
                            "kind": "image",
                            "label": "Original (Sem marca d'água)",
                            "short_label": "Original",
                            "format_id": "direct",
                            "ext": "jpg",
                            "width": None,
                            "height": None,
                            "filesize": None,
                            "filesize_label": None,
                            "note": "Sem marca d'água • JPG",
                            "direct_url": img_url,
                            "recommended": True,
                            "watermarked": False,
                            "needs_ffmpeg": False,
                        }
                    ],
                }
            )
    else:
        qualities: list[dict[str, Any]] = []
        hd_url = data.get("hdplay")
        sd_url = data.get("play")
        wm_url = data.get("wmplay")
        music_url = data.get("music")

        if hd_url:
            hd_size = data.get("hd_size")
            qualities.append(
                {
                    "id": "tt_hd_nowm",
                    "kind": "video",
                    "label": "HD 1080p (Sem marca d'água)",
                    "short_label": "HD",
                    "format_id": "direct",
                    "ext": "mp4",
                    "width": None,
                    "height": 1080,
                    "filesize": hd_size,
                    "filesize_label": format_bytes(hd_size),
                    "note": "Sem marca d'água • MP4 HD",
                    "direct_url": hd_url,
                    "recommended": True,
                    "watermarked": False,
                    "needs_ffmpeg": False,
                }
            )
        if sd_url:
            sd_size = data.get("size")
            qualities.append(
                {
                    "id": "tt_sd_nowm",
                    "kind": "video",
                    "label": "Padrão (Sem marca d'água)",
                    "short_label": "SD",
                    "format_id": "direct",
                    "ext": "mp4",
                    "width": None,
                    "height": 720,
                    "filesize": sd_size,
                    "filesize_label": format_bytes(sd_size),
                    "note": "Sem marca d'água • MP4",
                    "direct_url": sd_url,
                    "recommended": not bool(hd_url),
                    "watermarked": False,
                    "needs_ffmpeg": False,
                }
            )
        if wm_url and not hd_url and not sd_url:
            wm_size = data.get("wm_size")
            qualities.append(
                {
                    "id": "tt_wm",
                    "kind": "video",
                    "label": "Padrão (Com marca d'água)",
                    "short_label": "WM",
                    "format_id": "direct",
                    "ext": "mp4",
                    "width": None,
                    "height": None,
                    "filesize": wm_size,
                    "filesize_label": format_bytes(wm_size),
                    "note": "Com marca d'água • MP4",
                    "direct_url": wm_url,
                    "recommended": True,
                    "watermarked": True,
                    "needs_ffmpeg": False,
                }
            )
        if music_url:
            music_title = (data.get("music_info") or {}).get("title") or "Áudio original"
            qualities.append(
                {
                    "id": "tt_audio",
                    "kind": "audio",
                    "label": f"Áudio MP3 ({music_title[:24]})",
                    "short_label": "MP3",
                    "format_id": "direct",
                    "ext": "mp3",
                    "width": None,
                    "height": None,
                    "filesize": None,
                    "filesize_label": None,
                    "note": "Somente áudio • MP3",
                    "direct_url": music_url,
                    "recommended": False,
                    "watermarked": False,
                    "needs_ffmpeg": False,
                }
            )

        if not qualities:
            raise ValueError("Nenhuma mídia encontrada neste link do TikTok.")

        best_q = qualities[0]
        filename = build_media_filename(
            platform_id="tiktok",
            author=author,
            title=title,
            quality_label=best_q["short_label"],
            ext=best_q["ext"],
        )
        items.append(
            {
                "id": f"tt_{data.get('id', 'vid')}",
                "type": "video",
                "title": title,
                "thumbnail": cover,
                "source_url": url,
                "duration": duration,
                "duration_label": format_duration(duration),
                "width": best_q.get("width"),
                "height": best_q.get("height"),
                "engine": "direct",
                "watermarked": best_q.get("watermarked", False),
                "suggested_filename": filename,
                "qualities": qualities,
            }
        )

    return {
        "url": url,
        "platform": platform,
        "mode": "social",
        "engine": "tikwm",
        "title": title,
        "author": author,
        "site_name": "TikTok",
        "thumbnail": cover,
        "description": title,
        "no_watermark": True,
        "ffmpeg_available": has_ffmpeg(),
        "items": items,
    }


async def extract_telegram_public(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """Extracts images and videos from public Telegram post/channel URLs (t.me/channel/123)."""
    match = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]+)/(\d+)", url)
    if match:
        channel, post_id = match.group(1), match.group(2)
        embed_url = f"https://t.me/{channel}/{post_id}?embed=1"
    else:
        ch_match = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]+)/?$", url)
        if not ch_match:
            raise ValueError("Link do Telegram inválido ou privado.")
        channel = ch_match.group(1)
        embed_url = f"https://t.me/s/{channel}"

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=DEFAULT_HEADERS) as client:
        resp = await client.get(embed_url)
        resp.raise_for_status()
        html = resp.text

    soup = BeautifulSoup(html, "html.parser")
    err_el = soup.select_one(".tgme_widget_message_error")
    if err_el:
        err_txt = err_el.get_text(" ", strip=True)
        if err_txt:
            raise ValueError(f"Telegram: {err_txt}")

    text_el = soup.select_one(".tgme_widget_message_text")
    title = text_el.get_text(" ", strip=True)[:80] if text_el else f"telegram_{channel}"

    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    # Videos
    for idx, video in enumerate(soup.select("video[src]"), start=1):
        vurl = video.get("src", "").strip()
        if not vurl or vurl in seen:
            continue
        seen.add(vurl)
        vurl = urljoin(embed_url, vurl)
        filename = build_media_filename(
            platform_id="telegram",
            author=channel,
            title=title,
            quality_label="orig",
            ext="mp4",
            index=len(items) + 1,
        )
        items.append(
            {
                "id": f"tg_v_{idx}",
                "type": "video",
                "title": title,
                "thumbnail": None,
                "source_url": url,
                "duration": None,
                "duration_label": None,
                "width": None,
                "height": None,
                "engine": "direct",
                "watermarked": False,
                "suggested_filename": filename,
                "qualities": [
                    {
                        "id": f"tg_v_orig_{idx}",
                        "kind": "video",
                        "label": "Original (MP4)",
                        "short_label": "Original",
                        "format_id": "direct",
                        "ext": "mp4",
                        "width": None,
                        "height": None,
                        "filesize": None,
                        "filesize_label": None,
                        "note": "MP4",
                        "direct_url": vurl,
                        "recommended": True,
                        "watermarked": False,
                        "needs_ffmpeg": False,
                    }
                ],
            }
        )

    # Photos (background-image in style attribute)
    for idx, photo in enumerate(soup.select(".tgme_widget_message_photo_wrap"), start=1):
        style = photo.get("style") or ""
        m = re.search(r"background-image:\s*url\(['\"]?(.*?)['\"]?\)", style)
        if not m:
            continue
        iurl = urljoin(embed_url, m.group(1))
        if iurl in seen:
            continue
        seen.add(iurl)
        filename = build_media_filename(
            platform_id="telegram",
            author=channel,
            title=title,
            quality_label="orig",
            ext="jpg",
            index=len(items) + 1,
        )
        items.append(
            {
                "id": f"tg_i_{idx}",
                "type": "image",
                "title": title,
                "thumbnail": iurl,
                "source_url": url,
                "duration": None,
                "duration_label": None,
                "width": None,
                "height": None,
                "engine": "direct",
                "watermarked": False,
                "suggested_filename": filename,
                "qualities": [
                    {
                        "id": f"tg_i_orig_{idx}",
                        "kind": "image",
                        "label": "Original (JPG)",
                        "short_label": "Original",
                        "format_id": "direct",
                        "ext": "jpg",
                        "width": None,
                        "height": None,
                        "filesize": None,
                        "filesize_label": None,
                        "note": "JPG",
                        "direct_url": iurl,
                        "recommended": True,
                        "watermarked": False,
                        "needs_ffmpeg": False,
                    }
                ],
            }
        )

    if not items:
        raise ValueError("Nenhuma mídia pública encontrada neste link do Telegram.")

    return {
        "url": url,
        "platform": platform,
        "mode": "social",
        "engine": "telegram",
        "title": title,
        "author": channel,
        "site_name": "Telegram",
        "thumbnail": items[0].get("thumbnail"),
        "description": title,
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": items,
    }


async def extract_vsco_or_og_fallback(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """Extracts high-resolution images/videos from OpenGraph/JSON-LD (great for VSCO, Pinterest, Imgur, etc.)."""
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=DEFAULT_HEADERS) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        html = resp.text
        final_url = str(resp.url)

    soup = BeautifulSoup(html, "html.parser")

    def meta_val(*names: str) -> Optional[str]:
        for name in names:
            el = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if el and el.get("content"):
                return el["content"].strip()
        return None

    title = meta_val("og:title", "twitter:title") or (soup.title.get_text(strip=True) if soup.title else platform["name"])
    author: Optional[str] = None

    if platform["id"] == "vsco":
        m = re.search(r"vsco\.co/([^/?#]+)", final_url)
        if m:
            author = m.group(1)
    elif platform["id"] == "pinterest":
        author = meta_val("pinterestapp:pinner", "author")

    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    # Check VSCO preloaded state if present
    if platform["id"] == "vsco":
        for script in soup.find_all("script"):
            txt = script.string or ""
            if "window.__PRELOADED_STATE__" in txt:
                m = re.search(r"window\.__PRELOADED_STATE__\s*=\s*(\{.*\})\s*;?\s*$", txt, flags=re.DOTALL)
                if m:
                    try:
                        state = json.loads(m.group(1))
                        medias = (state.get("medias") or {}).get("byId") or {}
                        for mid, mdata in medias.items():
                            media_info = mdata.get("media") or mdata
                            if media_info.get("isVideo") and media_info.get("videoUrl"):
                                vurl = media_info["videoUrl"]
                                if vurl.startswith("//"):
                                    vurl = f"https:{vurl}"
                                if vurl not in seen:
                                    seen.add(vurl)
                                    items.append(
                                        {
                                            "id": f"vsco_v_{mid}",
                                            "type": "video",
                                            "title": media_info.get("description") or title,
                                            "thumbnail": media_info.get("responsiveUrl"),
                                            "source_url": final_url,
                                            "duration": None,
                                            "duration_label": None,
                                            "width": media_info.get("width"),
                                            "height": media_info.get("height"),
                                            "engine": "direct",
                                            "watermarked": False,
                                            "suggested_filename": build_media_filename(
                                                platform_id="vsco",
                                                author=author,
                                                title=title,
                                                quality_label="orig",
                                                ext="mp4",
                                                index=len(items) + 1,
                                            ),
                                            "qualities": [
                                                {
                                                    "id": f"vsco_vq_{mid}",
                                                    "kind": "video",
                                                    "label": "Original (MP4)",
                                                    "short_label": "Original",
                                                    "format_id": "direct",
                                                    "ext": "mp4",
                                                    "width": media_info.get("width"),
                                                    "height": media_info.get("height"),
                                                    "filesize": None,
                                                    "filesize_label": None,
                                                    "note": "MP4",
                                                    "direct_url": vurl,
                                                    "recommended": True,
                                                    "watermarked": False,
                                                    "needs_ffmpeg": False,
                                                }
                                            ],
                                        }
                                    )
                            else:
                                rurl = media_info.get("responsiveUrl") or media_info.get("url")
                                if rurl:
                                    if rurl.startswith("//"):
                                        rurl = f"https:{rurl}"
                                    elif not rurl.startswith("http"):
                                        rurl = f"https://{rurl}"
                                    if rurl not in seen:
                                        seen.add(rurl)
                                        items.append(
                                            {
                                                "id": f"vsco_i_{mid}",
                                                "type": "image",
                                                "title": media_info.get("description") or title,
                                                "thumbnail": rurl,
                                                "source_url": final_url,
                                                "duration": None,
                                                "duration_label": None,
                                                "width": media_info.get("width"),
                                                "height": media_info.get("height"),
                                                "engine": "direct",
                                                "watermarked": False,
                                                "suggested_filename": build_media_filename(
                                                    platform_id="vsco",
                                                    author=author,
                                                    title=title,
                                                    quality_label="orig",
                                                    ext="jpg",
                                                    index=len(items) + 1,
                                                ),
                                                "qualities": [
                                                    {
                                                        "id": f"vsco_iq_{mid}",
                                                        "kind": "image",
                                                        "label": "Original (JPG)",
                                                        "short_label": "Original",
                                                        "format_id": "direct",
                                                        "ext": "jpg",
                                                        "width": media_info.get("width"),
                                                        "height": media_info.get("height"),
                                                        "filesize": None,
                                                        "filesize_label": None,
                                                        "note": "JPG",
                                                        "direct_url": rurl,
                                                        "recommended": True,
                                                        "watermarked": False,
                                                        "needs_ffmpeg": False,
                                                    }
                                                ],
                                            }
                                        )
                    except Exception:
                        pass

    # OG video fallback
    og_video = meta_val("og:video:secure_url", "og:video", "twitter:player:stream")
    if og_video and og_video not in seen and re.search(r"\.(mp4|webm|mov)(\?|$)", og_video, re.I):
        seen.add(og_video)
        items.append(
            {
                "id": "og_video_1",
                "type": "video",
                "title": title,
                "thumbnail": meta_val("og:image", "twitter:image"),
                "source_url": final_url,
                "duration": None,
                "duration_label": None,
                "width": None,
                "height": None,
                "engine": "direct",
                "watermarked": False,
                "suggested_filename": build_media_filename(
                    platform_id=platform["id"],
                    author=author,
                    title=title,
                    quality_label="orig",
                    ext="mp4",
                ),
                "qualities": [
                    {
                        "id": "og_v_orig",
                        "kind": "video",
                        "label": "Original (MP4)",
                        "short_label": "Original",
                        "format_id": "direct",
                        "ext": "mp4",
                        "width": None,
                        "height": None,
                        "filesize": None,
                        "filesize_label": None,
                        "note": "MP4",
                        "direct_url": og_video,
                        "recommended": True,
                        "watermarked": False,
                        "needs_ffmpeg": False,
                    }
                ],
            }
        )

    # OG image fallback (if no items yet)
    og_image = meta_val("og:image:secure_url", "og:image", "twitter:image:src", "twitter:image")
    if og_image and not items:
        upgraded = upgrade_image_url(urljoin(final_url, og_image))
        items.append(
            {
                "id": "og_img_1",
                "type": "image",
                "title": title,
                "thumbnail": upgraded,
                "source_url": final_url,
                "duration": None,
                "duration_label": None,
                "width": None,
                "height": None,
                "engine": "direct",
                "watermarked": False,
                "suggested_filename": build_media_filename(
                    platform_id=platform["id"],
                    author=author,
                    title=title,
                    quality_label="orig",
                    ext="jpg",
                ),
                "qualities": [
                    {
                        "id": "og_i_orig",
                        "kind": "image",
                        "label": "Original",
                        "short_label": "Original",
                        "format_id": "direct",
                        "ext": "jpg",
                        "width": None,
                        "height": None,
                        "filesize": None,
                        "filesize_label": None,
                        "note": "JPG",
                        "direct_url": upgraded,
                        "recommended": True,
                        "watermarked": False,
                        "needs_ffmpeg": False,
                    }
                ],
            }
        )

    if not items:
        raise ValueError("Nenhuma mídia encontrada nesta página.")

    return {
        "url": final_url,
        "platform": platform,
        "mode": "social",
        "engine": "og_fallback",
        "title": title,
        "author": author,
        "site_name": platform["name"],
        "thumbnail": items[0].get("thumbnail"),
        "description": meta_val("og:description", "description"),
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": items,
    }


NAV_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Dest": "document",
}


async def extract_twitter_fxtwitter(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """Fallback extractor for X/Twitter via public api.fxtwitter.com."""
    m = re.search(r"(?:x|twitter|fxtwitter|vxtwitter)\.com/([^/?#]+)/status/(\d+)", url, re.I)
    if not m:
        raise ValueError("Link do X/Twitter inválido.")
    screen_name, status_id = m.group(1), m.group(2)

    async with httpx.AsyncClient(timeout=18.0, follow_redirects=True, headers=DEFAULT_HEADERS) as client:
        resp = await client.get(f"https://api.fxtwitter.com/{screen_name}/status/{status_id}")
        resp.raise_for_status()
        payload = resp.json()

    tweet = payload.get("tweet") or {}
    author = ((tweet.get("author") or {}).get("screen_name")) or screen_name
    title = (tweet.get("text") or "").strip()[:120] or f"twitter_{status_id}"
    media_obj = tweet.get("media") or {}
    all_media = media_obj.get("all") or []

    items: list[dict[str, Any]] = []
    for idx, entry in enumerate(all_media, start=1):
        mtype = (entry.get("type") or "").lower()
        if mtype in ("video", "gif"):
            variants = entry.get("variants") or []
            mp4s = [
                v for v in variants
                if v.get("url") and (v.get("content_type") == "video/mp4" or ".mp4" in str(v.get("url")))
            ]
            mp4s.sort(key=lambda v: int(v.get("bitrate") or 0), reverse=True)
            qualities: list[dict[str, Any]] = []
            seen_u: set[str] = set()
            for v_idx, v in enumerate(mp4s):
                vu = v["url"]
                if vu in seen_u:
                    continue
                seen_u.add(vu)
                res_m = re.search(r"/(\d+)x(\d+)/", vu)
                h = int(res_m.group(2)) if res_m else None
                w = int(res_m.group(1)) if res_m else None
                label = f"{h}p" if h else (f"Variante {v_idx + 1}" if len(mp4s) > 1 else "Original")
                qualities.append(
                    {
                        "id": f"tw_{idx}_v{v_idx}",
                        "kind": "video",
                        "label": f"{label} (MP4)",
                        "short_label": f"{h}p" if h else "MP4",
                        "format_id": "direct",
                        "ext": "mp4",
                        "width": w,
                        "height": h,
                        "filesize": None,
                        "filesize_label": None,
                        "note": "Direto • MP4",
                        "direct_url": vu,
                        "direct_audio_url": None,
                        "recommended": v_idx == 0,
                        "watermarked": False,
                        "needs_ffmpeg": False,
                    }
                )
            if not qualities and entry.get("url"):
                qualities.append(
                    {
                        "id": f"tw_{idx}_v0",
                        "kind": "video",
                        "label": "Original (MP4)",
                        "short_label": "MP4",
                        "format_id": "direct",
                        "ext": "mp4",
                        "width": entry.get("width"),
                        "height": entry.get("height"),
                        "filesize": None,
                        "filesize_label": None,
                        "note": "Direto • MP4",
                        "direct_url": entry["url"],
                        "direct_audio_url": None,
                        "recommended": True,
                        "watermarked": False,
                        "needs_ffmpeg": False,
                    }
                )
            if qualities:
                items.append(
                    {
                        "id": f"tw_v_{idx}",
                        "type": "video",
                        "title": title,
                        "thumbnail": entry.get("thumbnail_url"),
                        "source_url": url,
                        "duration": entry.get("duration"),
                        "duration_label": format_duration(entry.get("duration")),
                        "width": qualities[0].get("width"),
                        "height": qualities[0].get("height"),
                        "engine": "direct",
                        "watermarked": False,
                        "suggested_filename": build_media_filename(
                            platform_id="twitter",
                            author=author,
                            title=title,
                            quality_label=qualities[0]["short_label"],
                            ext="mp4",
                            index=idx if len(all_media) > 1 else None,
                        ),
                        "qualities": qualities,
                    }
                )
        elif mtype == "photo" and entry.get("url"):
            iurl = upgrade_image_url(entry["url"])
            items.append(
                {
                    "id": f"tw_i_{idx}",
                    "type": "image",
                    "title": title,
                    "thumbnail": iurl,
                    "source_url": url,
                    "duration": None,
                    "duration_label": None,
                    "width": entry.get("width"),
                    "height": entry.get("height"),
                    "engine": "direct",
                    "watermarked": False,
                    "suggested_filename": build_media_filename(
                        platform_id="twitter",
                        author=author,
                        title=title,
                        quality_label="orig",
                        ext="jpg",
                        index=idx if len(all_media) > 1 else None,
                    ),
                    "qualities": [
                        {
                            "id": f"tw_iq_{idx}",
                            "kind": "image",
                            "label": "Original (JPG)",
                            "short_label": "Original",
                            "format_id": "direct",
                            "ext": "jpg",
                            "width": entry.get("width"),
                            "height": entry.get("height"),
                            "filesize": None,
                            "filesize_label": None,
                            "note": "JPG",
                            "direct_url": iurl,
                            "direct_audio_url": None,
                            "recommended": True,
                            "watermarked": False,
                            "needs_ffmpeg": False,
                        }
                    ],
                }
            )

    if not items:
        raise ValueError("Nenhuma mídia encontrada neste tweet.")

    return {
        "url": url,
        "platform": platform,
        "mode": "social",
        "engine": "fxtwitter",
        "title": title,
        "author": author,
        "site_name": "X / Twitter",
        "thumbnail": items[0].get("thumbnail"),
        "description": title,
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": items,
    }


async def extract_threads_public(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """
    Extracts public videos/images from Threads (threads.net / threads.com, including /share/ links).
    Uses curl UA to resolve /share/ redirects and browser navigate headers to load embedded JSON.
    """
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        # Resolve /share/ links cleanly using simple UA (returns canonical @user/post/... redirect)
        resolved = url
        if "/share/" in url:
            r_share = await client.get(url, headers={"User-Agent": "curl/8.0"})
            resolved = str(r_share.url)

        clean_url = resolved.replace("threads.net", "threads.com").split("?")[0]
        resp = await client.get(clean_url, headers=NAV_HEADERS)
        resp.raise_for_status()
        html = resp.text

    author_m = re.search(r"threads\.(?:com|net)/@([^/?#]+)", clean_url)
    author = author_m.group(1) if author_m else None

    soup = BeautifulSoup(html, "html.parser")
    og_title = soup.find("meta", attrs={"property": "og:title"})
    og_desc = soup.find("meta", attrs={"property": "og:description"})
    og_image = soup.find("meta", attrs={"property": "og:image"})
    title = (
        (og_desc["content"].strip()[:100] if og_desc and og_desc.get("content") else None)
        or (og_title["content"].strip()[:100] if og_title and og_title.get("content") else None)
        or f"threads_{author or 'post'}"
    )
    thumb = og_image["content"].strip() if og_image and og_image.get("content") else None

    items: list[dict[str, Any]] = []
    seen_videos: set[str] = set()

    # Extract embedded video_versions JSON arrays from Threads SSR scripts
    for m in re.finditer(r'"video_versions"\s*:\s*(\[\s*\{.*?\}\s*\])', html, flags=re.DOTALL):
        try:
            versions = json.loads(m.group(1))
        except Exception:
            continue
        if not isinstance(versions, list) or not versions:
            continue
        valid = [v for v in versions if isinstance(v, dict) and v.get("url")]
        if not valid:
            continue
        first_url = str(valid[0]["url"])
        # Deduplicate by path (ignore rotating query tokens)
        dedupe_key = first_url.split("?")[0]
        if dedupe_key in seen_videos:
            continue
        seen_videos.add(dedupe_key)

        qualities: list[dict[str, Any]] = []
        seen_q: set[str] = set()
        for v_idx, v in enumerate(valid):
            vurl = str(v["url"])
            qk = vurl.split("?")[0]
            if qk in seen_q:
                continue
            seen_q.add(qk)
            qualities.append(
                {
                    "id": f"thr_{len(items)+1}_v{v_idx}",
                    "kind": "video",
                    "label": "HD (MP4)" if v_idx == 0 else f"Qualidade {v_idx + 1} (MP4)",
                    "short_label": "HD" if v_idx == 0 else f"Q{v_idx+1}",
                    "format_id": "direct",
                    "ext": "mp4",
                    "width": v.get("width"),
                    "height": v.get("height"),
                    "filesize": None,
                    "filesize_label": None,
                    "note": "Direto • MP4",
                    "direct_url": vurl,
                    "direct_audio_url": None,
                    "recommended": v_idx == 0,
                    "watermarked": False,
                    "needs_ffmpeg": False,
                }
            )

        if qualities:
            idx = len(items) + 1
            items.append(
                {
                    "id": f"thr_v_{idx}",
                    "type": "video",
                    "title": title,
                    "thumbnail": thumb,
                    "source_url": clean_url,
                    "duration": None,
                    "duration_label": None,
                    "width": qualities[0].get("width"),
                    "height": qualities[0].get("height"),
                    "engine": "direct",
                    "watermarked": False,
                    "suggested_filename": build_media_filename(
                        platform_id="threads",
                        author=author,
                        title=title,
                        quality_label=qualities[0]["short_label"],
                        ext="mp4",
                        index=idx if idx > 1 else None,
                    ),
                    "qualities": qualities,
                }
            )

    if not items and thumb:
        items.append(
            {
                "id": "thr_i_1",
                "type": "image",
                "title": title,
                "thumbnail": thumb,
                "source_url": clean_url,
                "duration": None,
                "duration_label": None,
                "width": None,
                "height": None,
                "engine": "direct",
                "watermarked": False,
                "suggested_filename": build_media_filename(
                    platform_id="threads",
                    author=author,
                    title=title,
                    quality_label="orig",
                    ext="jpg",
                ),
                "qualities": [
                    {
                        "id": "thr_iq_1",
                        "kind": "image",
                        "label": "Original (JPG)",
                        "short_label": "Original",
                        "format_id": "direct",
                        "ext": "jpg",
                        "width": None,
                        "height": None,
                        "filesize": None,
                        "filesize_label": None,
                        "note": "JPG",
                        "direct_url": thumb,
                        "direct_audio_url": None,
                        "recommended": True,
                        "watermarked": False,
                        "needs_ffmpeg": False,
                    }
                ],
            }
        )

    if not items:
        raise ValueError("Nenhuma mídia pública encontrada neste post do Threads.")

    return {
        "url": clean_url,
        "platform": platform,
        "mode": "social",
        "engine": "threads_ssr",
        "title": title,
        "author": author,
        "site_name": "Threads",
        "thumbnail": thumb,
        "description": title,
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": items,
    }


async def extract_pinterest_public(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """
    Extracts direct MP4 videos (V_720P / V_480P / V_EXP7) and original-resolution images
    from Pinterest pin pages (including pin.it shortlinks).
    """
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=NAV_HEADERS) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        final_url = str(resp.url)
        html = resp.text

    # Canonical clean pin URL
    pin_m = re.search(r"/pin/(\d+)", final_url)
    pin_id = pin_m.group(1) if pin_m else "pin"

    soup = BeautifulSoup(html, "html.parser")
    def meta_val(*names: str) -> Optional[str]:
        for name in names:
            el = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if el and el.get("content"):
                return el["content"].strip()
        return None

    title = meta_val("og:title", "twitter:title") or (soup.title.get_text(strip=True) if soup.title else f"pinterest_{pin_id}")
    author = meta_val("pinterestapp:pinner", "author")
    thumb = meta_val("og:image", "twitter:image")

    # Find video entries inside Pinterest SSR JSON (`"V_720P":{"url":"https://v1.pinimg.com/...mp4","width":720,"height":960,"duration":16967,...}`)
    video_qualities: list[dict[str, Any]] = []
    seen_v: set[str] = set()
    duration_ms: Optional[int] = None

    for key_m in re.finditer(
        r'"(V_[A-Z0-9_]+)"\s*:\s*\{\s*"url"\s*:\s*"(https://[^"]+\.mp4)"(.*?)(?="V_|"captions_urls"|\})',
        html,
        flags=re.DOTALL,
    ):
        key_name = key_m.group(1)
        vurl = key_m.group(2)
        tail = key_m.group(3)
        if vurl in seen_v:
            continue
        seen_v.add(vurl)
        wm = re.search(r'"width"\s*:\s*(\d+)', tail)
        hm = re.search(r'"height"\s*:\s*(\d+)', tail)
        dm = re.search(r'"duration"\s*:\s*(\d+)', tail)
        tm = re.search(r'"thumbnail"\s*:\s*"(https://[^"]+)"', tail)
        w = int(wm.group(1)) if wm else None
        h = int(hm.group(1)) if hm else None
        if not duration_ms and dm:
            duration_ms = int(dm.group(1))
        if not thumb and tm:
            thumb = tm.group(1)
        res_label = f"{h}p" if h else key_name.replace("V_", "")
        video_qualities.append(
            {
                "id": f"pin_{key_name}",
                "kind": "video",
                "label": f"{res_label} (MP4)",
                "short_label": res_label,
                "format_id": "direct",
                "ext": "mp4",
                "width": w,
                "height": h,
                "filesize": None,
                "filesize_label": None,
                "note": "Direto • MP4",
                "direct_url": vurl,
                "direct_audio_url": None,
                "recommended": False,
                "watermarked": False,
                "needs_ffmpeg": False,
            }
        )

    # Broader fallback regex for any direct pinimg MP4 URL in HTML
    if not video_qualities:
        for u_m in re.finditer(r'https://v1\.pinimg\.com/videos/[^"\'\s<>\\]+\.mp4', html):
            vurl = u_m.group(0)
            if vurl in seen_v:
                continue
            seen_v.add(vurl)
            res_m = re.search(r"_(\d+)w\.mp4", vurl)
            w = int(res_m.group(1)) if res_m else None
            lbl = f"{w}w" if w else "HD"
            video_qualities.append(
                {
                    "id": f"pin_mp4_{len(video_qualities)}",
                    "kind": "video",
                    "label": f"{lbl} (MP4)",
                    "short_label": lbl,
                    "format_id": "direct",
                    "ext": "mp4",
                    "width": w,
                    "height": None,
                    "filesize": None,
                    "filesize_label": None,
                    "note": "Direto • MP4",
                    "direct_url": vurl,
                    "direct_audio_url": None,
                    "recommended": False,
                    "watermarked": False,
                    "needs_ffmpeg": False,
                }
            )

    if video_qualities:
        video_qualities.sort(
            key=lambda q: ((q.get("height") or 0) * (q.get("width") or 1), q.get("width") or 0),
            reverse=True,
        )
        video_qualities[0]["recommended"] = True
        best = video_qualities[0]
        dur_sec = duration_ms / 1000.0 if duration_ms else None
        return {
            "url": final_url,
            "platform": platform,
            "mode": "social",
            "engine": "pinterest_ssr",
            "title": title,
            "author": author,
            "site_name": "Pinterest",
            "thumbnail": thumb,
            "description": meta_val("og:description"),
            "no_watermark": False,
            "ffmpeg_available": has_ffmpeg(),
            "items": [
                {
                    "id": f"pin_v_{pin_id}",
                    "type": "video",
                    "title": title,
                    "thumbnail": thumb,
                    "source_url": final_url,
                    "duration": dur_sec,
                    "duration_label": format_duration(dur_sec),
                    "width": best.get("width"),
                    "height": best.get("height"),
                    "engine": "direct",
                    "watermarked": False,
                    "suggested_filename": build_media_filename(
                        platform_id="pinterest",
                        author=author,
                        title=title,
                        quality_label=best["short_label"],
                        ext="mp4",
                    ),
                    "qualities": video_qualities,
                }
            ],
        }

    # Image-only pin
    if thumb:
        upgraded = upgrade_image_url(thumb)
        return {
            "url": final_url,
            "platform": platform,
            "mode": "social",
            "engine": "pinterest_og",
            "title": title,
            "author": author,
            "site_name": "Pinterest",
            "thumbnail": upgraded,
            "description": meta_val("og:description"),
            "no_watermark": False,
            "ffmpeg_available": has_ffmpeg(),
            "items": [
                {
                    "id": f"pin_i_{pin_id}",
                    "type": "image",
                    "title": title,
                    "thumbnail": upgraded,
                    "source_url": final_url,
                    "duration": None,
                    "duration_label": None,
                    "width": None,
                    "height": None,
                    "engine": "direct",
                    "watermarked": False,
                    "suggested_filename": build_media_filename(
                        platform_id="pinterest",
                        author=author,
                        title=title,
                        quality_label="orig",
                        ext="jpg",
                    ),
                    "qualities": [
                        {
                            "id": f"pin_iq_{pin_id}",
                            "kind": "image",
                            "label": "Original (JPG)",
                            "short_label": "Original",
                            "format_id": "direct",
                            "ext": "jpg",
                            "width": None,
                            "height": None,
                            "filesize": None,
                            "filesize_label": None,
                            "note": "JPG",
                            "direct_url": upgraded,
                            "direct_audio_url": None,
                            "recommended": True,
                            "watermarked": False,
                            "needs_ffmpeg": False,
                        }
                    ],
                }
            ],
        }

    raise ValueError("Nenhuma mídia encontrada neste pin do Pinterest.")


async def extract_reddit_vxreddit(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """
    Fallback extractor for public Reddit posts (including /s/ share links) via vxreddit.com.
    Returns direct muxed MP4 URLs (with audio!) without requiring Reddit authentication.
    """
    from urllib.parse import parse_qs, unquote, urlparse

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        resolved = url
        if "/s/" in url:
            r_res = await client.get(url, headers=NAV_HEADERS)
            resolved = str(r_res.url)

        parsed = urlparse(resolved)
        vx_url = f"https://vxreddit.com{parsed.path}"
        resp = await client.get(vx_url, headers={"User-Agent": "Discordbot/2.0"})
        resp.raise_for_status()
        html = resp.text

    soup = BeautifulSoup(html, "html.parser")
    def meta_val(*names: str) -> Optional[str]:
        for name in names:
            el = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if el and el.get("content"):
                return el["content"].strip()
        return None

    title = meta_val("og:title", "twitter:title") or "reddit_media"
    author_m = re.search(r"/r/([^/]+)", parsed.path)
    author = f"r/{author_m.group(1)}" if author_m else "reddit"
    og_video = meta_val("og:video:secure_url", "og:video", "twitter:player:stream")
    og_image = meta_val("og:image", "twitter:image")

    if og_video:
        og_video = og_video.replace("&amp;", "&")
        qualities: list[dict[str, Any]] = []
        # vxreddit muxes video_url + audio_url on the fly into MP4!
        qs = parse_qs(urlparse(og_video).query)
        res_label = "HD"
        if "video_url" in qs:
            v_inner = unquote(qs["video_url"][0])
            rm = re.search(r"(?:CMAF|DASH)_(\d+)", v_inner)
            if rm:
                res_label = f"{rm.group(1)}p"

        qualities.append(
            {
                "id": "reddit_vx_mp4",
                "kind": "video",
                "label": f"{res_label} com áudio (MP4)",
                "short_label": res_label,
                "format_id": "direct",
                "ext": "mp4",
                "width": None,
                "height": int(res_label[:-1]) if res_label.endswith("p") else None,
                "filesize": None,
                "filesize_label": None,
                "note": "Com áudio • MP4",
                "direct_url": og_video,
                "direct_audio_url": None,
                "recommended": True,
                "watermarked": False,
                "needs_ffmpeg": False,
            }
        )

        return {
            "url": resolved,
            "platform": platform,
            "mode": "social",
            "engine": "vxreddit",
            "title": title,
            "author": author,
            "site_name": "Reddit",
            "thumbnail": og_image,
            "description": meta_val("og:description"),
            "no_watermark": False,
            "ffmpeg_available": has_ffmpeg(),
            "items": [
                {
                    "id": "reddit_v_1",
                    "type": "video",
                    "title": title,
                    "thumbnail": og_image,
                    "source_url": resolved,
                    "duration": None,
                    "duration_label": None,
                    "width": None,
                    "height": qualities[0]["height"],
                    "engine": "direct",
                    "watermarked": False,
                    "suggested_filename": build_media_filename(
                        platform_id="reddit",
                        author=author,
                        title=title,
                        quality_label=res_label,
                        ext="mp4",
                    ),
                    "qualities": qualities,
                }
            ],
        }

    if og_image:
        return {
            "url": resolved,
            "platform": platform,
            "mode": "social",
            "engine": "vxreddit",
            "title": title,
            "author": author,
            "site_name": "Reddit",
            "thumbnail": og_image,
            "description": meta_val("og:description"),
            "no_watermark": False,
            "ffmpeg_available": has_ffmpeg(),
            "items": [
                {
                    "id": "reddit_i_1",
                    "type": "image",
                    "title": title,
                    "thumbnail": og_image,
                    "source_url": resolved,
                    "duration": None,
                    "duration_label": None,
                    "width": None,
                    "height": None,
                    "engine": "direct",
                    "watermarked": False,
                    "suggested_filename": build_media_filename(
                        platform_id="reddit",
                        author=author,
                        title=title,
                        quality_label="orig",
                        ext="jpg",
                    ),
                    "qualities": [
                        {
                            "id": "reddit_iq_1",
                            "kind": "image",
                            "label": "Original (JPG)",
                            "short_label": "Original",
                            "format_id": "direct",
                            "ext": "jpg",
                            "width": None,
                            "height": None,
                            "filesize": None,
                            "filesize_label": None,
                            "note": "JPG",
                            "direct_url": og_image,
                            "direct_audio_url": None,
                            "recommended": True,
                            "watermarked": False,
                            "needs_ffmpeg": False,
                        }
                    ],
                }
            ],
        }

    raise ValueError("Nenhuma mídia pública encontrada neste post do Reddit.")
