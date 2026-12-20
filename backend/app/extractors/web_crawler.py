from __future__ import annotations

import json
import re
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from ..platforms import extract_domain
from ..utils import (
    build_media_filename,
    format_bytes,
    guess_ext_from_url_or_ct,
    has_ffmpeg,
    upgrade_image_url,
)

CRAWL_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/*,video/*;q=0.8,*/*;q=0.5",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}

IMAGE_EXT_RE = re.compile(r"\.(jpe?g|png|webp|gif|avif)(\?|$)", re.IGNORECASE)
VIDEO_EXT_RE = re.compile(r"\.(mp4|webm|mov|m4v)(\?|$)", re.IGNORECASE)
TRACKING_PATTERNS = re.compile(
    r"(doubleclick|googlesyndication|googletagmanager|google-analytics|facebook\.com/tr|"
    r"pixel\.|beacon\.|blank\.gif|spacer\.gif|1x1\.|data:image/svg\+xml)",
    re.IGNORECASE,
)


def _parse_srcset(srcset: str, base_url: str) -> list[tuple[str, int]]:
    candidates: list[tuple[str, int]] = []
    if not srcset:
        return candidates
    for part in srcset.split(","):
        tokens = part.strip().split()
        if not tokens:
            continue
        raw_url = tokens[0]
        if raw_url.startswith("data:"):
            continue
        abs_url = urljoin(base_url, raw_url)
        width = 0
        if len(tokens) > 1:
            descriptor = tokens[1].lower()
            m_w = re.match(r"(\d+)w", descriptor)
            m_x = re.match(r"([\d.]+)x", descriptor)
            if m_w:
                width = int(m_w.group(1))
            elif m_x:
                width = int(float(m_x.group(1)) * 1000)
        candidates.append((abs_url, width))
    candidates.sort(key=lambda pair: pair[1], reverse=True)
    return candidates


def _safe_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    try:
        m = re.match(r"(\d+)", str(val).strip())
        if m:
            n = int(m.group(1))
            return n if n > 0 else None
    except Exception:
        return None
    return None


def _normalize_dedupe_key(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"


async def crawl_webpage_media(
    url: str,
    platform: dict[str, Any],
    deep_crawl: bool = False,
) -> dict[str, Any]:
    async with httpx.AsyncClient(
        timeout=25.0,
        follow_redirects=True,
        headers=CRAWL_HEADERS,
    ) as client:
        # Handle direct media URLs cleanly
        head_resp = None
        try:
            head_resp = await client.head(url)
        except Exception:
            pass

        if head_resp and head_resp.status_code < 400:
            ct = (head_resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            if ct.startswith("image/") or ct.startswith("video/"):
                final_url = str(head_resp.url)
                domain = extract_domain(final_url)
                ext = guess_ext_from_url_or_ct(final_url, ct, default="mp4" if ct.startswith("video/") else "jpg")
                mtype = "video" if ct.startswith("video/") else ("gif" if ext == "gif" else "image")
                cl = _safe_int(head_resp.headers.get("content-length"))
                filename = build_media_filename(
                    platform_id="webpage",
                    site_name=domain,
                    title=urlparse(final_url).path.rsplit("/", 1)[-1].rsplit(".", 1)[0] or "midia",
                    quality_label="orig",
                    ext=ext,
                )
                return {
                    "url": final_url,
                    "platform": platform,
                    "mode": "webpage",
                    "engine": "direct",
                    "title": filename,
                    "author": None,
                    "site_name": domain,
                    "thumbnail": final_url if mtype != "video" else None,
                    "description": f"Arquivo direto ({ct})",
                    "no_watermark": False,
                    "ffmpeg_available": False,
                    "items": [
                        {
                            "id": "direct_1",
                            "type": mtype,
                            "title": filename,
                            "thumbnail": final_url if mtype != "video" else None,
                            "source_url": final_url,
                            "duration": None,
                            "duration_label": None,
                            "width": None,
                            "height": None,
                            "engine": "direct",
                            "watermarked": False,
                            "suggested_filename": filename,
                            "qualities": [
                                {
                                    "id": "direct_q_1",
                                    "kind": "video" if mtype == "video" else "image",
                                    "label": f"Original ({ext.upper()})",
                                    "short_label": ext.upper(),
                                    "format_id": "direct",
                                    "ext": ext,
                                    "width": None,
                                    "height": None,
                                    "filesize": cl,
                                    "filesize_label": None,
                                    "note": ext.upper(),
                                    "direct_url": final_url,
                                    "recommended": True,
                                    "watermarked": False,
                                    "needs_ffmpeg": False,
                                }
                            ],
                        }
                    ],
                }

        resp = await client.get(url)
        resp.raise_for_status()
        final_url = str(resp.url)
        html = resp.text

    soup = BeautifulSoup(html, "html.parser")
    domain = extract_domain(final_url)

    def meta_val(*names: str) -> Optional[str]:
        for name in names:
            el = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if el and el.get("content"):
                return el["content"].strip()
        return None

    site_name = meta_val("og:site_name") or domain or "site"
    page_title = (
        meta_val("og:title", "twitter:title")
        or (soup.title.get_text(" ", strip=True) if soup.title else "")
        or site_name
    )
    page_title = re.sub(r"\s+", " ", page_title).strip()[:120]

    # Store candidates keyed by normalized URL so we keep highest quality variant
    candidates: dict[str, dict[str, Any]] = {}

    def register_media(
        media_url: str,
        *,
        media_type: str,
        alt: Optional[str] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        poster: Optional[str] = None,
        variants: Optional[list[tuple[str, int]]] = None,
        source_tag: str = "page",
    ) -> None:
        if not media_url or media_url.startswith("data:") or media_url.startswith("blob:"):
            return
        abs_url = upgrade_image_url(urljoin(final_url, media_url.strip()))
        if not abs_url.startswith(("http://", "https://")):
            return
        if TRACKING_PATTERNS.search(abs_url):
            return
        ext = guess_ext_from_url_or_ct(abs_url, default="mp4" if media_type == "video" else "jpg")
        if ext == "svg":
            return
        if media_type == "image" and ext == "gif":
            media_type = "gif"

        key = _normalize_dedupe_key(abs_url)
        existing = candidates.get(key)
        score = (width or 0) * (height or 0) if (width and height) else (width or 0)
        if existing:
            if score > existing["score"]:
                existing["url"] = abs_url
                existing["width"] = width or existing["width"]
                existing["height"] = height or existing["height"]
                existing["score"] = score
            if variants:
                existing_urls = {v[0] for v in existing["variants"]}
                for vu, vw in variants:
                    if vu not in existing_urls:
                        existing["variants"].append((vu, vw))
            return

        candidates[key] = {
            "url": abs_url,
            "type": media_type,
            "ext": ext,
            "alt": (alt or "").strip()[:80] or None,
            "width": width,
            "height": height,
            "poster": urljoin(final_url, poster) if poster else None,
            "variants": list(variants or []),
            "source_tag": source_tag,
            "score": score,
        }

    # 1. OpenGraph / Twitter meta images & videos
    for prop in ("og:video:secure_url", "og:video", "twitter:player:stream"):
        val = meta_val(prop)
        if val and VIDEO_EXT_RE.search(val):
            register_media(val, media_type="video", alt=page_title, source_tag="meta")

    for prop in ("og:image:secure_url", "og:image", "twitter:image:src", "twitter:image"):
        val = meta_val(prop)
        if val:
            register_media(
                val,
                media_type="image",
                alt=page_title,
                width=_safe_int(meta_val("og:image:width")),
                height=_safe_int(meta_val("og:image:height")),
                source_tag="meta",
            )

    # 2. <video> and <source>
    for video in soup.find_all("video"):
        poster = video.get("poster")
        w = _safe_int(video.get("width"))
        h = _safe_int(video.get("height"))
        if video.get("src"):
            register_media(video["src"], media_type="video", width=w, height=h, poster=poster, source_tag="video")
        for src in video.find_all("source"):
            surl = src.get("src") or src.get("data-src")
            if surl:
                register_media(surl, media_type="video", width=w, height=h, poster=poster, source_tag="video")

    # 3. <picture><source srcset>
    for pic in soup.find_all("picture"):
        best_url = None
        best_w = 0
        all_variants: list[tuple[str, int]] = []
        for src in pic.find_all("source"):
            ss = src.get("srcset") or src.get("data-srcset") or ""
            parsed = _parse_srcset(ss, final_url)
            if parsed:
                all_variants.extend(parsed)
                if parsed[0][1] >= best_w:
                    best_url, best_w = parsed[0]
        img = pic.find("img")
        alt = img.get("alt") if img else None
        w = _safe_int(img.get("width")) if img else None
        h = _safe_int(img.get("height")) if img else None
        if best_url:
            register_media(
                best_url,
                media_type="image",
                alt=alt,
                width=best_w or w,
                height=h,
                variants=all_variants[:5],
                source_tag="picture",
            )

    # 4. <img> tags (src, srcset, lazy data attributes)
    # Skip thumbnails that are wrapped inside an <a> pointing directly to a full-size image/video
    lazy_attrs = ("data-src", "data-original", "data-lazy-src", "data-hi-res-src", "data-full-src", "data-url")
    for img in soup.find_all("img"):
        parent_a = img.find_parent("a", href=True)
        if parent_a:
            p_href = parent_a["href"].strip()
            if VIDEO_EXT_RE.search(p_href) or IMAGE_EXT_RE.search(p_href):
                continue

        alt = img.get("alt")
        w = _safe_int(img.get("width") or img.get("data-width"))
        h = _safe_int(img.get("height") or img.get("data-height"))

        ss = img.get("srcset") or img.get("data-srcset") or ""
        variants = _parse_srcset(ss, final_url)
        chosen_url = variants[0][0] if variants else None
        chosen_w = variants[0][1] if variants and variants[0][1] else w

        if not chosen_url:
            for attr in lazy_attrs:
                val = img.get(attr)
                if val and not val.startswith("data:"):
                    chosen_url = val
                    break
        if not chosen_url:
            chosen_url = img.get("src")

        if chosen_url:
            register_media(
                chosen_url,
                media_type="image",
                alt=alt,
                width=chosen_w,
                height=h,
                variants=variants[:5],
                source_tag="img",
            )

    # 5. Direct media links <a href="...jpg/mp4/...">
    subpage_links: list[str] = []
    seen_subpages: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        child_img = a.find("img")
        child_thumb = None
        if child_img:
            child_thumb = (
                child_img.get("data-src")
                or child_img.get("data-original")
                or child_img.get("src")
            )
            if child_thumb and child_thumb.startswith("data:"):
                child_thumb = None
        if VIDEO_EXT_RE.search(href):
            register_media(
                href,
                media_type="video",
                alt=(child_img.get("alt") if child_img else None) or a.get_text(strip=True) or None,
                poster=child_thumb,
                source_tag="link",
            )
        elif IMAGE_EXT_RE.search(href):
            register_media(
                href,
                media_type="image",
                alt=(child_img.get("alt") if child_img else None) or a.get_text(strip=True) or None,
                poster=child_thumb,
                source_tag="link",
            )
        elif deep_crawl and child_img and not href.startswith(("#", "javascript:", "mailto:")):
            abs_href = urljoin(final_url, href)
            if abs_href.startswith(("http://", "https://")) and abs_href != final_url and abs_href not in seen_subpages:
                seen_subpages.add(abs_href)
                subpage_links.append(abs_href)

    # 5b. Deep crawl: follow thumbnail wrapper links to HTML sub-pages (up to 24)
    if deep_crawl and subpage_links:
        import asyncio

        sem = asyncio.Semaphore(6)

        async def _probe_subpage(client: httpx.AsyncClient, sub_url: str) -> None:
            async with sem:
                try:
                    r = await client.get(sub_url)
                    if r.status_code >= 400:
                        return
                    ct = (r.headers.get("content-type") or "").lower()
                    if ct.startswith("image/"):
                        register_media(str(r.url), media_type="image", source_tag="link")
                        return
                    if ct.startswith("video/"):
                        register_media(str(r.url), media_type="video", source_tag="link")
                        return
                    sub_soup = BeautifulSoup(r.text, "html.parser")
                    for prop in ("og:video:secure_url", "og:video"):
                        el = sub_soup.find("meta", attrs={"property": prop})
                        if el and el.get("content"):
                            register_media(el["content"].strip(), media_type="video", source_tag="link")
                            return
                    for prop in ("og:image:secure_url", "og:image"):
                        el = sub_soup.find("meta", attrs={"property": prop})
                        if el and el.get("content"):
                            register_media(urljoin(str(r.url), el["content"].strip()), media_type="image", source_tag="link")
                            return
                except Exception:
                    pass

        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers=CRAWL_HEADERS) as sub_client:
            await asyncio.gather(*(_probe_subpage(sub_client, u) for u in subpage_links[:120]))

    # 6. Inline CSS background-image URLs
    for el in soup.find_all(style=True):
        style = el.get("style") or ""
        for m in re.finditer(r"background-image\s*:\s*url\(['\"]?(.*?)['\"]?\)", style, re.IGNORECASE):
            bg_url = m.group(1).strip()
            if IMAGE_EXT_RE.search(bg_url):
                register_media(bg_url, media_type="image", source_tag="css")

    # 7. JSON-LD embedded media URLs
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                content_url = node.get("contentUrl")
                if isinstance(content_url, str):
                    if VIDEO_EXT_RE.search(content_url):
                        register_media(content_url, media_type="video", alt=node.get("name"), source_tag="jsonld")
                    elif IMAGE_EXT_RE.search(content_url):
                        register_media(
                            content_url,
                            media_type="image",
                            alt=node.get("name"),
                            width=_safe_int(node.get("width")),
                            height=_safe_int(node.get("height")),
                            source_tag="jsonld",
                        )
                img_field = node.get("image")
                if isinstance(img_field, str):
                    register_media(img_field, media_type="image", alt=node.get("name"), source_tag="jsonld")
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for el in node:
                    walk(el)

        walk(data)

    # Sort: videos first, then direct linked full-res media, then larger images
    def sort_key(item: dict[str, Any]) -> tuple:
        type_rank = 0 if item["type"] == "video" else (1 if item["type"] == "gif" else 2)
        link_rank = 0 if item["source_tag"] == "link" else 1
        return (type_rank, link_rank, -item["score"])

    ordered = sorted(candidates.values(), key=sort_key)[:250]

    # Probe Content-Length in parallel for the top 40 items so file size is shown
    if ordered:
        import asyncio

        head_sem = asyncio.Semaphore(10)

        async def _probe_size(client: httpx.AsyncClient, entry: dict[str, Any]) -> None:
            async with head_sem:
                try:
                    hr = await client.head(entry["url"])
                    if hr.status_code < 400:
                        cl = _safe_int(hr.headers.get("content-length"))
                        if cl:
                            entry["filesize"] = cl
                except Exception:
                    pass

        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True, headers=CRAWL_HEADERS) as h_client:
            await asyncio.gather(*(_probe_size(h_client, e) for e in ordered[:40]))

    items: list[dict[str, Any]] = []
    for idx, entry in enumerate(ordered, start=1):
        mtype = entry["type"]
        ext = entry["ext"]
        w = entry["width"]
        h = entry["height"]
        dim_label = f"{w}×{h}" if (w and h) else (f"{w}w" if w else "Original")

        qualities: list[dict[str, Any]] = []
        if entry["variants"] and len(entry["variants"]) > 1:
            seen_q: set[str] = set()
            for v_idx, (vu, vw) in enumerate(entry["variants"]):
                if vu in seen_q:
                    continue
                seen_q.add(vu)
                v_ext = guess_ext_from_url_or_ct(vu, default=ext)
                q_label = f"{vw}px" if vw else "Variante"
                qualities.append(
                    {
                        "id": f"web_{idx}_v{v_idx}",
                        "kind": "video" if mtype == "video" else "image",
                        "label": q_label + (f" ({v_ext.upper()})" if v_ext else ""),
                        "short_label": f"{vw}w" if vw else v_ext.upper(),
                        "format_id": "direct",
                        "ext": v_ext,
                        "width": vw or None,
                        "height": None,
                        "filesize": None,
                        "filesize_label": None,
                        "note": v_ext.upper(),
                        "direct_url": vu,
                        "recommended": v_idx == 0,
                        "watermarked": False,
                        "needs_ffmpeg": False,
                    }
                )
        else:
            qualities.append(
                {
                    "id": f"web_{idx}_q0",
                    "kind": "video" if mtype == "video" else "image",
                    "label": f"{dim_label} ({ext.upper()})",
                    "short_label": dim_label if dim_label != "Original" else ext.upper(),
                    "format_id": "direct",
                    "ext": ext,
                    "width": w,
                    "height": h,
                    "filesize": entry.get("filesize"),
                    "filesize_label": format_bytes(entry.get("filesize")),
                    "note": ext.upper(),
                    "direct_url": entry["url"],
                    "recommended": True,
                    "watermarked": False,
                    "needs_ffmpeg": False,
                }
            )

        item_title = entry["alt"] or f"{page_title} #{idx}"
        filename = build_media_filename(
            platform_id="webpage",
            site_name=site_name,
            title=page_title,
            quality_label=qualities[0]["short_label"] if mtype == "video" else None,
            ext=qualities[0]["ext"],
            index=idx,
        )
        items.append(
            {
                "id": f"web_{idx}",
                "type": mtype,
                "title": item_title,
                "thumbnail": entry["poster"] or (None if mtype == "video" else entry["url"]),
                "source_url": final_url,
                "duration": None,
                "duration_label": None,
                "width": w,
                "height": h,
                "engine": "direct",
                "watermarked": False,
                "source_tag": entry["source_tag"],
                "suggested_filename": filename,
                "qualities": qualities,
            }
        )

    return {
        "url": final_url,
        "platform": platform,
        "mode": "webpage",
        "engine": "crawler",
        "title": page_title,
        "author": None,
        "site_name": site_name,
        "thumbnail": meta_val("og:image", "twitter:image") or (items[0]["thumbnail"] if items else None),
        "description": meta_val("og:description", "description"),
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": items,
    }
