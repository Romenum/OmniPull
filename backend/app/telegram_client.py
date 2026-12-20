from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Any, Callable, Optional

from telethon import TelegramClient
from telethon.crypto import AuthKey
from telethon.errors import SessionPasswordNeededError
from telethon.network import MTProtoSender
from telethon.tl.functions.auth import ExportAuthorizationRequest, ImportAuthorizationRequest
from telethon.tl.functions.upload import GetFileRequest
from telethon.tl.types import (
    DocumentAttributeFilename,
    DocumentAttributeVideo,
    InputDocumentFileLocation,
    MessageMediaDocument,
    MessageMediaPhoto,
)

from .utils import build_media_filename, format_bytes, format_duration, has_ffmpeg

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / ".data"
CONFIG_FILE = DATA_DIR / "telegram_config.json"
SESSION_BASE = DATA_DIR / "telegram"

_client: Optional[TelegramClient] = None
_client_lock = asyncio.Lock()
_pending_phone_code_hash: Optional[str] = None
_pending_phone: Optional[str] = None
_entity_cache: dict[str, Any] = {}
_msg_cache: dict[tuple[str, int], Any] = {}
_thumb_cache: dict[tuple[str, int], bytes] = {}
_MAX_CACHE_ITEMS = 120


def _cache_put(cache: dict, key: Any, value: Any) -> None:
    if len(cache) >= _MAX_CACHE_ITEMS:
        oldest = next(iter(cache))
        cache.pop(oldest, None)
    cache[key] = value


def _load_config() -> Optional[dict[str, Any]]:
    if not CONFIG_FILE.is_file():
        return None
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if data.get("api_id") and data.get("api_hash"):
            return data
    except Exception:
        pass
    return None


def _save_config(api_id: int, api_hash: str, phone: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(
        json.dumps({"api_id": int(api_id), "api_hash": api_hash.strip(), "phone": phone.strip()}),
        encoding="utf-8",
    )


async def _get_client(api_id: Optional[int] = None, api_hash: Optional[str] = None) -> TelegramClient:
    global _client
    cfg = _load_config()
    aid = int(api_id) if api_id else (int(cfg["api_id"]) if cfg else 0)
    ahash = (api_hash or (cfg["api_hash"] if cfg else "")).strip()
    if not aid or not ahash:
        raise ValueError("API ID e API Hash do Telegram não configurados.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if _client is not None:
        if _client.api_id != aid or _client.api_hash != ahash:
            try:
                await _client.disconnect()
            except Exception:
                pass
            _client = None

    if _client is None:
        _client = TelegramClient(str(SESSION_BASE), aid, ahash)
    if not _client.is_connected():
        await _client.connect()
    return _client


async def get_telegram_status() -> dict[str, Any]:
    cfg = _load_config()
    if not cfg:
        return {
            "configured": False,
            "authorized": False,
            "phone": None,
            "user": None,
        }
    async with _client_lock:
        try:
            client = await _get_client(cfg["api_id"], cfg["api_hash"])
            authorized = await client.is_user_authorized()
            user_info = None
            if authorized:
                me = await client.get_me()
                if me:
                    user_info = {
                        "id": me.id,
                        "username": getattr(me, "username", None),
                        "first_name": getattr(me, "first_name", None),
                    }
            return {
                "configured": True,
                "authorized": authorized,
                "phone": cfg.get("phone"),
                "user": user_info,
            }
        except Exception as exc:
            return {
                "configured": True,
                "authorized": False,
                "phone": cfg.get("phone"),
                "user": None,
                "error": str(exc),
            }


async def send_telegram_code(api_id: int, api_hash: str, phone: str) -> dict[str, Any]:
    global _pending_phone_code_hash, _pending_phone
    phone_clean = phone.strip()
    if not phone_clean:
        raise ValueError("Informe o número de telefone com DDI (ex: +5511999999999).")
    _save_config(api_id, api_hash, phone_clean)
    async with _client_lock:
        client = await _get_client(api_id, api_hash)
        if await client.is_user_authorized():
            me = await client.get_me()
            return {
                "status": "already_authorized",
                "user": {
                    "id": me.id,
                    "username": getattr(me, "username", None),
                    "first_name": getattr(me, "first_name", None),
                },
            }
        sent = await client.send_code_request(phone_clean)
        _pending_phone_code_hash = sent.phone_code_hash
        _pending_phone = phone_clean
        return {"status": "code_sent", "phone": phone_clean}


async def verify_telegram_code(code: str, password: Optional[str] = None) -> dict[str, Any]:
    global _pending_phone_code_hash, _pending_phone
    cfg = _load_config()
    if not cfg:
        raise ValueError("Configure API ID, API Hash e telefone primeiro.")
    phone = _pending_phone or cfg.get("phone") or ""

    async with _client_lock:
        client = await _get_client(cfg["api_id"], cfg["api_hash"])
        try:
            if code and code.strip():
                await client.sign_in(
                    phone=phone,
                    code=code.strip(),
                    phone_code_hash=_pending_phone_code_hash,
                )
            elif password:
                await client.sign_in(password=password)
            else:
                raise ValueError("Informe o código recebido no Telegram.")
        except SessionPasswordNeededError:
            if password:
                await client.sign_in(password=password)
            else:
                return {"status": "2fa_required"}

        _pending_phone_code_hash = None
        me = await client.get_me()
        return {
            "status": "authorized",
            "user": {
                "id": me.id,
                "username": getattr(me, "username", None),
                "first_name": getattr(me, "first_name", None),
            },
        }


async def logout_telegram() -> dict[str, Any]:
    global _client, _pending_phone_code_hash, _pending_phone
    async with _client_lock:
        if _client is not None:
            try:
                if _client.is_connected():
                    await _client.log_out()
            except Exception:
                pass
            try:
                await _client.disconnect()
            except Exception:
                pass
            _client = None
        _pending_phone_code_hash = None
        _pending_phone = None
        _entity_cache.clear()
        _msg_cache.clear()
        _thumb_cache.clear()
        for p in (CONFIG_FILE, Path(f"{SESSION_BASE}.session"), Path(f"{SESSION_BASE}.session-journal")):
            if p.exists():
                p.unlink(missing_ok=True)
    return {"configured": False, "authorized": False, "phone": None, "user": None}


def _parse_telegram_url(url: str) -> tuple[Any, int, str]:
    """
    Returns (entity_ref, msg_id, chat_key).
    Supports:
    - https://t.me/c/1234567890/123 (private channel -> entity_ref = -1001234567890)
    - https://t.me/channel_name/123
    - https://t.me/s/channel_name/123
    """
    m_priv = re.search(r"t\.me/c/(\d+)/(\d+)", url)
    if m_priv:
        raw_id, msg_id = int(m_priv.group(1)), int(m_priv.group(2))
        entity_id = int(f"-100{raw_id}")
        return entity_id, msg_id, str(entity_id)

    m_pub = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]+)/(\d+)", url)
    if m_pub:
        username, msg_id = m_pub.group(1), int(m_pub.group(2))
        return username, msg_id, username

    raise ValueError("Informe o link de uma mensagem/post específico do Telegram (ex: https://t.me/canal/123).")


def _entity_from_chat_key(chat_key: str) -> Any:
    if re.fullmatch(r"-?\d+", chat_key):
        return int(chat_key)
    return chat_key


def _extract_doc_meta(msg: Any) -> tuple[str, str, Optional[int], Optional[int], Optional[float], Optional[int]]:
    """Returns (media_type, ext, width, height, duration, size)."""
    if isinstance(msg.media, MessageMediaPhoto):
        photo = msg.media.photo
        w = h = size = None
        if photo and getattr(photo, "sizes", None):
            best = max(photo.sizes, key=lambda s: getattr(s, "w", 0) * getattr(s, "h", 0))
            w = getattr(best, "w", None)
            h = getattr(best, "h", None)
            size = getattr(best, "size", None)
            if not size and getattr(best, "sizes", None):
                try:
                    size = max(best.sizes)
                except Exception:
                    size = None
        return "image", "jpg", w, h, None, size

    if isinstance(msg.media, MessageMediaDocument) and msg.media.document:
        doc = msg.media.document
        mime = (doc.mime_type or "").lower()
        size = getattr(doc, "size", None)
        w = h = None
        dur = None
        ext = "mp4" if mime.startswith("video/") else "bin"
        mtype = "video" if mime.startswith("video/") else ("image" if mime.startswith("image/") else "video")

        for attr in doc.attributes or []:
            if isinstance(attr, DocumentAttributeVideo):
                w = getattr(attr, "w", None)
                h = getattr(attr, "h", None)
                dur = getattr(attr, "duration", None)
            elif isinstance(attr, DocumentAttributeFilename):
                fname = attr.file_name or ""
                if "." in fname:
                    ext = fname.rsplit(".", 1)[-1].lower()
        if mime == "image/gif":
            mtype = "gif"
            ext = "mp4"
        elif mime.startswith("image/"):
            ext = mime.split("/", 1)[-1].replace("jpeg", "jpg")
        return mtype, ext, w, h, dur, size

    return "image", "jpg", None, None, None, None


async def extract_telegram_mtproto(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    cfg = _load_config()
    if not cfg:
        raise ValueError("Telegram MTProto não configurado.")

    entity_ref, msg_id, chat_key = _parse_telegram_url(url)

    async with _client_lock:
        client = await _get_client(cfg["api_id"], cfg["api_hash"])
        if not await client.is_user_authorized():
            raise ValueError("Sessão do Telegram não autenticada.")

        entity = await client.get_entity(entity_ref)
        _cache_put(_entity_cache, chat_key, entity)
        target_msg = await client.get_messages(entity, ids=msg_id)
        if not target_msg:
            raise ValueError("Mensagem não encontrada neste canal/grupo do Telegram.")

        messages = [target_msg]
        if getattr(target_msg, "grouped_id", None):
            gid = target_msg.grouped_id
            nearby_ids = list(range(max(1, msg_id - 10), msg_id + 11))
            nearby = await client.get_messages(entity, ids=nearby_ids)
            album = [m for m in nearby if m and getattr(m, "grouped_id", None) == gid]
            if album:
                album.sort(key=lambda m: m.id)
                messages = album

        for m in messages:
            _cache_put(_msg_cache, (chat_key, m.id), m)

        channel_title = getattr(entity, "title", None) or getattr(entity, "username", None) or str(chat_key)
        author = getattr(entity, "username", None) or channel_title

        caption = ""
        for m in messages:
            if getattr(m, "message", None):
                caption = m.message.strip()
                break
        title = (caption[:100] if caption else f"{channel_title} #{msg_id}")

        items: list[dict[str, Any]] = []
        for idx, m in enumerate(messages, start=1):
            if not m.media or not isinstance(m.media, (MessageMediaPhoto, MessageMediaDocument)):
                continue
            mtype, ext, w, h, dur, size = _extract_doc_meta(m)
            dim_label = f"{h}p" if (mtype == "video" and h) else (f"{w}×{h}" if w and h else "Original")
            thumb_path = f"/api/telegram/thumb/{chat_key}/{m.id}"
            fmt_token = f"{chat_key}:{m.id}"
            filename = build_media_filename(
                platform_id="telegram",
                author=author,
                title=title,
                quality_label=dim_label,
                ext=ext,
                index=idx if len(messages) > 1 else None,
            )
            items.append(
                {
                    "id": f"tg_mt_{m.id}",
                    "type": mtype,
                    "title": f"{title[:70]} ({idx}/{len(messages)})" if len(messages) > 1 else title,
                    "thumbnail": thumb_path,
                    "source_url": url,
                    "duration": dur,
                    "duration_label": format_duration(dur),
                    "width": w,
                    "height": h,
                    "engine": "telegram_mtproto",
                    "watermarked": False,
                    "suggested_filename": filename,
                    "qualities": [
                        {
                            "id": f"tg_mt_q_{m.id}",
                            "kind": "video" if mtype == "video" else "image",
                            "label": f"{dim_label} ({ext.upper()})",
                            "short_label": dim_label,
                            "format_id": fmt_token,
                            "ext": ext,
                            "width": w,
                            "height": h,
                            "filesize": size,
                            "filesize_label": format_bytes(size),
                            "note": f"Telegram MTProto • {ext.upper()}",
                            "direct_url": None,
                            "direct_audio_url": None,
                            "recommended": True,
                            "watermarked": False,
                            "needs_ffmpeg": False,
                        }
                    ],
                }
            )

        if not items:
            raise ValueError("Nenhuma foto ou vídeo encontrado nesta mensagem/galeria do Telegram.")

        return {
            "url": url,
            "platform": platform,
            "mode": "social",
            "engine": "telegram_mtproto",
            "title": title,
            "author": author,
            "site_name": "Telegram",
            "thumbnail": items[0]["thumbnail"],
            "description": caption[:300] if caption else None,
            "no_watermark": False,
            "ffmpeg_available": has_ffmpeg(),
            "items": items,
        }


async def _get_cached_msg(chat_key: str, msg_id: int) -> tuple[TelegramClient, Any]:
    cached = _msg_cache.get((chat_key, msg_id))
    async with _client_lock:
        client = await _get_client()
        if not await client.is_user_authorized():
            raise ValueError("Sessão do Telegram não autenticada.")
        if cached is not None:
            return client, cached
        entity = _entity_cache.get(chat_key)
        if entity is None:
            entity = await client.get_entity(_entity_from_chat_key(chat_key))
            _cache_put(_entity_cache, chat_key, entity)
        msg = await client.get_messages(entity, ids=msg_id)
        if not msg or not msg.media:
            raise ValueError("Mídia não encontrada no Telegram.")
        _cache_put(_msg_cache, (chat_key, msg_id), msg)
        return client, msg


def _pick_light_thumb(msg: Any) -> Any:
    """Picks a small/medium thumbnail index or PhotoSize (never full-res video)."""
    thumbs = None
    if isinstance(msg.media, MessageMediaPhoto) and msg.media.photo:
        thumbs = getattr(msg.media.photo, "sizes", None)
    elif isinstance(msg.media, MessageMediaDocument) and msg.media.document:
        thumbs = getattr(msg.media.document, "thumbs", None)

    if not thumbs:
        return None
    # Prefer 'm' (~320px) or 'x' (~800px) for crisp yet fast thumbnails
    for preferred in ("m", "x", "s"):
        for t in thumbs:
            if getattr(t, "type", None) == preferred:
                return t
    # Fall back to largest non-empty static thumb if it's a video (still small)
    return thumbs[-1]


async def _create_parallel_sender(client: TelegramClient, dc_id: int) -> MTProtoSender:
    """Creates an extra MTProtoSender connected directly to `dc_id`."""
    dc = await client._get_dc(dc_id)
    same_dc = dc_id == client.session.dc_id
    sender = MTProtoSender(
        client.session.auth_key if same_dc else AuthKey(None),
        loggers=client._log,
    )
    await sender.connect(
        client._connection(
            dc.ip_address,
            dc.port,
            dc.id,
            loggers=client._log,
            proxy=client._proxy,
        )
    )
    if not same_dc:
        auth = await client(ExportAuthorizationRequest(dc_id))
        await sender.send(ImportAuthorizationRequest(id=auth.id, bytes=auth.bytes))
    return sender


async def _fast_download_document(
    client: TelegramClient,
    doc: Any,
    dest: Path,
    progress_cb: Optional[Callable[[int, int, float], None]] = None,
) -> Path:
    """
    Parallel multi-connection MTProto document downloader (512 KB chunks across 4–6 senders).
    Dramatically faster than Telethon's single-connection sequential download for large videos.
    """
    file_size = int(getattr(doc, "size", 0) or 0)
    if file_size <= 0:
        raise ValueError("Tamanho do documento desconhecido.")

    dc_id = int(doc.dc_id)
    chunk_size = 512 * 1024  # 512 KB max MTProto chunk
    total_parts = math.ceil(file_size / chunk_size)
    workers = 6 if file_size >= 10 * 1024 * 1024 else 4
    workers = min(workers, total_parts)

    location = InputDocumentFileLocation(
        id=doc.id,
        access_hash=doc.access_hash,
        file_reference=doc.file_reference,
        thumb_size="",
    )

    started = time.monotonic()
    bytes_done = 0
    if progress_cb:
        progress_cb(0, file_size, 0.0)

    senders: list[MTProtoSender] = []
    try:
        senders = await asyncio.gather(
            *(_create_parallel_sender(client, dc_id) for _ in range(workers))
        )

        # Open destination file once; single-threaded event loop makes seek+write atomic
        with dest.open("wb") as fh:
            async def worker_loop(worker_idx: int, sender: MTProtoSender) -> None:
                nonlocal bytes_done
                part = worker_idx
                while part < total_parts:
                    offset = part * chunk_size
                    result = await sender.send(
                        GetFileRequest(
                            location=location,
                            offset=offset,
                            limit=chunk_size,
                        )
                    )
                    data = getattr(result, "bytes", b"")
                    if not data:
                        break
                    fh.seek(offset)
                    fh.write(data)
                    bytes_done += len(data)
                    if progress_cb:
                        elapsed = max(0.05, time.monotonic() - started)
                        progress_cb(min(bytes_done, file_size), file_size, bytes_done / elapsed)
                    part += workers

            await asyncio.gather(
                *(worker_loop(idx, s) for idx, s in enumerate(senders))
            )
        return dest
    finally:
        for s in senders:
            try:
                await s.disconnect()
            except Exception:
                pass


async def download_telegram_media(
    format_id: str,
    out_dir: str,
    ext: str = "mp4",
    progress_cb: Optional[Callable[[int, int, float], None]] = None,
) -> Path:
    if ":" not in format_id:
        raise ValueError("Identificador de mídia do Telegram inválido.")
    chat_key, msg_id_str = format_id.rsplit(":", 1)
    msg_id = int(msg_id_str)

    client, msg = await _get_cached_msg(chat_key, msg_id)
    dest = Path(out_dir) / f"tg_{msg_id}.{ext}"

    # Use parallel multi-connection downloader for documents/videos >= 1 MB
    if (
        isinstance(msg.media, MessageMediaDocument)
        and msg.media.document
        and (getattr(msg.media.document, "size", 0) or 0) >= 1024 * 1024
    ):
        try:
            logger.info(
                "Starting parallel Telegram download for msg %s (%.1f MB)",
                msg_id,
                (msg.media.document.size or 0) / (1024 * 1024),
            )
            return await _fast_download_document(
                client, msg.media.document, dest, progress_cb=progress_cb
            )
        except Exception as exc:
            logger.warning("Parallel Telegram download failed for msg %s, falling back: %s", msg_id, exc)
            dest.unlink(missing_ok=True)

    started = time.monotonic()

    def _telethon_cb(current: int, total: int) -> None:
        if progress_cb:
            elapsed = max(0.05, time.monotonic() - started)
            progress_cb(int(current), int(total or 0), current / elapsed)

    downloaded = await client.download_media(msg, file=str(dest), progress_callback=_telethon_cb)
    if not downloaded:
        raise RuntimeError("Falha ao baixar mídia pelo Telegram MTProto.")
    return Path(downloaded)


async def get_telegram_thumb_bytes(chat_key: str, msg_id: int) -> bytes:
    cached_bytes = _thumb_cache.get((chat_key, msg_id))
    if cached_bytes:
        return cached_bytes

    client, msg = await _get_cached_msg(chat_key, msg_id)
    thumb_obj = _pick_light_thumb(msg)
    if thumb_obj is None:
        raise ValueError("Prévia indisponível para esta mídia.")

    raw = await client.download_media(msg, file=bytes, thumb=thumb_obj)
    if not raw:
        raise ValueError("Prévia indisponível.")
    _cache_put(_thumb_cache, (chat_key, msg_id), raw)
    return raw
