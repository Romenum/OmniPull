from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Optional
from urllib.parse import quote, urljoin

import httpx
from bs4 import BeautifulSoup

from ..cookies_store import get_cookies_dict_for_url
from ..utils import build_media_filename, has_ffmpeg

NAV_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}


async def _fetch_text(
    url: str,
    extra_headers: Optional[dict[str, str]] = None,
    _retried_redirect: bool = False,
) -> tuple[str, str]:
    headers = {**NAV_HEADERS, **(extra_headers or {})}
    cookies = get_cookies_dict_for_url(url)
    html = ""
    final_url = url
    fetched = False

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=15.0, read=30.0, write=15.0, pool=15.0),
            follow_redirects=True,
            headers=headers,
        ) as client:
            resp = await client.get(url, cookies=cookies or None)
            if resp.status_code < 400:
                html, final_url = resp.text, str(resp.url)
                fetched = True
    except Exception:
        pass

    if not fetched:
        # Fallback with curl_cffi Chrome impersonation
        from curl_cffi import requests as creq

        resp_c = await asyncio.to_thread(
            creq.get,
            url,
            impersonate="chrome",
            headers=headers,
            cookies=cookies or None,
            timeout=20,
            allow_redirects=True,
        )
        if resp_c.status_code >= 400:
            raise ValueError(f"HTTP {resp_c.status_code} ao acessar {url}")
        html, final_url = resp_c.text, str(resp_c.url)

    # If a shortlink redirected to another domain (e.g. flic.kr -> flickr.com, fav.me -> deviantart.com)
    # and we have cookies for the destination domain, re-fetch so those cookies are actually sent.
    if not _retried_redirect and final_url != url:
        from urllib.parse import urlparse

        orig_host = (urlparse(url).hostname or "").lower()
        final_host = (urlparse(final_url).hostname or "").lower()
        if orig_host != final_host and get_cookies_dict_for_url(final_url):
            return await _fetch_text(final_url, extra_headers=extra_headers, _retried_redirect=True)

    return html, final_url


def _make_image_item(
    *,
    item_id: str,
    platform_id: str,
    author: Optional[str],
    title: str,
    source_url: str,
    qualities: list[dict[str, Any]],
    index: Optional[int] = None,
) -> dict[str, Any]:
    best = qualities[0]
    ext = best.get("ext") or "jpg"
    return {
        "id": item_id,
        "type": "image",
        "title": title,
        "thumbnail": best["direct_url"],
        "source_url": source_url,
        "duration": None,
        "duration_label": None,
        "width": best.get("width"),
        "height": best.get("height"),
        "engine": "direct",
        "watermarked": False,
        "suggested_filename": build_media_filename(
            platform_id=platform_id,
            author=author,
            title=title,
            quality_label=best.get("short_label"),
            ext=ext,
            index=index,
        ),
        "qualities": qualities,
    }


def _simple_image_quality(
    qid: str,
    url: str,
    label: str = "Original",
    short_label: str = "Original",
    width: Optional[int] = None,
    height: Optional[int] = None,
    recommended: bool = True,
) -> dict[str, Any]:
    ext = "png" if ".png" in url.lower() else ("webp" if ".webp" in url.lower() else "jpg")
    return {
        "id": qid,
        "kind": "image",
        "label": label,
        "short_label": short_label,
        "format_id": "direct",
        "ext": ext,
        "width": width,
        "height": height,
        "filesize": None,
        "filesize_label": None,
        "note": ext.upper(),
        "direct_url": url,
        "direct_audio_url": None,
        "recommended": recommended,
        "watermarked": False,
        "needs_ffmpeg": False,
    }


async def extract_artstation_public(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """Extracts full-resolution images and videos from ArtStation via public project JSON."""
    m = re.search(r"artstation\.com/(?:artwork|projects)/([A-Za-z0-9]+)", url)
    if not m:
        raise ValueError("Link de projeto do ArtStation não reconhecido.")
    hash_id = m.group(1)
    json_url = f"https://www.artstation.com/projects/{hash_id}.json"

    raw_text, _ = await _fetch_text(json_url, {"Accept": "application/json"})
    data = json.loads(raw_text)

    user = data.get("user") or {}
    author = user.get("username") or user.get("full_name") or "artstation"
    title = (data.get("title") or f"artstation_{hash_id}").strip()[:120]
    assets = data.get("assets") or []

    items: list[dict[str, Any]] = []
    for idx, asset in enumerate(assets, start=1):
        img_url = asset.get("image_url")
        if not img_url:
            continue
        w = asset.get("width")
        h = asset.get("height")
        dim = f"{w}×{h}" if w and h else "Original"
        q = _simple_image_quality(
            qid=f"as_{idx}",
            url=img_url,
            label=f"Original ({dim})" if w and h else "Original",
            short_label=dim,
            width=w,
            height=h,
            recommended=True,
        )
        items.append(
            _make_image_item(
                item_id=f"as_item_{idx}",
                platform_id="artstation",
                author=author,
                title=asset.get("title") or title,
                source_url=url,
                qualities=[q],
                index=idx if len(assets) > 1 else None,
            )
        )

    if not items:
        raise ValueError("Nenhuma mídia encontrada neste projeto do ArtStation.")

    return {
        "url": url,
        "platform": platform,
        "mode": "social",
        "engine": "artstation_api",
        "title": title,
        "author": author,
        "site_name": "ArtStation",
        "thumbnail": data.get("cover_url") or items[0].get("thumbnail"),
        "description": (data.get("description") or "")[:300] or None,
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": items,
    }


async def extract_flickr_public(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """Extracts highest-resolution Flickr photos (Original, 2K, 1600p, 1024p) from SSR modelExport."""
    html, final_url = await _fetch_text(url)

    # Shortlinks like flic.kr/p/... redirect to www.flickr.com/photos/...;
    # re-fetch using the resolved flickr.com URL so flickr.com cookies are sent.
    if "flic.kr" in url.lower() and "flickr.com" in final_url.lower():
        if get_cookies_dict_for_url(final_url):
            html, final_url = await _fetch_text(final_url)

    soup = BeautifulSoup(html, "html.parser")

    def meta_val(*names: str) -> Optional[str]:
        for name in names:
            el = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if el and el.get("content"):
                return el["content"].strip()
        return None

    title = meta_val("og:title", "twitter:title") or (soup.title.get_text(strip=True) if soup.title else "Flickr")
    author_m = re.search(r"flickr\.com/photos/([^/]+)", final_url)
    author = author_m.group(1) if author_m else None

    # Flickr embeds size variants in JS (`"sizes":{"o":{"url":"//live.staticflickr.com/..."},...}`)
    size_order = [
        ("o", "Original"),
        ("k", "2048px"),
        ("h", "1600px"),
        ("l", "1024px"),
        ("b", "1024px"),
        ("c", "800px"),
    ]
    qualities: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for code, label in size_order:
        pat = rf'"{code}"\s*:\s*\{{[^{{}}]*"url"\s*:\s*"([^"]+)"[^{{}}]*\}}'
        m = re.search(pat, html)
        if not m:
            continue
        raw_u = m.group(1).replace("\\/", "/")
        if raw_u.startswith("//"):
            raw_u = f"https:{raw_u}"
        if raw_u in seen_urls:
            continue
        seen_urls.add(raw_u)
        w_m = re.search(r'"width"\s*:\s*(\d+)', m.group(0))
        h_m = re.search(r'"height"\s*:\s*(\d+)', m.group(0))
        w = int(w_m.group(1)) if w_m else None
        h = int(h_m.group(1)) if h_m else None
        qualities.append(
            _simple_image_quality(
                qid=f"fl_{code}",
                url=raw_u,
                label=f"{label} ({w}×{h})" if w and h else label,
                short_label=label,
                width=w,
                height=h,
                recommended=len(qualities) == 0,
            )
        )

    if not qualities:
        og_img = meta_val("og:image", "twitter:image")
        if og_img:
            qualities.append(_simple_image_quality("fl_og", urljoin(final_url, og_img)))

    if not qualities:
        raise ValueError("Nenhuma foto pública encontrada neste link do Flickr.")

    item = _make_image_item(
        item_id="flickr_1",
        platform_id="flickr",
        author=author,
        title=title,
        source_url=final_url,
        qualities=qualities,
    )
    return {
        "url": final_url,
        "platform": platform,
        "mode": "social",
        "engine": "flickr_ssr",
        "title": title,
        "author": author,
        "site_name": "Flickr",
        "thumbnail": item["thumbnail"],
        "description": meta_val("og:description"),
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": [item],
    }


async def extract_behance_public(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """Extracts project gallery images from Behance SSR/HTML."""
    html, final_url = await _fetch_text(url)
    soup = BeautifulSoup(html, "html.parser")

    def meta_val(*names: str) -> Optional[str]:
        for name in names:
            el = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if el and el.get("content"):
                return el["content"].strip()
        return None

    title = meta_val("og:title", "twitter:title") or (soup.title.get_text(strip=True) if soup.title else "Behance")
    author = meta_val("author")

    # Collect high-res mir-s3-cdn-cf.behance.net/project_modules/... URLs
    raw_urls = re.findall(
        r"https://mir-s3-cdn-cf\.behance\.net/project_modules/[A-Za-z0-9_]+/[A-Za-z0-9_.-]+\.(?:jpg|jpeg|png|webp|gif)",
        html,
    )
    # Prefer max_1200 / fs / 1400 / source over disp
    by_filename: dict[str, tuple[int, str]] = {}
    rank_map = {"source": 5, "fs": 4, "1400": 3, "max_1200": 2, "disp": 1}

    for u in raw_urls:
        parts = u.split("/")
        fname = parts[-1]
        bucket = parts[-2] if len(parts) >= 2 else ""
        score = rank_map.get(bucket, 0)
        prev = by_filename.get(fname)
        if prev is None or score > prev[0]:
            by_filename[fname] = (score, u)

    items: list[dict[str, Any]] = []
    for idx, (_, u) in enumerate(by_filename.values(), start=1):
        q = _simple_image_quality(f"bh_{idx}", u, label="Alta Resolução", short_label="HD")
        items.append(
            _make_image_item(
                item_id=f"bh_item_{idx}",
                platform_id="behance",
                author=author,
                title=f"{title[:60]} #{idx}" if len(by_filename) > 1 else title,
                source_url=final_url,
                qualities=[q],
                index=idx if len(by_filename) > 1 else None,
            )
        )

    if not items:
        og_img = meta_val("og:image")
        if og_img:
            items.append(
                _make_image_item(
                    item_id="bh_og_1",
                    platform_id="behance",
                    author=author,
                    title=title,
                    source_url=final_url,
                    qualities=[_simple_image_quality("bh_og", og_img)],
                )
            )

    if not items:
        raise ValueError("Nenhuma mídia encontrada neste projeto do Behance.")

    return {
        "url": final_url,
        "platform": platform,
        "mode": "social",
        "engine": "behance_ssr",
        "title": title,
        "author": author,
        "site_name": "Behance",
        "thumbnail": items[0]["thumbnail"],
        "description": meta_val("og:description"),
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": items,
    }


async def extract_deviantart_public(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """Extracts DeviantArt artwork via public oEmbed + SSR fallback (supports cookies for mature works)."""
    oembed_url = f"https://backend.deviantart.com/oembed?url={quote(url, safe='')}"
    try:
        raw_oembed, _ = await _fetch_text(oembed_url, {"Accept": "application/json"})
        data = json.loads(raw_oembed)
        img_url = data.get("fullsize_url") or data.get("url") or data.get("thumbnail_url")
        if img_url:
            title = (data.get("title") or "DeviantArt").strip()[:120]
            author = data.get("author_name")
            q = _simple_image_quality(
                "da_1",
                img_url,
                label="Original" if data.get("fullsize_url") else "Alta Resolução",
                short_label="Original",
                width=data.get("width"),
                height=data.get("height"),
            )
            item = _make_image_item(
                item_id="da_item_1",
                platform_id="deviantart",
                author=author,
                title=title,
                source_url=url,
                qualities=[q],
            )
            return {
                "url": url,
                "platform": platform,
                "mode": "social",
                "engine": "deviantart_oembed",
                "title": title,
                "author": author,
                "site_name": "DeviantArt",
                "thumbnail": item["thumbnail"],
                "description": None,
                "no_watermark": False,
                "ffmpeg_available": has_ffmpeg(),
                "items": [item],
            }
    except Exception:
        pass

    # Fallback to HTML/OG with cookies
    html, final_url = await _fetch_text(url)
    soup = BeautifulSoup(html, "html.parser")
    og_img = soup.find("meta", attrs={"property": "og:image"})
    og_title = soup.find("meta", attrs={"property": "og:title"})
    if og_img and og_img.get("content"):
        title = (og_title["content"].strip()[:120] if og_title and og_title.get("content") else "DeviantArt")
        item = _make_image_item(
            item_id="da_og_1",
            platform_id="deviantart",
            author=None,
            title=title,
            source_url=final_url,
            qualities=[_simple_image_quality("da_og", og_img["content"].strip())],
        )
        return {
            "url": final_url,
            "platform": platform,
            "mode": "social",
            "engine": "deviantart_og",
            "title": title,
            "author": None,
            "site_name": "DeviantArt",
            "thumbnail": item["thumbnail"],
            "description": None,
            "no_watermark": False,
            "ffmpeg_available": has_ffmpeg(),
            "items": [item],
        }

    raise ValueError("Nenhuma obra pública encontrada neste link do DeviantArt (se for +18, configure seus cookies nos Ajustes).")


async def extract_500px_public(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    """Extracts high-resolution photography from 500px via GraphQL (api-neo.500px.com) with HTML fallback."""
    photo_m = re.search(r"500px\.com/photo/([A-Za-z0-9_-]+)", url)
    if photo_m:
        photo_id = photo_m.group(1)
        import uuid

        gql_payload = {
            "operationName": "getPhotoById",
            "variables": {"id": photo_id},
            "query": (
                "query getPhotoById($id: ID!) { "
                "getPhotoById(id: $id) { "
                "id title description width height "
                "uploader { username displayName } "
                "urls { size_600 size_1024 size_2048 size_4k } "
                "} }"
            ),
        }
        cookies = get_cookies_dict_for_url("https://500px.com")
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=15.0, read=25.0, write=15.0, pool=15.0),
                follow_redirects=True,
            ) as client:
                r = await client.post(
                    "https://api-neo.500px.com/graphql",
                    json=gql_payload,
                    cookies=cookies or None,
                    headers={
                        "User-Agent": NAV_HEADERS["User-Agent"],
                        "Content-Type": "application/json",
                        "Origin": "https://500px.com",
                        "Referer": "https://500px.com/",
                        "x-500px-device-id": str(uuid.uuid4()),
                    },
                )
                if r.status_code == 200:
                    photo = ((r.json().get("data") or {}).get("getPhotoById")) or None
                    if photo and photo.get("urls"):
                        urls_obj = photo["urls"]
                        uploader = photo.get("uploader") or {}
                        author = uploader.get("username") or uploader.get("displayName")
                        title = (photo.get("title") or f"500px_{photo_id}").strip()[:120]
                        orig_w = photo.get("width")
                        orig_h = photo.get("height")

                        qualities: list[dict[str, Any]] = []
                        seen_u: set[str] = set()
                        u_1024 = urls_obj.get("size_1024")
                        u_2048 = urls_obj.get("size_2048")
                        u_4k = urls_obj.get("size_4k")

                        candidates: list[tuple[str, str, str]] = []
                        if u_4k and u_4k != u_1024 and u_4k != u_2048:
                            candidates.append(("size_4k", u_4k, "4K"))
                        if u_2048 and u_2048 != u_1024:
                            candidates.append(("size_2048", u_2048, "2048px"))
                        if u_1024:
                            candidates.append(("size_1024", u_1024, "1024px"))
                        if urls_obj.get("size_600"):
                            candidates.append(("size_600", urls_obj["size_600"], "600px"))

                        for key, u, lbl in candidates:
                            if not u or u in seen_u:
                                continue
                            seen_u.add(u)
                            qualities.append(
                                _simple_image_quality(
                                    qid=f"500px_{key}",
                                    url=u,
                                    label=f"{lbl} (Máxima disponível)" if len(qualities) == 0 else lbl,
                                    short_label=lbl,
                                    width=orig_w if (len(qualities) == 0 and lbl in ("4K", "2048px")) else None,
                                    height=orig_h if (len(qualities) == 0 and lbl in ("4K", "2048px")) else None,
                                    recommended=len(qualities) == 0,
                                )
                            )

                        if qualities:
                            item = _make_image_item(
                                item_id=f"500px_{photo_id}",
                                platform_id="500px",
                                author=author,
                                title=title,
                                source_url=url,
                                qualities=qualities,
                            )
                            return {
                                "url": url,
                                "platform": platform,
                                "mode": "social",
                                "engine": "500px_graphql",
                                "title": title,
                                "author": author,
                                "site_name": "500px",
                                "thumbnail": item["thumbnail"],
                                "description": (photo.get("description") or "")[:300] or None,
                                "no_watermark": False,
                                "ffmpeg_available": has_ffmpeg(),
                                "items": [item],
                            }
        except Exception:
            pass

    html, final_url = await _fetch_text(url)
    soup = BeautifulSoup(html, "html.parser")

    def meta_val(*names: str) -> Optional[str]:
        for name in names:
            el = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if el and el.get("content"):
                return el["content"].strip()
        return None

    title = meta_val("og:title", "twitter:title") or (soup.title.get_text(strip=True) if soup.title else "500px")
    author = meta_val("author")

    # Prefer 2048px CDN URL if embedded in SSR state
    cdn_urls = re.findall(r"https://drscdn\.500px\.org/photo/\d+/[^\"'\s<>\\]+", html)
    best_url = None
    for cu in cdn_urls:
        if "2048" in cu or "m%3D2048" in cu:
            best_url = cu.replace("\\u0026", "&")
            break
    if not best_url and cdn_urls:
        best_url = cdn_urls[0].replace("\\u0026", "&")
    if not best_url:
        best_url = meta_val("og:image", "twitter:image")

    if not best_url:
        raise ValueError("Nenhuma foto pública encontrada neste link do 500px.")

    item = _make_image_item(
        item_id="500px_1",
        platform_id="500px",
        author=author,
        title=title,
        source_url=final_url,
        qualities=[_simple_image_quality("500px_q1", best_url, label="Alta Resolução", short_label="HD")],
    )
    return {
        "url": final_url,
        "platform": platform,
        "mode": "social",
        "engine": "500px_ssr",
        "title": title,
        "author": author,
        "site_name": "500px",
        "thumbnail": item["thumbnail"],
        "description": meta_val("og:description"),
        "no_watermark": False,
        "ffmpeg_available": has_ffmpeg(),
        "items": [item],
    }
