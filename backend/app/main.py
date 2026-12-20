from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote, urlparse

import httpx
import yt_dlp
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from .cookies_store import (
    delete_cookies_file,
    get_cookies_dict_for_url,
    get_cookies_file_path,
    get_cookies_summary,
    save_cookies_content,
)
from .extractors.photo_niche import (
    extract_500px_public,
    extract_artstation_public,
    extract_behance_public,
    extract_deviantart_public,
    extract_flickr_public,
)
from .extractors.social_extra import (
    extract_pinterest_public,
    extract_reddit_vxreddit,
    extract_telegram_public,
    extract_threads_public,
    extract_tiktok_tikwm,
    extract_twitter_fxtwitter,
    extract_vsco_or_og_fallback,
)
from .extractors.web_crawler import crawl_webpage_media
from .extractors.ytdlp_extractor import extract_with_ytdlp
from .platforms import detect_platform, list_all_platforms
from .progress import create_job, fail_job, finish_job, get_job, update_job
from .telegram_client import (
    download_telegram_media,
    extract_telegram_mtproto,
    get_telegram_status,
    get_telegram_thumb_bytes,
    logout_telegram,
    send_telegram_code,
    verify_telegram_code,
)
from .utils import (
    build_media_filename,
    build_zip_filename,
    get_ffmpeg_path,
    has_ffmpeg,
    is_safe_public_url,
    is_valid_http_url,
    normalize_url,
    sanitize_filename,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("universal-downloader")

app = FastAPI(
    title="Universal Downloader API",
    version="1.0.0",
    description="API de extração e download de mídias de redes sociais e páginas da internet.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Suggested-Filename", "X-File-Size"],
)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}


class DetectRequest(BaseModel):
    url: str


class ExtractRequest(BaseModel):
    url: str
    force_crawl: bool = False
    deep_crawl: bool = False


class DownloadRequest(BaseModel):
    source_url: str
    direct_url: Optional[str] = None
    direct_audio_url: Optional[str] = None
    engine: str = "direct"  # "direct" | "ytdlp"
    format_id: Optional[str] = None
    ext: str = "mp4"
    filename: Optional[str] = None
    kind: str = "video"  # "video" | "image" | "gif" | "audio"
    needs_ffmpeg: bool = False
    platform_id: Optional[str] = None
    author: Optional[str] = None
    site_name: Optional[str] = None
    title: Optional[str] = None
    quality_label: Optional[str] = None
    job_id: Optional[str] = None


class BatchDownloadRequest(BaseModel):
    items: list[DownloadRequest] = Field(min_length=1, max_length=300)
    zip_filename: Optional[str] = None
    platform_id: str = "webpage"
    author: Optional[str] = None
    site_name: Optional[str] = None
    title: Optional[str] = None
    job_id: Optional[str] = None


class CookiesUploadRequest(BaseModel):
    content: str
    merge: bool = True


class TelegramSendCodeRequest(BaseModel):
    api_id: int
    api_hash: str
    phone: str


class TelegramVerifyRequest(BaseModel):
    code: str = ""
    password: Optional[str] = None


def _get_local_ips() -> list[str]:
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if not ip.startswith("127.") and ip not in ips:
            ips.insert(0, ip)
    except Exception:
        pass
    return ips


def _cleanup_dir(path: str) -> None:
    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def _build_content_disposition(filename: str) -> str:
    safe_ascii = re.sub(r"[^a-zA-Z0-9._-]", "_", filename)
    encoded = quote(filename, safe="")
    return f"attachment; filename=\"{safe_ascii}\"; filename*=UTF-8''{encoded}"


def _referer_for_url(url: str, source_url: Optional[str] = None) -> Optional[str]:
    host = (urlparse(url).hostname or "").lower()
    if "tiktok" in host:
        return "https://www.tiktok.com/"
    if "instagram" in host or "cdninstagram" in host or "fbcdn" in host:
        return "https://www.instagram.com/"
    if "twimg" in host or "twitter" in host or "x.com" in host:
        return "https://x.com/"
    if "pinimg" in host or "pinterest" in host:
        return "https://www.pinterest.com/"
    if "redd.it" in host or "reddit" in host:
        return "https://www.reddit.com/"
    if "vsco" in host:
        return "https://vsco.co/"
    if "vkuser" in host or "vk.com" in host or "vk.ru" in host or "mycdn" in host:
        return "https://vk.com/"
    if "imgur" in host:
        return "https://imgur.com/"
    if "erome" in host:
        return "https://www.erome.com/"
    if source_url and is_valid_http_url(source_url):
        p = urlparse(source_url)
        if p.scheme and p.netloc:
            return f"{p.scheme}://{p.netloc}/"
    return None


def _run_ytdlp_download(
    req: DownloadRequest,
    out_dir: str,
    progress_cb: Optional[Callable[[int, int, float, str], None]] = None,
) -> tuple[Path, str]:
    ffmpeg_path = get_ffmpeg_path()
    ext = re.sub(r"[^a-zA-Z0-9]", "", (req.ext or "mp4").lower()) or "mp4"
    template = os.path.join(out_dir, "media.%(ext)s")

    def _ytdlp_hook(d: dict[str, Any]) -> None:
        if not progress_cb:
            return
        status = d.get("status")
        if status == "downloading":
            downloaded = int(d.get("downloaded_bytes") or 0)
            total = int(d.get("total_bytes") or d.get("total_bytes_estimate") or 0)
            speed = float(d.get("speed") or 0.0)
            progress_cb(downloaded, total, speed, "downloading")
        elif status == "finished":
            total = int(d.get("total_bytes") or d.get("downloaded_bytes") or 0)
            progress_cb(total, total, 0.0, "merging")

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "outtmpl": template,
        "noplaylist": True,
        "socket_timeout": 30,
        "geo_bypass": True,
        "http_headers": BROWSER_HEADERS,
        "progress_hooks": [_ytdlp_hook] if progress_cb else [],
    }
    if ffmpeg_path:
        ydl_opts["ffmpeg_location"] = ffmpeg_path
    cookie_path = get_cookies_file_path()
    if cookie_path:
        ydl_opts["cookiefile"] = cookie_path

    if req.kind == "audio":
        if ext == "mp3" and ffmpeg_path:
            ydl_opts["format"] = "bestaudio/best"
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "320",
                }
            ]
        else:
            ydl_opts["format"] = req.format_id or "bestaudio[ext=m4a]/bestaudio/best"
    else:
        ydl_opts["format"] = req.format_id or "best[ext=mp4]/best"
        if ffmpeg_path and req.needs_ffmpeg:
            ydl_opts["merge_output_format"] = ext if ext in ("mp4", "mkv", "webm") else "mp4"

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([req.source_url])

    files = [p for p in Path(out_dir).iterdir() if p.is_file() and not p.name.endswith(".part")]
    if not files:
        raise RuntimeError("O arquivo não pôde ser gerado pelo yt-dlp.")

    file_path = max(files, key=lambda p: p.stat().st_size)
    real_ext = file_path.suffix.lstrip(".").lower() or ext

    if req.filename:
        base_stem = Path(req.filename).stem
        final_name = f"{sanitize_filename(base_stem, max_len=120)}.{real_ext}"
    else:
        final_name = build_media_filename(
            platform_id=req.platform_id or "social",
            author=req.author,
            site_name=req.site_name,
            title=req.title,
            quality_label=req.quality_label,
            ext=real_ext,
            is_audio=req.kind == "audio",
        )
    return file_path, final_name


async def _fetch_url_to_file(
    client: httpx.AsyncClient,
    target_url: str,
    dest_path: Path,
    source_url: Optional[str] = None,
    progress_cb: Optional[Callable[[int, int, float], None]] = None,
) -> None:
    if not is_safe_public_url(target_url):
        raise ValueError("URL inválida ou bloqueada por segurança.")
    headers = dict(BROWSER_HEADERS)
    ref = _referer_for_url(target_url, source_url=source_url)
    if ref:
        headers["Referer"] = ref
    cookies = get_cookies_dict_for_url(target_url)
    started = time.monotonic()
    downloaded = 0
    async with client.stream("GET", target_url, headers=headers, cookies=cookies or None) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length") or 0)
        if progress_cb:
            progress_cb(0, total, 0.0)
        with dest_path.open("wb") as fh:
            async for chunk in resp.aiter_bytes(chunk_size=1024 * 64):
                fh.write(chunk)
                downloaded += len(chunk)
                if progress_cb:
                    elapsed = max(0.05, time.monotonic() - started)
                    progress_cb(downloaded, total, downloaded / elapsed)


async def _download_and_merge_direct(
    req: DownloadRequest,
    out_dir: str,
    progress_cb: Optional[Callable[[int, int, float, str], None]] = None,
) -> tuple[Path, str]:
    """
    Downloads direct video + audio streams via httpx and merges/converts locally with FFmpeg.
    Avoids re-scraping Instagram/Facebook/VK/X a second time with yt-dlp!
    """
    ffmpeg_path = get_ffmpeg_path()
    if not ffmpeg_path:
        raise RuntimeError("FFmpeg não disponível.")

    ext = re.sub(r"[^a-zA-Z0-9]", "", (req.ext or "mp4").lower()) or "mp4"
    out_path = Path(out_dir) / f"merged.{ext}"

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(connect=15.0, read=120.0, write=60.0, pool=15.0),
        follow_redirects=True,
    ) as client:
        if req.kind == "audio" and ext == "mp3" and req.direct_url:
            raw_audio = Path(out_dir) / "raw_audio.bin"

            def _acb(d: int, t: int, s: float) -> None:
                if progress_cb:
                    progress_cb(d, t, s, "downloading")

            await _fetch_url_to_file(client, req.direct_url, raw_audio, source_url=req.source_url, progress_cb=_acb)
            if progress_cb:
                progress_cb(0, 0, 0.0, "merging")
            cmd = [ffmpeg_path, "-y", "-i", str(raw_audio), "-vn", "-ab", "320k", str(out_path)]
            proc = await asyncio.to_thread(
                subprocess.run, cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600
            )
            if proc.returncode != 0 or not out_path.exists():
                raise RuntimeError("Falha ao converter áudio para MP3 via FFmpeg.")
        elif req.direct_url and req.direct_audio_url:
            raw_video = Path(out_dir) / "raw_video.mp4"
            raw_audio = Path(out_dir) / "raw_audio.m4a"
            state = {"vd": 0, "vt": 0, "ad": 0, "at": 0, "vs": 0.0, "as": 0.0}

            def _emit() -> None:
                if progress_cb:
                    progress_cb(
                        state["vd"] + state["ad"],
                        state["vt"] + state["at"],
                        state["vs"] + state["as"],
                        "downloading",
                    )

            def _vcb(d: int, t: int, s: float) -> None:
                state["vd"], state["vt"], state["vs"] = d, t, s
                _emit()

            def _acb2(d: int, t: int, s: float) -> None:
                state["ad"], state["at"], state["as"] = d, t, s
                _emit()

            await asyncio.gather(
                _fetch_url_to_file(client, req.direct_url, raw_video, source_url=req.source_url, progress_cb=_vcb),
                _fetch_url_to_file(client, req.direct_audio_url, raw_audio, source_url=req.source_url, progress_cb=_acb2),
            )
            if progress_cb:
                progress_cb(state["vd"] + state["ad"], state["vt"] + state["at"], 0.0, "merging")
            cmd = [
                ffmpeg_path,
                "-y",
                "-i",
                str(raw_video),
                "-i",
                str(raw_audio),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
            proc = await asyncio.to_thread(
                subprocess.run, cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600
            )
            if proc.returncode != 0 or not out_path.exists():
                # Fallback: re-encode audio to AAC if container copy fails
                cmd2 = [
                    ffmpeg_path,
                    "-y",
                    "-i",
                    str(raw_video),
                    "-i",
                    str(raw_audio),
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-movflags",
                    "+faststart",
                    str(out_path),
                ]
                proc2 = await asyncio.to_thread(
                    subprocess.run, cmd2, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600
                )
                if proc2.returncode != 0 or not out_path.exists():
                    raise RuntimeError("Falha ao mesclar vídeo e áudio via FFmpeg.")
        else:
            raise RuntimeError("URLs diretas insuficientes para merge.")

    final_name = req.filename or build_media_filename(
        platform_id=req.platform_id or "social",
        author=req.author,
        site_name=req.site_name,
        title=req.title,
        quality_label=req.quality_label,
        ext=ext,
        is_audio=req.kind == "audio",
    )
    return out_path, final_name


async def _download_direct_to_file(
    req: DownloadRequest,
    out_dir: str,
    progress_cb: Optional[Callable[[int, int, float, str], None]] = None,
) -> tuple[Path, str]:
    target_url = req.direct_url or req.source_url
    if not is_safe_public_url(target_url):
        raise ValueError("URL inválida ou bloqueada por segurança.")

    ext = re.sub(r"[^a-zA-Z0-9]", "", (req.ext or "mp4").lower()) or "mp4"
    out_path = Path(out_dir) / f"direct.{ext}"

    def _dcb(d: int, t: int, s: float) -> None:
        if progress_cb:
            progress_cb(d, t, s, "downloading")

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(connect=15.0, read=120.0, write=60.0, pool=15.0),
        follow_redirects=True,
    ) as client:
        await _fetch_url_to_file(client, target_url, out_path, source_url=req.source_url, progress_cb=_dcb)

    final_name = req.filename or build_media_filename(
        platform_id=req.platform_id or "webpage",
        author=req.author,
        site_name=req.site_name,
        title=req.title,
        quality_label=req.quality_label,
        ext=ext,
        is_audio=req.kind == "audio",
    )
    return out_path, final_name


@app.get("/api/health")
async def health() -> dict[str, Any]:
    cookies_info = get_cookies_summary()
    tg_status = await get_telegram_status()
    return {
        "status": "ok",
        "ytdlp_version": getattr(yt_dlp.version, "__version__", "unknown"),
        "ffmpeg_available": has_ffmpeg(),
        "local_ips": _get_local_ips(),
        "cookies_count": cookies_info["cookie_count"],
        "cookies_domains": cookies_info["domains"],
        "telegram_authorized": tg_status.get("authorized", False),
    }


@app.get("/api/telegram/status")
async def telegram_status() -> dict[str, Any]:
    return await get_telegram_status()


@app.post("/api/telegram/send-code")
async def telegram_send_code(req: TelegramSendCodeRequest) -> dict[str, Any]:
    try:
        return await send_telegram_code(req.api_id, req.api_hash, req.phone)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/telegram/verify")
async def telegram_verify(req: TelegramVerifyRequest) -> dict[str, Any]:
    try:
        return await verify_telegram_code(req.code, req.password)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/telegram/logout")
async def telegram_logout() -> dict[str, Any]:
    return await logout_telegram()


@app.get("/api/telegram/thumb/{chat_key}/{msg_id}")
async def telegram_thumb(chat_key: str, msg_id: int):
    try:
        raw = await get_telegram_thumb_bytes(chat_key, msg_id)
        return Response(
            content=raw,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=3600"},
        )
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/cookies")
def get_cookies() -> dict[str, Any]:
    return get_cookies_summary()


@app.post("/api/cookies")
def upload_cookies(req: CookiesUploadRequest) -> dict[str, Any]:
    try:
        return save_cookies_content(req.content, merge=req.merge)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/cookies")
def clear_cookies() -> dict[str, Any]:
    delete_cookies_file()
    return get_cookies_summary()


@app.get("/api/platforms")
def get_platforms() -> dict[str, Any]:
    return {"platforms": list_all_platforms()}


@app.post("/api/detect")
def detect(req: DetectRequest) -> dict[str, Any]:
    url = normalize_url(req.url)
    if not url or not is_valid_http_url(url):
        return {"valid": False, "url": url, "platform": None}
    platform = detect_platform(url)
    return {"valid": True, "url": url, "platform": platform}


@app.post("/api/extract")
async def extract(req: ExtractRequest) -> dict[str, Any]:
    url = normalize_url(req.url)
    if not is_safe_public_url(url):
        raise HTTPException(status_code=400, detail="Por favor, informe um link HTTP/HTTPS válido.")

    platform = detect_platform(url)
    pid = platform["id"]
    errors: list[str] = []

    if req.force_crawl:
        try:
            return await crawl_webpage_media(url, platform, deep_crawl=req.deep_crawl)
        except Exception as exc:
            logger.exception("Web crawl failed for %s", url)
            raise HTTPException(status_code=502, detail=f"Erro ao rastrear a página: {exc}")

    # Strategy 1: TikTok watermark-free priority (TikWM -> yt-dlp -> OG)
    if pid == "tiktok":
        try:
            return await extract_tiktok_tikwm(url, platform)
        except Exception as exc:
            logger.warning("TikWM failed for %s: %s", url, exc)
            errors.append(f"TikWM: {exc}")
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            logger.warning("yt-dlp TikTok failed for %s: %s", url, exc)
            errors.append(f"yt-dlp: {exc}")

    # Strategy 2: Twitter / X (yt-dlp -> FxTwitter API fallback)
    elif pid == "twitter":
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            logger.warning("yt-dlp Twitter failed for %s: %s", url, exc)
            errors.append(f"yt-dlp: {exc}")
        try:
            return await extract_twitter_fxtwitter(url, platform)
        except Exception as exc:
            logger.warning("FxTwitter failed for %s: %s", url, exc)
            errors.append(f"FxTwitter: {exc}")

    # Strategy 3: Threads (SSR video_versions extractor -> yt-dlp)
    elif pid == "threads":
        try:
            return await extract_threads_public(url, platform)
        except Exception as exc:
            logger.warning("Threads SSR failed for %s: %s", url, exc)
            errors.append(f"Threads: {exc}")
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            errors.append(f"yt-dlp: {exc}")

    # Strategy 4: Pinterest (SSR video_list MP4 extractor -> yt-dlp -> OG)
    elif pid == "pinterest":
        try:
            return await extract_pinterest_public(url, platform)
        except Exception as exc:
            logger.warning("Pinterest SSR failed for %s: %s", url, exc)
            errors.append(f"Pinterest: {exc}")
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            errors.append(f"yt-dlp: {exc}")

    # Strategy 5: Reddit (yt-dlp -> vxreddit muxed MP4 fallback)
    elif pid == "reddit":
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            logger.warning("yt-dlp Reddit failed for %s: %s", url, exc)
            errors.append(f"yt-dlp: {exc}")
        try:
            return await extract_reddit_vxreddit(url, platform)
        except Exception as exc:
            logger.warning("vxreddit failed for %s: %s", url, exc)
            errors.append(f"vxreddit: {exc}")

    # Strategy 6: Vimeo (strictly avoid downloading thumbnail pretending to be video!)
    elif pid == "vimeo":
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            msg = str(exc).lower()
            if "logged-in" in msg or "login" in msg or "401" in msg or "unauthorized" in msg:
                raise HTTPException(
                    status_code=422,
                    detail="Este vídeo do Vimeo exige autenticação (login/cookies) ou tem incorporação restrita pelo autor. Configure seus cookies na aba Ajustes se você tiver acesso.",
                )
            errors.append(f"yt-dlp: {exc}")
            raise HTTPException(
                status_code=422,
                detail="Não foi possível extrair o vídeo público deste link do Vimeo.",
            )

    # Strategy 7: Telegram (MTProto if authorized -> public web embed fallback)
    elif pid == "telegram":
        tg_status = await get_telegram_status()
        if tg_status.get("authorized"):
            try:
                return await extract_telegram_mtproto(url, platform)
            except Exception as exc:
                logger.warning("Telegram MTProto failed for %s: %s", url, exc)
                errors.append(f"Telegram MTProto: {exc}")
        try:
            return await extract_telegram_public(url, platform)
        except Exception as exc:
            logger.warning("Telegram extractor failed for %s: %s", url, exc)
            msg = str(exc)
            if "Telegram:" in msg:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"O Telegram bloqueou a exibição pública deste canal/post ({msg.replace('Telegram: ', '')}). "
                        "Conecte sua conta do Telegram (MTProto) na aba Ajustes para baixar canais bloqueados ou privados."
                    ),
                )
            if "t.me/c/" in url and not tg_status.get("authorized"):
                raise HTTPException(
                    status_code=422,
                    detail="Este link é de um canal privado do Telegram. Conecte sua conta do Telegram na aba Ajustes para acessá-lo.",
                )
            errors.append(f"Telegram: {exc}")

    # Strategy 8: VSCO (supports both vsco.co and vs.co shortlinks)
    elif pid == "vsco":
        try:
            return await extract_vsco_or_og_fallback(url, platform)
        except Exception as exc:
            errors.append(f"VSCO: {exc}")
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            errors.append(f"yt-dlp: {exc}")
        combined = " ".join(errors).lower()
        if "403" in combined or "cloudflare" in combined:
            raise HTTPException(
                status_code=422,
                detail="O VSCO bloqueou o acesso automatizado a este link (proteção 403/Cloudflare). Tente abrir o link diretamente no navegador.",
            )

    # Strategy 9: Tumblr (detect login_required vs anti-bot 403)
    elif pid == "tumblr":
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            errors.append(f"yt-dlp: {exc}")
        try:
            from curl_cffi import requests as creq

            resp_t = await asyncio.to_thread(
                creq.get, url, impersonate="chrome", timeout=15, allow_redirects=True
            )
            if "/login_required" in str(resp_t.url):
                raise HTTPException(
                    status_code=422,
                    detail="Este blog/post do Tumblr está configurado para exigir login (/login_required). Configure seus cookies na aba Ajustes para baixar.",
                )
        except HTTPException:
            raise
        except Exception:
            pass
        try:
            return await extract_vsco_or_og_fallback(url, platform)
        except Exception as exc:
            errors.append(f"OG: {exc}")
        raise HTTPException(
            status_code=422,
            detail="O Tumblr bloqueou o acesso automatizado (403/restrição de servidor) para este link público sem autenticação.",
        )

    # Strategy 9b: Photography & Art niche platforms
    elif pid == "artstation":
        try:
            return await extract_artstation_public(url, platform)
        except Exception as exc:
            errors.append(f"ArtStation: {exc}")
    elif pid == "flickr":
        try:
            return await extract_flickr_public(url, platform)
        except Exception as exc:
            errors.append(f"Flickr: {exc}")
    elif pid == "behance":
        try:
            return await extract_behance_public(url, platform)
        except Exception as exc:
            msg = str(exc)
            errors.append(f"Behance: {msg}")
            if "403" in msg:
                raise HTTPException(
                    status_code=422,
                    detail="O Behance bloqueou o acesso automatizado a esta galeria (HTTP 403 / proteção anti-bot), mesmo com cookies configurados.",
                )
    elif pid == "deviantart":
        try:
            return await extract_deviantart_public(url, platform)
        except Exception as exc:
            msg = str(exc)
            errors.append(f"DeviantArt: {msg}")
            if "403" in msg:
                raise HTTPException(
                    status_code=422,
                    detail="O DeviantArt bloqueou o acesso automatizado a esta obra (HTTP 403 / proteção anti-bot), mesmo com cookies configurados.",
                )
    elif pid == "500px":
        try:
            return await extract_500px_public(url, platform)
        except Exception as exc:
            msg = str(exc)
            errors.append(f"500px: {msg}")
            raise HTTPException(
                status_code=422,
                detail="O 500px exige navegador com JavaScript para carregar esta foto (página SPA sem mídia estática). Use a opção 'Capturar via WebView do App' no APK Android.",
            )

    # Strategy 10: Generic webpage
    elif pid == "webpage":
        try:
            result = await crawl_webpage_media(url, platform, deep_crawl=req.deep_crawl)
            if result.get("items"):
                return result
        except Exception as exc:
            errors.append(f"Crawler: {exc}")
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            errors.append(f"yt-dlp: {exc}")

    # Strategy 11: All other social platforms (Instagram, Facebook, VK, YouTube, etc.)
    else:
        try:
            return await asyncio.to_thread(extract_with_ytdlp, url, platform)
        except Exception as exc:
            logger.warning("yt-dlp failed for %s (%s): %s", url, pid, exc)
            errors.append(f"yt-dlp: {exc}")
        try:
            return await extract_vsco_or_og_fallback(url, platform)
        except Exception as exc:
            errors.append(f"OG: {exc}")

    # Final universal fallback: crawl page HTML directly
    try:
        crawled = await crawl_webpage_media(url, platform)
        if crawled.get("items"):
            crawled["fallback_notice"] = (
                "Extraído por rastreio direto da página porque o extrator principal não encontrou mídias públicas."
            )
            return crawled
    except Exception as exc:
        errors.append(f"Crawler: {exc}")

    detail = "Não foi possível extrair mídias públicas deste link."
    if pid in ("instagram", "facebook", "threads", "vk"):
        detail += " Se o conteúdo for privado ou exigir login, configure seus cookies na aba Ajustes."
    elif platform.get("status") == "future":
        detail = f"Suporte dedicado para {platform['name']} está planejado para uma próxima atualização e o rastreio automático não encontrou mídias públicas."

    logger.error("All extractors failed for %s: %s", url, " | ".join(errors))
    raise HTTPException(status_code=422, detail=detail)


@app.get("/api/proxy")
async def proxy_media(url: str = Query(..., description="URL da mídia para prévia")):
    target = normalize_url(url)
    if not is_safe_public_url(target):
        raise HTTPException(status_code=400, detail="URL inválida.")

    headers = dict(BROWSER_HEADERS)
    ref = _referer_for_url(target)
    if ref:
        headers["Referer"] = ref

    try:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0),
            follow_redirects=True,
            headers=headers,
        )
        cookies = get_cookies_dict_for_url(target)
        req = client.build_request("GET", target, cookies=cookies or None)
        resp = await client.send(req, stream=True)
        if resp.status_code >= 400:
            await resp.aclose()
            await client.aclose()
            raise HTTPException(status_code=resp.status_code, detail="Falha ao carregar prévia.")

        ct = resp.headers.get("content-type", "application/octet-stream")

        async def stream():
            try:
                async for chunk in resp.aiter_bytes(chunk_size=32768):
                    yield chunk
            finally:
                await resp.aclose()
                await client.aclose()

        return StreamingResponse(
            stream(),
            media_type=ct,
            headers={"Cache-Control": "public, max-age=3600"},
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erro no proxy: {exc}")


@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if not job:
        return {
            "job_id": job_id,
            "phase": "starting",
            "percent": 0.0,
            "downloaded_bytes": 0,
            "total_bytes": None,
            "speed_bps": None,
            "current_item": 1,
            "total_items": 1,
            "message": "Preparando...",
        }
    return job


async def _resolve_and_download_item(
    req: DownloadRequest,
    out_dir: str,
    progress_cb: Optional[Callable[[int, int, float, str], None]] = None,
) -> tuple[Path, str]:
    if req.engine == "telegram_mtproto" and req.format_id:
        ext = re.sub(r"[^a-zA-Z0-9]", "", (req.ext or "mp4").lower()) or "mp4"

        def _tg_cb(d: int, t: int, s: float) -> None:
            if progress_cb:
                progress_cb(d, t, s, "downloading")

        fp = await download_telegram_media(req.format_id, out_dir, ext=ext, progress_cb=_tg_cb)
        real_ext = fp.suffix.lstrip(".").lower() or ext
        final_name = req.filename or build_media_filename(
            platform_id="telegram",
            author=req.author,
            title=req.title,
            quality_label=req.quality_label,
            ext=real_ext,
        )
        return fp, final_name

    is_youtube = (
        req.platform_id == "youtube"
        or "youtube.com" in req.source_url
        or "youtu.be" in req.source_url
    )
    # Path 1: Direct video + audio merge or MP3 convert via FFmpeg (skip for YouTube, where yt-dlp handles googlevideo throttling)
    if not is_youtube and req.needs_ffmpeg and req.direct_url and (
        req.direct_audio_url or (req.kind == "audio" and req.ext == "mp3")
    ):
        try:
            return await _download_and_merge_direct(req, out_dir, progress_cb=progress_cb)
        except Exception as merge_err:
            logger.warning("Direct FFmpeg merge failed, falling back to yt-dlp: %s", merge_err)
            return await asyncio.to_thread(_run_ytdlp_download, req, out_dir, progress_cb)

    # Path 2: Single direct HTTP stream (fast, sends proper Referer!)
    if not is_youtube and req.direct_url and not req.needs_ffmpeg:
        try:
            return await _download_direct_to_file(req, out_dir, progress_cb=progress_cb)
        except Exception as direct_err:
            if req.engine == "ytdlp" and req.source_url:
                logger.warning("Direct download failed, falling back to yt-dlp: %s", direct_err)
                return await asyncio.to_thread(_run_ytdlp_download, req, out_dir, progress_cb)
            raise

    # Path 3: yt-dlp download fallback (YouTube / HLS / DASH without direct URL)
    return await asyncio.to_thread(_run_ytdlp_download, req, out_dir, progress_cb)


@app.post("/api/download")
async def download_single(req: DownloadRequest, background_tasks: BackgroundTasks):
    tmp_dir = tempfile.mkdtemp(prefix="udl_")
    job_id = req.job_id
    create_job(job_id, total_items=1, message="Iniciando download...")

    def _on_progress(downloaded: int, total: int, speed: float, phase: str) -> None:
        if phase == "merging":
            update_job(
                job_id,
                phase="merging",
                percent=95.0,
                downloaded_bytes=downloaded or None,
                total_bytes=total or None,
                speed_bps=0.0,
                message="Mesclando vídeo e áudio (FFmpeg)...",
            )
        else:
            pct = (downloaded / total * 94.0) if total > 0 else 0.0
            update_job(
                job_id,
                phase="downloading",
                percent=pct,
                downloaded_bytes=downloaded,
                total_bytes=total or None,
                speed_bps=speed,
                message=f"Baixando {req.quality_label or 'mídia'}...",
            )

    try:
        file_path, final_name = await _resolve_and_download_item(req, tmp_dir, progress_cb=_on_progress)
        finish_job(job_id, message="Download concluído!")

        size = file_path.stat().st_size
        background_tasks.add_task(_cleanup_dir, tmp_dir)
        return FileResponse(
            path=str(file_path),
            filename=final_name,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": _build_content_disposition(final_name),
                "X-Suggested-Filename": quote(final_name, safe=""),
                "X-File-Size": str(size),
            },
        )
    except Exception as exc:
        fail_job(job_id, message=str(exc))
        _cleanup_dir(tmp_dir)
        logger.exception("Download failed")
        raise HTTPException(status_code=500, detail=f"Erro ao baixar mídia: {exc}")


@app.post("/api/download/batch")
async def download_batch(req: BatchDownloadRequest, background_tasks: BackgroundTasks):
    tmp_dir = tempfile.mkdtemp(prefix="udl_batch_")
    job_id = req.job_id
    total_items = len(req.items)
    create_job(job_id, total_items=total_items, message=f"Preparando {total_items} itens...")
    try:
        downloaded_files: list[tuple[Path, str]] = []
        used_names: set[str] = set()

        def unique_name(name: str) -> str:
            if name not in used_names:
                used_names.add(name)
                return name
            stem = Path(name).stem
            suffix = Path(name).suffix
            counter = 2
            while f"{stem}_{counter}{suffix}" in used_names:
                counter += 1
            unique = f"{stem}_{counter}{suffix}"
            used_names.add(unique)
            return unique

        for idx, item in enumerate(req.items, start=1):
            item_dir = os.path.join(tmp_dir, f"item_{idx}")
            os.makedirs(item_dir, exist_ok=True)
            base_pct = ((idx - 1) / total_items) * 90.0
            span_pct = (1.0 / total_items) * 90.0

            update_job(
                job_id,
                phase="downloading",
                percent=base_pct,
                current_item=idx,
                total_items=total_items,
                downloaded_bytes=0,
                total_bytes=None,
                speed_bps=None,
                message=f"Baixando item {idx} de {total_items}...",
            )

            def _make_item_cb(cur_idx: int, bp: float, sp: float):
                def _cb(downloaded: int, total: int, speed: float, phase: str) -> None:
                    if phase == "merging":
                        pct = bp + sp * 0.95
                        msg = f"Mesclando item {cur_idx} de {total_items}..."
                    else:
                        inner = (downloaded / total) if total > 0 else 0.0
                        pct = bp + sp * min(1.0, inner)
                        msg = f"Baixando item {cur_idx} de {total_items}..."
                    update_job(
                        job_id,
                        phase=phase,
                        percent=pct,
                        downloaded_bytes=downloaded,
                        total_bytes=total or None,
                        speed_bps=speed,
                        current_item=cur_idx,
                        total_items=total_items,
                        message=msg,
                    )
                return _cb

            try:
                fp, fn = await _resolve_and_download_item(
                    item,
                    item_dir,
                    progress_cb=_make_item_cb(idx, base_pct, span_pct),
                )
                downloaded_files.append((fp, unique_name(fn)))
            except Exception as exc:
                logger.warning("Skipping batch item %d due to error: %s", idx, exc)

        if not downloaded_files:
            fail_job(job_id, message="Nenhuma das mídias selecionadas pôde ser baixada.")
            raise HTTPException(status_code=502, detail="Nenhuma das mídias selecionadas pôde ser baixada.")

        zip_name = req.zip_filename or build_zip_filename(
            platform_id=req.platform_id,
            author=req.author,
            site_name=req.site_name,
            title=req.title,
            count=len(downloaded_files),
        )
        zip_path = Path(tmp_dir) / sanitize_filename(Path(zip_name).stem, max_len=120)
        zip_path = zip_path.with_suffix(".zip")

        total_zip_bytes = sum(fp.stat().st_size for fp, _ in downloaded_files)
        zipped_bytes = 0
        total_files = len(downloaded_files)
        update_job(
            job_id,
            phase="zipping",
            percent=90.0,
            downloaded_bytes=0,
            total_bytes=total_zip_bytes,
            speed_bps=0.0,
            current_item=1,
            total_items=total_files,
            message=f"Compactando ZIP (0/{total_files})...",
        )

        with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_STORED) as zf:
            for z_idx, (fp, fn) in enumerate(downloaded_files, start=1):
                zf.write(fp, arcname=fn)
                zipped_bytes += fp.stat().st_size
                ratio = (zipped_bytes / total_zip_bytes) if total_zip_bytes > 0 else (z_idx / total_files)
                update_job(
                    job_id,
                    phase="zipping",
                    percent=90.0 + ratio * 10.0,
                    downloaded_bytes=zipped_bytes,
                    total_bytes=total_zip_bytes,
                    current_item=z_idx,
                    total_items=total_files,
                    message=f"Compactando ZIP ({z_idx}/{total_files})...",
                )

        finish_job(job_id, message="ZIP pronto!")
        size = zip_path.stat().st_size
        background_tasks.add_task(_cleanup_dir, tmp_dir)
        return FileResponse(
            path=str(zip_path),
            filename=zip_name,
            media_type="application/zip",
            headers={
                "Content-Disposition": _build_content_disposition(zip_name),
                "X-Suggested-Filename": quote(zip_name, safe=""),
                "X-File-Size": str(size),
            },
        )
    except HTTPException:
        _cleanup_dir(tmp_dir)
        raise
    except Exception as exc:
        fail_job(job_id, message=str(exc))
        _cleanup_dir(tmp_dir)
        logger.exception("Batch ZIP download failed")
        raise HTTPException(status_code=500, detail=f"Erro ao gerar pacote ZIP: {exc}")
