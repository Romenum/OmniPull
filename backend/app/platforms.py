from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Optional
from urllib.parse import urlparse


@dataclass(frozen=True)
class PlatformInfo:
    id: str
    name: str
    category: str  # "primary" | "extra" | "future" | "web"
    color: str
    domain: str
    icon: str  # lucide / custom key for frontend icon mapping
    patterns: tuple[str, ...]
    supports_audio: bool = False
    supports_gallery: bool = True
    no_watermark_note: bool = False
    status: str = "active"  # "active" | "experimental" | "future"
    description: str = ""

    def to_public(self, matched_domain: Optional[str] = None) -> dict:
        domain = matched_domain or self.domain
        favicon_url = (
            f"https://www.google.com/s2/favicons?domain={domain}&sz=64"
            if domain and domain != "web"
            else None
        )
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "color": self.color,
            "domain": domain,
            "favicon_url": favicon_url,
            "icon": self.icon,
            "supports_audio": self.supports_audio,
            "supports_gallery": self.supports_gallery,
            "no_watermark_note": self.no_watermark_note,
            "status": self.status,
            "description": self.description,
        }


PLATFORMS: tuple[PlatformInfo, ...] = (
    # --- Principais ---
    PlatformInfo(
        id="instagram",
        name="Instagram",
        category="primary",
        color="#E1306C",
        domain="instagram.com",
        icon="instagram",
        patterns=(r"(?:^|\.)instagram\.com$", r"(?:^|\.)instagr\.am$"),
        supports_audio=True,
        supports_gallery=True,
        description="Reels, posts, vídeos e carrosséis públicos",
    ),
    PlatformInfo(
        id="tiktok",
        name="TikTok",
        category="primary",
        color="#00F2EA",
        domain="tiktok.com",
        icon="tiktok",
        patterns=(
            r"(?:^|\.)tiktok\.com$",
            r"(?:^|\.)vm\.tiktok\.com$",
            r"(?:^|\.)vt\.tiktok\.com$",
        ),
        supports_audio=True,
        supports_gallery=True,
        no_watermark_note=True,
        description="Vídeos sem marca d'água, fotos e áudio",
    ),
    PlatformInfo(
        id="facebook",
        name="Facebook",
        category="primary",
        color="#1877F2",
        domain="facebook.com",
        icon="facebook",
        patterns=(
            r"(?:^|\.)facebook\.com$",
            r"(?:^|\.)fb\.watch$",
            r"(?:^|\.)fb\.com$",
            r"(?:^|\.)m\.facebook\.com$",
        ),
        supports_audio=True,
        supports_gallery=True,
        description="Reels, Watch e vídeos/imagens públicos",
    ),
    PlatformInfo(
        id="twitter",
        name="X / Twitter",
        category="primary",
        color="#1D9BF0",
        domain="x.com",
        icon="twitter",
        patterns=(
            r"(?:^|\.)twitter\.com$",
            r"(?:^|\.)x\.com$",
            r"(?:^|\.)t\.co$",
            r"(?:^|\.)vxtwitter\.com$",
            r"(?:^|\.)fxtwitter\.com$",
        ),
        supports_audio=True,
        supports_gallery=True,
        description="Vídeos, GIFs e imagens em resolução original",
    ),
    PlatformInfo(
        id="threads",
        name="Threads",
        category="primary",
        color="#A3A3A3",
        domain="threads.net",
        icon="threads",
        patterns=(r"(?:^|\.)threads\.net$", r"(?:^|\.)threads\.com$"),
        supports_audio=True,
        supports_gallery=True,
        description="Vídeos e imagens de posts públicos",
    ),
    PlatformInfo(
        id="pinterest",
        name="Pinterest",
        category="primary",
        color="#E60023",
        domain="pinterest.com",
        icon="pinterest",
        patterns=(r"(?:^|\.)pinterest\.[a-z.]+$", r"(?:^|\.)pin\.it$"),
        supports_audio=False,
        supports_gallery=True,
        description="Pins de imagem em alta resolução e vídeos",
    ),
    PlatformInfo(
        id="reddit",
        name="Reddit",
        category="primary",
        color="#FF4500",
        domain="reddit.com",
        icon="reddit",
        patterns=(
            r"(?:^|\.)reddit\.com$",
            r"(?:^|\.)redd\.it$",
            r"(?:^|\.)v\.redd\.it$",
            r"(?:^|\.)i\.redd\.it$",
        ),
        supports_audio=True,
        supports_gallery=True,
        description="Vídeos com áudio, galerias e imagens",
    ),
    PlatformInfo(
        id="vsco",
        name="VSCO",
        category="primary",
        color="#C9B99B",
        domain="vsco.co",
        icon="vsco",
        patterns=(r"(?:^|\.)vsco\.co$", r"(?:^|\.)vs\.co$"),
        supports_audio=False,
        supports_gallery=True,
        status="experimental",
        description="Fotos e vídeos públicos de perfis VSCO",
    ),
    PlatformInfo(
        id="vk",
        name="VK",
        category="primary",
        color="#0077FF",
        domain="vk.com",
        icon="vk",
        patterns=(r"(?:^|\.)vk\.com$", r"(?:^|\.)vk\.ru$", r"(?:^|\.)vkvideo\.ru$"),
        supports_audio=True,
        supports_gallery=True,
        description="Vídeos e clipes públicos do VK",
    ),
    # --- Extras selecionadas ---
    PlatformInfo(
        id="youtube",
        name="YouTube",
        category="extra",
        color="#FF0000",
        domain="youtube.com",
        icon="youtube",
        patterns=(
            r"(?:^|\.)youtube\.com$",
            r"(?:^|\.)youtu\.be$",
            r"(?:^|\.)youtube-nocookie\.com$",
            r"(?:^|\.)music\.youtube\.com$",
        ),
        supports_audio=True,
        supports_gallery=True,
        description="Vídeos, Shorts, playlists e áudio MP3/M4A",
    ),
    PlatformInfo(
        id="bluesky",
        name="Bluesky",
        category="extra",
        color="#0085FF",
        domain="bsky.app",
        icon="bluesky",
        patterns=(r"(?:^|\.)bsky\.app$",),
        supports_audio=True,
        supports_gallery=True,
        description="Posts com imagens e vídeos no Bluesky",
    ),
    PlatformInfo(
        id="tumblr",
        name="Tumblr",
        category="extra",
        color="#35465C",
        domain="tumblr.com",
        icon="tumblr",
        patterns=(r"(?:^|\.)tumblr\.com$", r"(?:^|\.)tmblr\.co$"),
        supports_audio=True,
        supports_gallery=True,
        description="Fotos, GIFs e vídeos de posts públicos",
    ),
    PlatformInfo(
        id="mastodon",
        name="Mastodon",
        category="extra",
        color="#6364FF",
        domain="mastodon.social",
        icon="mastodon",
        patterns=(
            r"(?:^|\.)mastodon\.[a-z.]+$",
            r"(?:^|\.)mstdn\.[a-z.]+$",
            r"(?:^|\.)fosstodon\.org$",
            r"(?:^|\.)infosec\.exchange$",
        ),
        supports_audio=True,
        supports_gallery=True,
        description="Mídias de instâncias Mastodon públicas",
    ),
    PlatformInfo(
        id="imgur",
        name="Imgur",
        category="extra",
        color="#1BB76E",
        domain="imgur.com",
        icon="imgur",
        patterns=(r"(?:^|\.)imgur\.com$", r"(?:^|\.)i\.imgur\.com$"),
        supports_audio=False,
        supports_gallery=True,
        description="Álbuns, imagens e GIFs/MP4 do Imgur",
    ),
    PlatformInfo(
        id="vimeo",
        name="Vimeo",
        category="extra",
        color="#1AB7EA",
        domain="vimeo.com",
        icon="vimeo",
        patterns=(r"(?:^|\.)vimeo\.com$", r"(?:^|\.)player\.vimeo\.com$"),
        supports_audio=True,
        supports_gallery=False,
        description="Vídeos públicos em alta qualidade",
    ),
    PlatformInfo(
        id="dailymotion",
        name="Dailymotion",
        category="extra",
        color="#00AAFF",
        domain="dailymotion.com",
        icon="dailymotion",
        patterns=(r"(?:^|\.)dailymotion\.com$", r"(?:^|\.)dai\.ly$"),
        supports_audio=True,
        supports_gallery=False,
        description="Vídeos públicos do Dailymotion",
    ),
    PlatformInfo(
        id="streamable",
        name="Streamable",
        category="extra",
        color="#0F90FA",
        domain="streamable.com",
        icon="streamable",
        patterns=(r"(?:^|\.)streamable\.com$",),
        supports_audio=True,
        supports_gallery=False,
        description="Clipes e vídeos curtos",
    ),
    PlatformInfo(
        id="kwai",
        name="Kwai",
        category="extra",
        color="#FF5000",
        domain="kwai.com",
        icon="kwai",
        patterns=(
            r"(?:^|\.)kwai\.com$",
            r"(?:^|\.)kwai-video\.com$",
            r"(?:^|\.)k\.kwai\.com$",
            r"(?:^|\.)s\.kw\.ai$",
        ),
        supports_audio=True,
        supports_gallery=False,
        status="experimental",
        description="Vídeos curtos públicos do Kwai",
    ),
    PlatformInfo(
        id="twitch",
        name="Twitch",
        category="extra",
        color="#9146FF",
        domain="twitch.tv",
        icon="twitch",
        patterns=(r"(?:^|\.)twitch\.tv$", r"(?:^|\.)clips\.twitch\.tv$"),
        supports_audio=True,
        supports_gallery=False,
        description="Clipes e VODs públicos da Twitch",
    ),
    PlatformInfo(
        id="telegram",
        name="Telegram",
        category="extra",
        color="#26A5E4",
        domain="t.me",
        icon="telegram",
        patterns=(r"(?:^|\.)t\.me$", r"(?:^|\.)telegram\.me$"),
        supports_audio=True,
        supports_gallery=True,
        status="experimental",
        description="Posts e mídias de canais públicos",
    ),
    # --- Futuras (nicho fotografia / arte) ---
    PlatformInfo(
        id="flickr",
        name="Flickr",
        category="future",
        color="#FF0084",
        domain="flickr.com",
        icon="flickr",
        patterns=(r"(?:^|\.)flickr\.com$", r"(?:^|\.)flic\.kr$"),
        supports_audio=False,
        supports_gallery=True,
        status="active",
        description="Extração de álbuns e fotos em resolução original",
    ),
    PlatformInfo(
        id="500px",
        name="500px",
        category="future",
        color="#0099E5",
        domain="500px.com",
        icon="500px",
        patterns=(r"(?:^|\.)500px\.com$",),
        supports_audio=False,
        supports_gallery=True,
        status="active",
        description="Suporte dedicado para fotografia 500px",
    ),
    PlatformInfo(
        id="behance",
        name="Behance",
        category="future",
        color="#1769FF",
        domain="behance.net",
        icon="behance",
        patterns=(r"(?:^|\.)behance\.net$",),
        supports_audio=False,
        supports_gallery=True,
        status="active",
        description="Download em lote de projetos Behance",
    ),
    PlatformInfo(
        id="deviantart",
        name="DeviantArt",
        category="future",
        color="#00E59B",
        domain="deviantart.com",
        icon="deviantart",
        patterns=(r"(?:^|\.)deviantart\.com$", r"(?:^|\.)fav\.me$"),
        supports_audio=False,
        supports_gallery=True,
        status="active",
        description="Suporte dedicado para obras do DeviantArt",
    ),
    PlatformInfo(
        id="artstation",
        name="ArtStation",
        category="future",
        color="#13AFF0",
        domain="artstation.com",
        icon="artstation",
        patterns=(r"(?:^|\.)artstation\.com$",),
        supports_audio=False,
        supports_gallery=True,
        status="active",
        description="Suporte dedicado para portfólios ArtStation",
    ),
)

WEB_PLATFORM = PlatformInfo(
    id="webpage",
    name="Página Web",
    category="web",
    color="#6366F1",
    domain="web",
    icon="globe",
    patterns=(),
    supports_audio=False,
    supports_gallery=True,
    description="Rastreio automático de imagens, vídeos e GIFs da página",
)


def extract_domain(url: str) -> str:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().strip()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return ""


def detect_platform(url: str) -> dict:
    host = extract_domain(url)
    for platform in PLATFORMS:
        for pattern in platform.patterns:
            if re.search(pattern, host, flags=re.IGNORECASE):
                return platform.to_public(matched_domain=host or platform.domain)
    return WEB_PLATFORM.to_public(matched_domain=host or "web")


def list_all_platforms() -> list[dict]:
    return [p.to_public() for p in PLATFORMS] + [WEB_PLATFORM.to_public()]


def get_platform_by_id(platform_id: str) -> PlatformInfo:
    for p in PLATFORMS:
        if p.id == platform_id:
            return p
    return WEB_PLATFORM
