from __future__ import annotations

import http.cookiejar
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DATA_DIR = Path(__file__).resolve().parent.parent / ".data"
COOKIES_FILE = DATA_DIR / "cookies.txt"


def has_cookies_file() -> bool:
    return COOKIES_FILE.is_file() and COOKIES_FILE.stat().st_size > 0


def get_cookies_file_path() -> str | None:
    return str(COOKIES_FILE) if has_cookies_file() else None


def _normalize_cookie_content(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise ValueError("O conteúdo do arquivo de cookies está vazio.")
    lines = text.splitlines()
    has_header = any(
        line.startswith("# Netscape HTTP Cookie File") or line.startswith("# HTTP Cookie File")
        for line in lines[:5]
    )
    if not has_header:
        text = "# Netscape HTTP Cookie File\n" + text
    return text + "\n"


def load_cookie_jar() -> http.cookiejar.MozillaCookieJar | None:
    if not has_cookies_file():
        return None
    jar = http.cookiejar.MozillaCookieJar()
    try:
        jar.load(str(COOKIES_FILE), ignore_discard=True, ignore_expires=True)
        return jar
    except Exception:
        return None


def get_cookies_summary() -> dict[str, Any]:
    jar = load_cookie_jar()
    if not jar:
        return {"has_cookies": False, "cookie_count": 0, "domains": []}

    domains: set[str] = set()
    count = 0
    for cookie in jar:
        count += 1
        d = (cookie.domain or "").lstrip(".").lower()
        if d:
            domains.add(d)

    return {
        "has_cookies": count > 0,
        "cookie_count": count,
        "domains": sorted(domains),
    }


def save_cookies_content(raw_content: str, merge: bool = True) -> dict[str, Any]:
    import tempfile

    normalized = _normalize_cookie_content(raw_content)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Validate incoming content in a temporary file first
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as tmp:
        tmp.write(normalized)
        tmp_path = Path(tmp.name)

    try:
        incoming_jar = http.cookiejar.MozillaCookieJar()
        try:
            incoming_jar.load(str(tmp_path), ignore_discard=True, ignore_expires=True)
        except Exception as exc:
            raise ValueError(f"Formato de cookies.txt inválido (esperado formato Netscape): {exc}")

        if len(incoming_jar) == 0:
            raise ValueError("Nenhum cookie válido encontrado no arquivo enviado.")

        if merge and has_cookies_file():
            merged_jar = load_cookie_jar() or http.cookiejar.MozillaCookieJar()
            merged_jar.load(str(tmp_path), ignore_discard=True, ignore_expires=True)
            merged_jar.save(str(COOKIES_FILE), ignore_discard=True, ignore_expires=True)
        else:
            COOKIES_FILE.write_text(normalized, encoding="utf-8")
    finally:
        tmp_path.unlink(missing_ok=True)

    return get_cookies_summary()


def delete_cookies_file() -> None:
    if COOKIES_FILE.exists():
        COOKIES_FILE.unlink(missing_ok=True)


def get_cookies_dict_for_url(url: str) -> dict[str, str]:
    jar = load_cookie_jar()
    if not jar:
        return {}
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return {}
    result: dict[str, str] = {}
    for cookie in jar:
        c_dom = (cookie.domain or "").lstrip(".").lower()
        if not c_dom:
            continue
        if host == c_dom or host.endswith(f".{c_dom}"):
            result[cookie.name] = cookie.value or ""
    return result
