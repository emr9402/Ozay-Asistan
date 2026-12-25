#!/usr/bin/env python3
"""Özay PC Köprüsü — Yerel Windows Köprü Sunucusu (127.0.0.1:47621).

Sadece Python 3.10+ standart kütüphanesini kullanır (ek pip paketi gerekmez).
Chrome CORS + Private Network Access (Access-Control-Allow-Private-Network: true)
başlıklarını her yanıtta döner.

Uç noktalar:
- GET  /ping        -> açık pencere listesi ve sunucu durumu
- GET  /search?q=.. -> DuckDuckGo HTML + Wikipedia TR üzerinden ilk 5 gerçek sonuç
- POST /run         -> youtube_play, open_url, open_app, steam_launch, window_op,
                       file_op, show_desktop, media, hotkey
"""
from __future__ import annotations

import concurrent.futures
import ctypes
import difflib
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from unittest import mock

BRIDGE_HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("OZAY_BRIDGE_PORT", "47621") or "47621")
BRIDGE_VERSION = "1.0"
MAX_BODY_BYTES = 512 * 1024
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/132.0.0.0 Safari/537.36"
)

TR_FOLD_MAP = str.maketrans({
    "ç": "c", "Ç": "c",
    "ğ": "g", "Ğ": "g",
    "ı": "i", "İ": "i", "I": "i",
    "ö": "o", "Ö": "o",
    "ş": "s", "Ş": "s",
    "ü": "u", "Ü": "u",
})

POPULAR_SITES: Dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "yt": "https://www.youtube.com",
    "ytmusic": "https://music.youtube.com",
    "youtube music": "https://music.youtube.com",
    "yt music": "https://music.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "maps": "https://www.google.com/maps",
    "google maps": "https://www.google.com/maps",
    "haritalar": "https://www.google.com/maps",
    "yandex": "https://yandex.com.tr/maps",
    "yandex maps": "https://yandex.com.tr/maps",
    "spotify": "https://open.spotify.com",
    "netflix": "https://www.netflix.com",
    "twitch": "https://www.twitch.tv",
    "kick": "https://kick.com",
    "instagram": "https://www.instagram.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "reddit": "https://www.reddit.com",
    "github": "https://github.com",
    "whatsapp": "https://web.whatsapp.com",
    "discord": "https://discord.com/app",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "hepsiburada": "https://www.hepsiburada.com",
    "trendyol": "https://www.trendyol.com",
    "amazon": "https://www.amazon.com.tr",
    "sahibinden": "https://www.sahibinden.com",
    "eksisozluk": "https://eksisozluk.com",
    "eksi sozluk": "https://eksisozluk.com",
    "wikipedia": "https://tr.wikipedia.org",
    "vikipedi": "https://tr.wikipedia.org",
    "steam": "https://store.steampowered.com",
    "eba": "https://www.eba.gov.tr",
    "meb": "https://www.meb.gov.tr",
    "edevlet": "https://www.turkiye.gov.tr",
    "e-devlet": "https://www.turkiye.gov.tr",
}

APP_ALIASES: Dict[str, List[str]] = {
    "chrome": ["chrome.exe", "google chrome"],
    "google chrome": ["chrome.exe"],
    "edge": ["msedge.exe", "microsoft edge"],
    "microsoft edge": ["msedge.exe"],
    "firefox": ["firefox.exe"],
    "notepad": ["notepad.exe"],
    "not defteri": ["notepad.exe"],
    "calc": ["calc.exe"],
    "hesap makinesi": ["calc.exe"],
    "explorer": ["explorer.exe"],
    "dosya gezgini": ["explorer.exe"],
    "cmd": ["cmd.exe"],
    "powershell": ["powershell.exe"],
    "terminal": ["wt.exe", "powershell.exe"],
    "vscode": ["code.cmd", "code.exe", "Code.exe"],
    "code": ["code.cmd", "code.exe", "Code.exe"],
    "spotify": ["Spotify.exe", "spotify:"],
    "discord": ["Discord.exe", "discord:"],
    "whatsapp": ["whatsapp:"],
    "steam": ["steam.exe", "steam://open/main"],
    "paint": ["mspaint.exe"],
    "taskmgr": ["taskmgr.exe"],
    "gorev yoneticisi": ["taskmgr.exe"],
    "settings": ["ms-settings:"],
    "ayarlar": ["ms-settings:"],
    "snipping": ["snippingtool.exe", "ms-screenclip:"],
    "ekran alintisi": ["snippingtool.exe", "ms-screenclip:"],
    "word": ["winword.exe"],
    "excel": ["excel.exe"],
    "powerpoint": ["powerpnt.exe"],
    "vlc": ["vlc.exe"],
    "obs": ["obs64.exe", "obs32.exe"],
}

FOLDER_ALIASES: Dict[str, str] = {
    "masaustu": "Desktop",
    "desktop": "Desktop",
    "indirilenler": "Downloads",
    "downloads": "Downloads",
    "belgeler": "Documents",
    "documents": "Documents",
    "resimler": "Pictures",
    "pictures": "Pictures",
    "muzik": "Music",
    "music": "Music",
    "videolar": "Videos",
    "videos": "Videos",
}

VK_MAP: Dict[str, int] = {
    "ctrl": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "enter": 0x0D,
    "esc": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pgdn": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "printscreen": 0x2C,
    "volume_mute": 0xAD,
    "volume_down": 0xAE,
    "volume_up": 0xAF,
    "media_next": 0xB0,
    "media_prev": 0xB1,
    "media_stop": 0xB2,
    "media_play_pause": 0xB3,
}
for _i in range(1, 13):
    VK_MAP[f"f{_i}"] = 0x6F + _i
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK_MAP[_c] = ord(_c.upper())
for _d in "0123456789":
    VK_MAP[_d] = ord(_d)

KEY_ALIASES: Dict[str, str] = {
    "control": "ctrl",
    "lctrl": "ctrl",
    "rctrl": "ctrl",
    "return": "enter",
    "escape": "esc",
    "windows": "win",
    "super": "win",
    "meta": "win",
    "lwin": "win",
    "del": "delete",
    "ins": "insert",
    "pageup": "pgup",
    "page_up": "pgup",
    "pagedown": "pgdn",
    "page_down": "pgdn",
    "prtsc": "printscreen",
    "print": "printscreen",
    "spacebar": "space",
    "arrowup": "up",
    "arrowdown": "down",
    "arrowleft": "left",
    "arrowright": "right",
}

MEDIA_COMMANDS: Dict[str, Tuple[int, str]] = {
    "play_pause": (0xB3, "Oynat/Duraklat"),
    "play": (0xB3, "Oynat/Duraklat"),
    "pause": (0xB3, "Oynat/Duraklat"),
    "oynat": (0xB3, "Oynat/Duraklat"),
    "duraklat": (0xB3, "Oynat/Duraklat"),
    "next": (0xB0, "Sonraki parça"),
    "sonraki": (0xB0, "Sonraki parça"),
    "prev": (0xB1, "Önceki parça"),
    "previous": (0xB1, "Önceki parça"),
    "onceki": (0xB1, "Önceki parça"),
    "stop": (0xB2, "Medya durduruldu"),
    "durdur": (0xB2, "Medya durduruldu"),
    "vol_up": (0xAF, "Ses artırıldı"),
    "volume_up": (0xAF, "Ses artırıldı"),
    "sesi ac": (0xAF, "Ses artırıldı"),
    "ses ac": (0xAF, "Ses artırıldı"),
    "sesi artir": (0xAF, "Ses artırıldı"),
    "vol_down": (0xAE, "Ses kısıldı"),
    "volume_down": (0xAE, "Ses kısıldı"),
    "sesi kis": (0xAE, "Ses kısıldı"),
    "ses kis": (0xAE, "Ses kısıldı"),
    "mute": (0xAD, "Sessize alma değiştirildi"),
    "sessiz": (0xAD, "Sessize alma değiştirildi"),
    "sessize al": (0xAD, "Sessize alma değiştirildi"),
}


# ---------------------------------------------------------------------------
# Yardımcı metin ve ağ fonksiyonları
# ---------------------------------------------------------------------------

def fold_tr(text: str) -> str:
    """Türkçe karakterleri sadeleştirerek küçük harfe çevirir."""
    return re.sub(r"\s+", " ", (text or "").translate(TR_FOLD_MAP).lower()).strip()


def strip_html(raw: str) -> str:
    """HTML etiketlerini temizleyip entity karakterlerini çözer."""
    cleaned = re.sub(r"<[^>]+>", " ", raw or "")
    cleaned = html_lib.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def http_get_text(url: str, timeout: float = 5.0, headers: Optional[Dict[str, str]] = None) -> str:
    hdrs = {"User-Agent": BROWSER_UA, "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        return data.decode(charset, errors="replace")


# ---------------------------------------------------------------------------
# Web Arama: DuckDuckGo HTML + Wikipedia TR
# ---------------------------------------------------------------------------

def _unwrap_ddg_url(href: str) -> str:
    href = html_lib.unescape((href or "").strip())
    if href.startswith("//"):
        href = "https:" + href
    parsed = urllib.parse.urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = urllib.parse.parse_qs(parsed.query)
        target = qs.get("uddg", [""])[0]
        if target:
            return target
    return href


def parse_ddg_html(html_text: str, limit: int = 5) -> List[Dict[str, str]]:
    """DuckDuckGo HTML arama çıktısından başlık, özet ve URL listesi çıkarır."""
    results: List[Dict[str, str]] = []
    if not html_text:
        return results

    link_re = re.compile(
        r'<a[^>]*class="[^"]*\bresult__a\b[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        re.IGNORECASE | re.DOTALL,
    )
    snip_re = re.compile(
        r'<(?:a|div|span)[^>]*class="[^"]*\bresult__snippet\b[^"]*"[^>]*>(.*?)</(?:a|div|span)>',
        re.IGNORECASE | re.DOTALL,
    )

    matches = list(link_re.finditer(html_text))
    for i, m in enumerate(matches):
        if len(results) >= limit:
            break
        raw_url, raw_title = m.group(1), m.group(2)
        title = strip_html(raw_title)
        url = _unwrap_ddg_url(raw_url)
        seg_end = matches[i + 1].start() if i + 1 < len(matches) else len(html_text)
        block = html_text[m.end():min(seg_end, m.end() + 4000)]
        sm = snip_re.search(block)
        snippet = strip_html(sm.group(1)) if sm else ""
        if not title:
            continue
        results.append({"title": title, "snippet": snippet, "url": url, "source": "duckduckgo"})
    return results


def parse_wikipedia_tr(api_json: Dict[str, Any], top_summary: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    """Wikipedia TR search API JSON çıktısını normalize eder."""
    results: List[Dict[str, str]] = []
    items = (api_json or {}).get("query", {}).get("search", []) or []
    top_extract = ""
    top_url = ""
    if isinstance(top_summary, dict):
        top_extract = re.sub(r"\s+", " ", str(top_summary.get("extract") or "")).strip()
        top_url = str((top_summary.get("content_urls") or {}).get("desktop", {}).get("page") or "")

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        title = strip_html(str(item.get("title") or ""))
        if not title:
            continue
        snippet = strip_html(str(item.get("snippet") or ""))
        if idx == 0 and top_extract:
            snippet = top_extract[:450]
        page_url = top_url if (idx == 0 and top_url) else (
            "https://tr.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
        )
        results.append({"title": title, "snippet": snippet, "url": page_url, "source": "wikipedia"})
    return results


def merge_search_results(
    wiki_results: Sequence[Dict[str, str]],
    ddg_results: Sequence[Dict[str, str]],
    limit: int = 5,
) -> List[Dict[str, str]]:
    """Wikipedia TR ve DuckDuckGo sonuçlarını tekilleştirerek ilk N sonucu döndürür."""
    merged: List[Dict[str, str]] = []
    seen_titles: set[str] = set()
    seen_urls: set[str] = set()

    def _add(item: Dict[str, str]) -> None:
        if len(merged) >= limit:
            return
        title = str(item.get("title") or "").strip()
        snippet = str(item.get("snippet") or "").strip()
        url = str(item.get("url") or "").strip()
        source = str(item.get("source") or "web").strip()
        if not title:
            return
        tk = fold_tr(title)
        uk = url.rstrip("/").lower() if url else ""
        if tk in seen_titles or (uk and uk in seen_urls):
            return
        seen_titles.add(tk)
        if uk:
            seen_urls.add(uk)
        merged.append({"title": title, "snippet": snippet, "url": url, "source": source})

    # Önce Wikipedia TR'nin en iyi 1-2 özeti, ardından DuckDuckGo gerçek web sonuçları
    for r in wiki_results[:2]:
        _add(r)
    for r in ddg_results:
        _add(r)
    for r in wiki_results[2:]:
        _add(r)
    return merged[:limit]


def _fetch_ddg_results(query: str, limit: int) -> List[Dict[str, str]]:
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(query)}&kl=tr-tr"
    html_text = http_get_text(url, timeout=5.0)
    return parse_ddg_html(html_text, limit=limit)


def _fetch_wiki_tr_results(query: str) -> List[Dict[str, str]]:
    api_url = (
        "https://tr.wikipedia.org/w/api.php?action=query&list=search"
        f"&srsearch={urllib.parse.quote(query)}&srlimit=3&utf8=1&format=json"
    )
    raw = http_get_text(api_url, timeout=4.5, headers={"Accept": "application/json"})
    data = json.loads(raw)
    items = data.get("query", {}).get("search", []) or []
    top_summary: Optional[Dict[str, Any]] = None
    if items and items[0].get("title"):
        top_title = str(items[0]["title"]).replace(" ", "_")
        try:
            sum_url = f"https://tr.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(top_title)}"
            sum_raw = http_get_text(sum_url, timeout=3.0, headers={"Accept": "application/json"})
            top_summary = json.loads(sum_raw)
        except Exception:
            top_summary = None
    return parse_wikipedia_tr(data, top_summary=top_summary)


def web_search(query: str, limit: int = 5) -> List[Dict[str, str]]:
    q = (query or "").strip()
    if not q:
        return []
    limit = max(1, min(8, int(limit)))
    wiki_res: List[Dict[str, str]] = []
    ddg_res: List[Dict[str, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_ddg = pool.submit(_fetch_ddg_results, q, limit)
        f_wiki = pool.submit(_fetch_wiki_tr_results, q)
        try:
            ddg_res = f_ddg.result(timeout=6.0)
        except Exception:
            ddg_res = []
        try:
            wiki_res = f_wiki.result(timeout=6.0)
        except Exception:
            wiki_res = []
    return merge_search_results(wiki_res, ddg_res, limit=limit)


# ---------------------------------------------------------------------------
# YouTube RSS & Chrome Açma
# ---------------------------------------------------------------------------

def extract_channel_id(html_text: str) -> Optional[str]:
    """YouTube kanal veya arama sayfası HTML'inden UC... channel_id değerini bulur."""
    if not html_text:
        return None
    patterns = [
        r'"channelId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"',
        r'"browseId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"',
        r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"',
        r'/channel/(UC[A-Za-z0-9_-]{22})',
    ]
    for pat in patterns:
        m = re.search(pat, html_text)
        if m:
            return m.group(1)
    return None


def extract_first_video_id(html_text: str) -> Optional[str]:
    """YouTube arama sayfası HTML'inden ilk videoId değerini çıkarır."""
    if not html_text:
        return None
    m = re.search(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"', html_text)
    if m:
        return m.group(1)
    m = re.search(r'/watch\?v=([A-Za-z0-9_-]{11})', html_text)
    return m.group(1) if m else None


def parse_youtube_rss(xml_text: str) -> Optional[Dict[str, str]]:
    """Resmi YouTube Atom RSS XML'inden en güncel videonun watch?v=... bilgisini döndürür."""
    if not xml_text:
        return None
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
    }
    channel_name = (root.findtext("atom:title", default="", namespaces=ns) or "").strip()
    entries = root.findall("atom:entry", ns)
    if not entries:
        return None

    parsed_entries: List[Dict[str, str]] = []
    for entry in entries[:5]:
        vid = (entry.findtext("yt:videoId", default="", namespaces=ns) or "").strip()
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        published = (entry.findtext("atom:published", default="", namespaces=ns) or "").strip()
        link_el = entry.find('atom:link[@rel="alternate"]', ns)
        href = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        if not vid and href:
            m = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", href)
            if m:
                vid = m.group(1)
        if not vid:
            continue
        is_short = "/shorts/" in href.lower()
        watch_url = f"https://www.youtube.com/watch?v={vid}"
        parsed_entries.append({
            "video_id": vid,
            "url": watch_url,
            "title": title,
            "published": published,
            "channel": channel_name,
            "is_short": "1" if is_short else "",
        })

    if not parsed_entries:
        return None
    # Shorts olmayan en güncel normal video varsa onu tercih et, yoksa ilk kaydı dön
    chosen = next((e for e in parsed_entries if not e["is_short"]), parsed_entries[0])
    chosen.pop("is_short", None)
    return chosen


def find_chrome_executable() -> Optional[str]:
    if sys.platform == "win32":
        candidates = [
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), r"Google\Chrome\Application\chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), r"Google\Chrome\Application\chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
        ]
        for path in candidates:
            if path and os.path.isfile(path):
                return path
        found = shutil.which("chrome") or shutil.which("chrome.exe")
        if found:
            return found
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
            found = shutil.which(name)
            if found:
                return found
    return None


def open_in_chrome(url: str) -> str:
    """URL'yi doğrudan Chrome'da (bulunamazsa Edge/varsayılan tarayıcıda) açar."""
    chrome = find_chrome_executable()
    if chrome:
        kwargs: Dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([chrome, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
        return "chrome"
    if sys.platform == "win32":
        edge = shutil.which("msedge") or os.path.join(
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            r"Microsoft\Edge\Application\msedge.exe",
        )
        if edge and os.path.isfile(edge):
            subprocess.Popen([edge, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "edge"
    webbrowser.open(url)
    return "default"


def resolve_youtube_url(query: str, latest: bool = False) -> Dict[str, Any]:
    """Kanal RSS'inden son videoyu (latest=True) veya ilk eşleşen videoyu çözer."""
    q = (query or "").strip()
    search_fallback = f"https://www.youtube.com/results?search_query={urllib.parse.quote(q)}"
    if not q:
        return {"url": "https://www.youtube.com", "title": "YouTube", "channel_id": "", "source": "fallback"}

    if latest:
        channel_id: Optional[str] = None
        # 1. Kanal araması (sp=EgIQAg%3D%3D -> yalnızca kanallar)
        try:
            ch_search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(q)}&sp=EgIQAg%253D%253D"
            ch_html = http_get_text(ch_search_url, timeout=6.0)
            channel_id = extract_channel_id(ch_html)
        except Exception:
            channel_id = None

        # 2. Doğrudan @handle fallback
        if not channel_id:
            handle = re.sub(r"[^a-zA-Z0-9._-]", "", q.translate(TR_FOLD_MAP).replace(" ", ""))
            if handle:
                try:
                    h_html = http_get_text(f"https://www.youtube.com/@{handle}", timeout=5.0)
                    channel_id = extract_channel_id(h_html)
                except Exception:
                    channel_id = None

        # 3. Resmi YouTube RSS akışından son videoyu çek
        if channel_id:
            try:
                rss_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
                rss_xml = http_get_text(rss_url, timeout=6.0)
                latest_vid = parse_youtube_rss(rss_xml)
                if latest_vid and latest_vid.get("url"):
                    return {
                        "url": latest_vid["url"],
                        "title": latest_vid.get("title") or q,
                        "channel": latest_vid.get("channel") or "",
                        "published": latest_vid.get("published") or "",
                        "channel_id": channel_id,
                        "source": "rss",
                    }
            except Exception:
                pass

    # Normal arama veya RSS fallback: ilk watch?v=... linkini aç
    try:
        s_html = http_get_text(search_fallback, timeout=6.0)
        vid = extract_first_video_id(s_html)
        if vid:
            return {
                "url": f"https://www.youtube.com/watch?v={vid}",
                "title": q,
                "channel_id": "",
                "source": "search_video",
            }
    except Exception:
        pass

    return {"url": search_fallback, "title": q, "channel_id": "", "source": "search_fallback"}


def resolve_url(raw: str) -> str:
    """Popüler site kısayolunu veya alan adını güvenli http(s) URL'sine çevirir."""
    s = (raw or "").strip()
    if not s:
        return ""
    key = fold_tr(s)
    if key in POPULAR_SITES:
        return POPULAR_SITES[key]
    if re.match(r"^https?://", s, re.IGNORECASE):
        return s
    # Güvenlik: javascript:, file://, vb. şemaları reddet
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", s) or s.lower().startswith(("javascript:", "data:", "vbscript:")):
        raise ValueError("Yalnızca http:// veya https:// adresleri desteklenir.")
    if "." in s and " " not in s:
        return "https://" + s
    return "https://www.google.com/search?q=" + urllib.parse.quote(s)


# ---------------------------------------------------------------------------
# Steam manifest tarama & başlatma
# ---------------------------------------------------------------------------

def parse_library_folders_vdf(vdf_text: str) -> List[str]:
    """Steam libraryfolders.vdf içeriğinden kütüphane klasör yollarını çıkarır."""
    paths: List[str] = []
    for m in re.finditer(r'"path"\s+"([^"]+)"', vdf_text or "", re.IGNORECASE):
        raw_path = m.group(1).replace("\\\\", "\\").strip()
        if raw_path and raw_path not in paths:
            paths.append(raw_path)
    return paths


def parse_acf_manifest(acf_text: str) -> Optional[Dict[str, str]]:
    """Steam appmanifest_*.acf dosyasından appid ve oyun adını çıkarır."""
    if not acf_text:
        return None
    m_id = re.search(r'"appid"\s+"(\d+)"', acf_text, re.IGNORECASE)
    m_name = re.search(r'"name"\s+"([^"]+)"', acf_text, re.IGNORECASE)
    if not m_id or not m_name:
        return None
    return {"appid": m_id.group(1), "name": m_name.group(1).strip()}


def discover_steam_games(extra_roots: Optional[Sequence[Path]] = None) -> List[Dict[str, str]]:
    """Bilgisayardaki Steam kütüphanelerini tarayıp yüklü oyunları döndürür."""
    roots: List[Path] = []
    if extra_roots:
        roots.extend(Path(p) for p in extra_roots)

    if sys.platform == "win32":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                steam_path, _ = winreg.QueryValueEx(k, "SteamPath")
                if steam_path:
                    roots.append(Path(str(steam_path)))
        except Exception:
            pass
        for cand in (
            r"C:\Program Files (x86)\Steam",
            r"C:\Program Files\Steam",
            r"D:\Steam",
            r"D:\SteamLibrary",
            r"E:\SteamLibrary",
        ):
            roots.append(Path(cand))

    # libraryfolders.vdf dosyalarından ek kütüphaneleri ekle
    all_roots: List[Path] = []
    seen_roots: set[str] = set()
    queue = list(roots)
    while queue:
        root = queue.pop(0)
        key = str(root).lower().rstrip("\\/")
        if not key or key in seen_roots:
            continue
        seen_roots.add(key)
        all_roots.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            try:
                for p in parse_library_folders_vdf(vdf.read_text(encoding="utf-8", errors="ignore")):
                    queue.append(Path(p))
            except Exception:
                pass

    games: List[Dict[str, str]] = []
    seen_ids: set[str] = set()
    for root in all_roots:
        steamapps = root / "steamapps"
        if not steamapps.is_dir():
            continue
        for acf in sorted(steamapps.glob("appmanifest_*.acf")):
            try:
                info = parse_acf_manifest(acf.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            if not info or info["appid"] in seen_ids:
                continue
            seen_ids.add(info["appid"])
            games.append(info)
    return games


def find_steam_game(query: str, games: Sequence[Dict[str, str]]) -> Optional[Dict[str, str]]:
    """Oyun adına göre en iyi eşleşen Steam manifest kaydını bulur."""
    q = fold_tr(query)
    if not q or not games:
        return None
    q_tokens = set(re.findall(r"[a-z0-9]+", q))
    best: Optional[Dict[str, str]] = None
    best_score = 0.0

    for g in games:
        name = fold_tr(g.get("name", ""))
        if not name:
            continue
        if name == q:
            return g
        if name.startswith(q) or q.startswith(name):
            score = 0.92
        elif q in name:
            score = 0.86
        else:
            n_tokens = set(re.findall(r"[a-z0-9]+", name))
            overlap = len(q_tokens & n_tokens) / max(1, len(q_tokens)) if q_tokens else 0.0
            ratio = difflib.SequenceMatcher(None, q, name).ratio()
            score = max(overlap * 0.85, ratio * 0.78)
        if score > best_score:
            best_score = score
            best = g

    return best if best_score >= 0.45 else None


# ---------------------------------------------------------------------------
# Win32 Pencere & Klavye / Medya İşlemleri
# ---------------------------------------------------------------------------

def list_open_windows() -> List[Dict[str, Any]]:
    """Açık görünür pencereleri döndürür (Windows dışında boş liste)."""
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    windows: List[Dict[str, Any]] = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _get_proc_name(hwnd: int) -> str:
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = ctypes.c_ulong(512)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
        finally:
            kernel32.CloseHandle(handle)
        return ""

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title == "Program Manager":
            return True
        windows.append({
            "hwnd": int(hwnd),
            "title": title,
            "process": _get_proc_name(hwnd),
            "minimized": bool(user32.IsIconic(hwnd)),
            "maximized": bool(user32.IsZoomed(hwnd)),
        })
        return True

    user32.EnumWindows(EnumProc(_cb), 0)
    return windows


def find_matching_window(target: str, windows: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Hedef isim/başlığa göre en iyi eşleşen pencereyi seçer."""
    q = fold_tr(target)
    if not q or not windows:
        return None
    best: Optional[Dict[str, Any]] = None
    best_score = 0.0
    for w in windows:
        title = fold_tr(str(w.get("title") or ""))
        proc = fold_tr(str(w.get("process") or "").replace(".exe", ""))
        if q == title or q == proc:
            return w
        score = 0.0
        if q in title:
            score = 0.90
        elif q in proc:
            score = 0.85
        else:
            score = max(
                difflib.SequenceMatcher(None, q, title).ratio() * 0.75,
                difflib.SequenceMatcher(None, q, proc).ratio() * 0.72,
            )
        if score > best_score:
            best_score = score
            best = w
    return best if best_score >= 0.45 else None


def parse_hotkey(keys: Any) -> List[str]:
    """'ctrl+shift+t' veya ['ctrl', 'c'] girdisini doğrulanmış VK anahtar listesine çevirir."""
    raw_list: List[str]
    if isinstance(keys, str):
        raw_list = [p.strip() for p in re.split(r"[+\s]+", keys) if p.strip()]
    elif isinstance(keys, (list, tuple)):
        raw_list = [str(p).strip() for p in keys if str(p).strip()]
    else:
        raise ValueError("Geçerli bir kısayol tuş listesi gerekli.")

    normalized: List[str] = []
    for k in raw_list:
        lk = k.lower()
        lk = KEY_ALIASES.get(lk, lk)
        if lk not in VK_MAP:
            raise ValueError(f"Desteklenmeyen tuş: {k}")
        normalized.append(lk)
    if not normalized:
        raise ValueError("En az bir tuş belirtilmeli.")
    return normalized


def _send_vk_combo(vk_codes: Sequence[int]) -> None:
    if sys.platform != "win32":
        raise RuntimeError("Klavye kısayolları yalnızca Windows üzerinde çalışır.")
    KEYEVENTF_KEYUP = 0x0002
    user32 = ctypes.windll.user32
    for vk in vk_codes:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.015)
    for vk in reversed(vk_codes):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.015)


# ---------------------------------------------------------------------------
# Dosya işlemleri
# ---------------------------------------------------------------------------

def resolve_user_path(raw: str) -> Path:
    """Türkçe klasör takma adlarını, ~ ve %ENV% ifadelerini çözümler."""
    s = (raw or "").strip()
    if not s:
        return Path.home()
    low_s = fold_tr(s)
    if low_s in FOLDER_ALIASES:
        return Path.home() / FOLDER_ALIASES[low_s]
    expanded = os.path.expandvars(os.path.expanduser(s))
    p = Path(expanded)
    if not p.is_absolute():
        parts = p.parts
        if parts:
            first_key = fold_tr(parts[0])
            if first_key in FOLDER_ALIASES:
                return Path.home().joinpath(FOLDER_ALIASES[first_key], *parts[1:])
        return Path.home() / p
    return p


def _ps_quote(path_str: str) -> str:
    return "'" + path_str.replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# Aksiyon Yürütücüsü (/run)
# ---------------------------------------------------------------------------

def execute_action(payload: Dict[str, Any]) -> Dict[str, Any]:
    """POST /run gövdesindeki aksiyonu çalıştırır."""
    if not isinstance(payload, dict):
        raise ValueError("JSON nesnesi bekleniyor.")
    action = str(payload.get("action") or "").strip().lower()
    if not action:
        raise ValueError("action alanı gerekli.")

    if action == "youtube_play":
        query = str(payload.get("query") or payload.get("q") or "").strip()
        latest = bool(payload.get("latest", False))
        if not query:
            raise ValueError("youtube_play için query alanı gerekli.")
        resolved = resolve_youtube_url(query, latest=latest)
        browser = open_in_chrome(resolved["url"])
        label = resolved.get("title") or query
        msg = (
            f"{label} (son video) Chrome'da açıldı."
            if latest and resolved.get("source") == "rss"
            else f"{label} YouTube'da açıldı."
        )
        return {
            "ok": True,
            "action": action,
            "latest": latest,
            "url": resolved["url"],
            "title": label,
            "channel_id": resolved.get("channel_id", ""),
            "source": resolved.get("source", ""),
            "browser": browser,
            "message": msg,
        }

    if action == "open_url":
        raw = str(payload.get("url") or payload.get("site") or payload.get("query") or "").strip()
        if not raw:
            raise ValueError("open_url için url veya site alanı gerekli.")
        url = resolve_url(raw)
        browser = open_in_chrome(url)
        return {"ok": True, "action": action, "url": url, "browser": browser, "message": f"{url} açıldı."}

    if action == "open_app":
        raw_app = str(payload.get("app") or payload.get("name") or "").strip()
        if not raw_app:
            raise ValueError("open_app için app alanı gerekli.")
        key = fold_tr(raw_app)
        candidates = APP_ALIASES.get(key, [raw_app, raw_app + ".exe"])
        for cand in candidates:
            if cand.endswith(":") or "://" in cand:
                if sys.platform == "win32":
                    os.startfile(cand)  # type: ignore[attr-defined]
                    return {"ok": True, "action": action, "app": raw_app, "target": cand, "message": f"{raw_app} açıldı."}
                continue
            found = shutil.which(cand)
            if found:
                subprocess.Popen([found], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return {"ok": True, "action": action, "app": raw_app, "target": found, "message": f"{raw_app} açıldı."}
            if sys.platform == "win32" and cand.lower() == "chrome.exe":
                chrome = find_chrome_executable()
                if chrome:
                    subprocess.Popen([chrome], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return {"ok": True, "action": action, "app": raw_app, "target": chrome, "message": "Chrome açıldı."}
        # Windows Start Menu .lnk taraması
        if sys.platform == "win32":
            start_dirs = [
                Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
                Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
            ]
            for sdir in start_dirs:
                if not sdir.is_dir():
                    continue
                for lnk in sdir.rglob("*.lnk"):
                    if key in fold_tr(lnk.stem):
                        os.startfile(str(lnk))  # type: ignore[attr-defined]
                        return {"ok": True, "action": action, "app": raw_app, "target": str(lnk), "message": f"{lnk.stem} açıldı."}
        raise FileNotFoundError(f"Uygulama bulunamadı: {raw_app}")

    if action == "steam_launch":
        app_id = str(payload.get("app_id") or "").strip()
        game_q = str(payload.get("game") or payload.get("query") or payload.get("name") or "").strip()
        if not app_id:
            if not game_q:
                raise ValueError("steam_launch için game veya app_id alanı gerekli.")
            games = discover_steam_games()
            match = find_steam_game(game_q, games)
            if not match:
                raise FileNotFoundError(f"Steam oyunu bulunamadı: {game_q}")
            app_id = match["appid"]
            game_name = match["name"]
        else:
            game_name = game_q or app_id
        if not app_id.isdigit():
            raise ValueError("Geçersiz Steam app_id.")
        uri = f"steam://rungameid/{app_id}"
        if sys.platform == "win32":
            os.startfile(uri)  # type: ignore[attr-defined]
        else:
            webbrowser.open(uri)
        return {"ok": True, "action": action, "appid": app_id, "name": game_name, "uri": uri, "message": f"{game_name} başlatılıyor."}

    if action == "window_op":
        op = str(payload.get("op") or "list").strip().lower()
        if op == "list":
            wins = list_open_windows()
            return {"ok": True, "action": action, "op": "list", "windows": wins, "window_count": len(wins)}
        target = str(payload.get("target") or payload.get("title") or payload.get("app") or "").strip()
        if not target:
            raise ValueError("window_op için target alanı gerekli.")
        if sys.platform != "win32":
            raise RuntimeError("Pencere yönetimi yalnızca Windows üzerinde çalışır.")
        wins = list_open_windows()
        win = find_matching_window(target, wins)
        if not win:
            raise FileNotFoundError(f"Açık pencere bulunamadı: {target}")
        hwnd = int(win["hwnd"])
        user32 = ctypes.windll.user32
        if op == "focus":
            SW_RESTORE = 9
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
            return {"ok": True, "action": action, "op": op, "window": win, "message": f"{win['title']} öne getirildi."}
        if op == "minimize":
            SW_MINIMIZE = 6
            user32.ShowWindow(hwnd, SW_MINIMIZE)
            return {"ok": True, "action": action, "op": op, "window": win, "message": f"{win['title']} küçültüldü."}
        if op == "maximize":
            SW_MAXIMIZE = 3
            user32.ShowWindow(hwnd, SW_MAXIMIZE)
            return {"ok": True, "action": action, "op": op, "window": win, "message": f"{win['title']} büyütüldü."}
        if op == "close":
            WM_CLOSE = 0x0010
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            return {"ok": True, "action": action, "op": op, "window": win, "message": f"{win['title']} kapatılıyor."}
        raise ValueError(f"Bilinmeyen window_op: {op}")

    if action == "file_op":
        op = str(payload.get("op") or "list").strip().lower()
        target_path = resolve_user_path(str(payload.get("path") or ""))

        if op == "list":
            if not target_path.exists():
                raise FileNotFoundError(f"Klasör bulunamadı: {target_path}")
            if not target_path.is_dir():
                raise NotADirectoryError(f"Klasör değil: {target_path}")
            entries: List[Dict[str, Any]] = []
            for entry in sorted(target_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:100]:
                try:
                    stat = entry.stat()
                    entries.append({
                        "name": entry.name,
                        "path": str(entry),
                        "is_dir": entry.is_dir(),
                        "size": 0 if entry.is_dir() else stat.st_size,
                    })
                except OSError:
                    continue
            return {"ok": True, "action": action, "op": op, "path": str(target_path), "entries": entries}

        if op == "open":
            if not target_path.exists():
                raise FileNotFoundError(f"Dosya/klasör bulunamadı: {target_path}")
            if sys.platform == "win32":
                os.startfile(str(target_path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(target_path)])
            else:
                subprocess.Popen(["xdg-open", str(target_path)])
            return {"ok": True, "action": action, "op": op, "path": str(target_path), "message": f"{target_path.name} açıldı."}

        if op == "copy_to_clipboard":
            raw_paths = payload.get("paths")
            path_list = [resolve_user_path(str(p)) for p in raw_paths] if isinstance(raw_paths, list) and raw_paths else [target_path]
            for p in path_list:
                if not p.exists():
                    raise FileNotFoundError(f"Kopyalanacak dosya bulunamadı: {p}")
            if sys.platform != "win32":
                raise RuntimeError("Set-Clipboard -Path yalnızca Windows üzerinde çalışır.")
            ps_paths = ",".join(_ps_quote(str(p)) for p in path_list)
            ps_cmd = f"Set-Clipboard -Path {ps_paths}"
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.returncode != 0:
                raise RuntimeError((res.stderr or res.stdout or "Set-Clipboard başarısız").strip())
            return {
                "ok": True,
                "action": action,
                "op": op,
                "paths": [str(p) for p in path_list],
                "message": "Dosya panoya kopyalandı.",
            }

        if op == "copy":
            dest_raw = str(payload.get("dest") or "").strip()
            if not dest_raw:
                raise ValueError("file_op copy için dest alanı gerekli.")
            if not target_path.exists():
                raise FileNotFoundError(f"Kaynak bulunamadı: {target_path}")
            dest = resolve_user_path(dest_raw)
            if target_path.is_dir():
                shutil.copytree(target_path, dest, dirs_exist_ok=True)
                out_dest = dest
            else:
                out_dest = (dest / target_path.name) if dest.is_dir() else dest
                out_dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target_path, out_dest)
            return {"ok": True, "action": action, "op": op, "path": str(target_path), "dest": str(out_dest), "message": "Kopyalandı."}

        if op == "move":
            dest_raw = str(payload.get("dest") or "").strip()
            if not dest_raw:
                raise ValueError("file_op move için dest alanı gerekli.")
            if not target_path.exists():
                raise FileNotFoundError(f"Kaynak bulunamadı: {target_path}")
            dest = resolve_user_path(dest_raw)
            dest.parent.mkdir(parents=True, exist_ok=True)
            final = shutil.move(str(target_path), str(dest))
            return {"ok": True, "action": action, "op": op, "path": str(target_path), "dest": str(final), "message": "Taşındı."}

        if op == "mkdir":
            target_path.mkdir(parents=True, exist_ok=True)
            return {"ok": True, "action": action, "op": op, "path": str(target_path), "message": f"Klasör oluşturuldu: {target_path.name}"}

        raise ValueError(f"Bilinmeyen file_op: {op}")

    if action == "show_desktop":
        _send_vk_combo([VK_MAP["win"], VK_MAP["d"]])
        return {"ok": True, "action": action, "message": "Masaüstü gösterildi (Win+D)."}

    if action == "media":
        cmd = fold_tr(str(payload.get("command") or payload.get("cmd") or ""))
        if cmd not in MEDIA_COMMANDS:
            raise ValueError(f"Bilinmeyen medya komutu: {cmd}")
        vk, label = MEDIA_COMMANDS[cmd]
        steps = 1
        if cmd in ("vol_up", "volume_up", "sesi ac", "ses ac", "sesi artir", "vol_down", "volume_down", "sesi kis", "ses kis"):
            steps = max(1, min(20, int(payload.get("steps") or 5)))
        for _ in range(steps):
            _send_vk_combo([vk])
        return {"ok": True, "action": action, "command": cmd, "steps": steps, "message": label}

    if action == "hotkey":
        keys = parse_hotkey(payload.get("keys"))
        _send_vk_combo([VK_MAP[k] for k in keys])
        return {"ok": True, "action": action, "keys": keys, "message": f"Kısayol gönderildi: {'+'.join(keys)}"}

    raise ValueError(f"Desteklenmeyen aksiyon: {action}")


# ---------------------------------------------------------------------------
# HTTP Sunucusu (Chrome CORS + Private Network Access)
# ---------------------------------------------------------------------------

class OzayBridgeHandler(BaseHTTPRequestHandler):
    server_version = f"OzayPCBridge/{BRIDGE_VERSION}"

    def log_message(self, fmt: str, *args: Any) -> None:
        if os.environ.get("OZAY_BRIDGE_QUIET") == "1":
            return
        sys.stderr.write(f"[ozay-pc-kopru] {self.address_string()} - {fmt % args}\n")

    def _send_cors_headers(self) -> None:
        origin = self.headers.get("Origin")
        self.send_header("Access-Control-Allow-Origin", origin if origin else "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Requested-With")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")

    def _send_json(self, status: int, body: Dict[str, Any]) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/ping":
            wins = list_open_windows()
            self._send_json(200, {
                "ok": True,
                "service": "ozay-pc-kopru",
                "version": BRIDGE_VERSION,
                "platform": sys.platform,
                "port": self.server.server_port,
                "windows": wins,
                "window_count": len(wins),
            })
            return

        if parsed.path == "/search":
            qs = urllib.parse.parse_qs(parsed.query)
            q = (qs.get("q", [""])[0] or "").strip()
            if not q:
                self._send_json(400, {"ok": False, "error": "q parametresi gerekli."})
                return
            try:
                limit = int((qs.get("limit", ["5"])[0] or "5"))
            except ValueError:
                limit = 5
            results = web_search(q, limit=max(1, min(8, limit)))
            self._send_json(200, {"ok": True, "query": q, "results": results})
            return

        self._send_json(404, {"ok": False, "error": "Uç nokta bulunamadı."})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/run":
            self._send_json(404, {"ok": False, "error": "Uç nokta bulunamadı."})
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Geçersiz Content-Length."})
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_json(413, {"ok": False, "error": "İstek gövdesi çok büyük."})
            return
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"ok": False, "error": "Geçersiz JSON gövdesi."})
            return
        try:
            result = execute_action(payload)
            self._send_json(200, result)
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except FileNotFoundError as exc:
            self._send_json(404, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})


def create_server(port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((BRIDGE_HOST, port), OzayBridgeHandler)


# ---------------------------------------------------------------------------
# Kendi Kendini Test (--self-test)
# ---------------------------------------------------------------------------

class BridgeSelfTests(unittest.TestCase):
    def test_ddg_and_wikipedia_merge(self) -> None:
        ddg_html = (
            '<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2F1">'
            'Örnek Başlık &amp; Test</a>'
            '<a class="result__snippet">Bu bir <b>özet</b> metnidir.</a></div>'
            '<div class="result"><a class="result__a" href="https://example.org/2">İkinci Sonuç</a>'
            '<div class="result__snippet">İkinci açıklama</div></div>'
        )
        ddg = parse_ddg_html(ddg_html, limit=5)
        self.assertEqual(len(ddg), 2)
        self.assertEqual(ddg[0]["url"], "https://example.com/1")
        self.assertEqual(ddg[0]["title"], "Örnek Başlık & Test")
        self.assertEqual(ddg[0]["snippet"], "Bu bir özet metnidir.")

        wiki = parse_wikipedia_tr(
            {"query": {"search": [{"title": "Örnek Başlık & Test", "snippet": "<span class='searchmatch'>Wiki</span> özet"}, {"title": "Ankara", "snippet": "Başkent"}]}},
            top_summary={"extract": "Daha temiz giriş özeti.", "content_urls": {"desktop": {"page": "https://tr.wikipedia.org/wiki/Ornek"}}},
        )
        self.assertEqual(wiki[0]["snippet"], "Daha temiz giriş özeti.")
        merged = merge_search_results(wiki, ddg, limit=5)
        titles = [m["title"] for m in merged]
        self.assertEqual(titles, ["Örnek Başlık & Test", "Ankara", "İkinci Sonuç"])

    def test_youtube_channel_and_rss(self) -> None:
        cid = extract_channel_id('{"browseId":"UC1234567890123456789012"}')
        self.assertEqual(cid, "UC1234567890123456789012")
        self.assertEqual(extract_first_video_id('{"videoId":"dQw4w9WgXcQ"}'), "dQw4w9WgXcQ")

        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
          <title>Test Kanalı</title>
          <entry>
            <yt:videoId>SHORT123456</yt:videoId>
            <title>Kısa Video</title>
            <link rel="alternate" href="https://www.youtube.com/shorts/SHORT123456"/>
            <published>2026-12-25T10:00:00+00:00</published>
          </entry>
          <entry>
            <yt:videoId>LONG1234567</yt:videoId>
            <title>Yeni Uzun Video</title>
            <link rel="alternate" href="https://www.youtube.com/watch?v=LONG1234567"/>
            <published>2026-12-24T10:00:00+00:00</published>
          </entry>
        </feed>"""
        vid = parse_youtube_rss(rss_xml)
        self.assertIsNotNone(vid)
        assert vid is not None
        self.assertEqual(vid["url"], "https://www.youtube.com/watch?v=LONG1234567")
        self.assertEqual(vid["title"], "Yeni Uzun Video")
        self.assertEqual(vid["channel"], "Test Kanalı")

    def test_url_and_security(self) -> None:
        self.assertEqual(resolve_url("YouTube"), "https://www.youtube.com")
        self.assertEqual(resolve_url("github.com"), "https://github.com")
        with self.assertRaises(ValueError):
            resolve_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            resolve_url("javascript:alert(1)")

    def test_steam_and_window_and_hotkey(self) -> None:
        vdf = '"libraryfolders" { "0" { "path" "D:\\\\SteamLibrary" } }'
        self.assertEqual(parse_library_folders_vdf(vdf), [r"D:\SteamLibrary"])
        acf = '"AppState" { "appid" "730" "name" "Counter-Strike 2" }'
        parsed = parse_acf_manifest(acf)
        self.assertEqual(parsed, {"appid": "730", "name": "Counter-Strike 2"})
        self.assertEqual(find_steam_game("counter strike", [parsed]), parsed)

        wins = [
            {"hwnd": 1, "title": "Google Chrome", "process": "chrome.exe"},
            {"hwnd": 2, "title": "Visual Studio Code", "process": "Code.exe"},
        ]
        self.assertEqual(find_matching_window("chrome", wins)["hwnd"], 1)
        self.assertEqual(parse_hotkey("Control+Shift+T"), ["ctrl", "shift", "t"])
        with self.assertRaises(ValueError):
            parse_hotkey(["bilinmeyen_tus"])

    def test_http_endpoints_cors_pna_and_file_ops(self) -> None:
        os.environ["OZAY_BRIDGE_QUIET"] = "1"
        srv = create_server(0)
        port = srv.server_port
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # OPTIONS PNA + CORS
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/run",
                method="OPTIONS",
                headers={
                    "Origin": "https://emr9402.github.io",
                    "Access-Control-Request-Private-Network": "true",
                },
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                self.assertEqual(resp.status, 204)
                self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "https://emr9402.github.io")
                self.assertEqual(resp.headers.get("Access-Control-Allow-Private-Network"), "true")

            # GET /ping
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(data["ok"])
                self.assertIn("windows", data)

            # GET /search (mocked web_search)
            with mock.patch.object(sys.modules[__name__], "web_search", return_value=[{"title": "T", "snippet": "S", "url": "https://example.com", "source": "ddg"}]):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/search?q=test", timeout=3) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(data["ok"])
                    self.assertEqual(len(data["results"]), 1)

            # POST /run file_op lifecycle in temp dir
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                sub = base / "klasor"
                def _post(body: Dict[str, Any]) -> Dict[str, Any]:
                    r = urllib.request.Request(
                        f"http://127.0.0.1:{port}/run",
                        data=json.dumps(body).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(r, timeout=3) as rsp:
                        return json.loads(rsp.read().decode("utf-8"))

                self.assertTrue(_post({"action": "file_op", "op": "mkdir", "path": str(sub)})["ok"])
                src = sub / "not.txt"
                src.write_text("merhaba", encoding="utf-8")
                listed = _post({"action": "file_op", "op": "list", "path": str(sub)})
                self.assertEqual([e["name"] for e in listed["entries"]], ["not.txt"])
                copied = _post({"action": "file_op", "op": "copy", "path": str(src), "dest": str(base / "kopya.txt")})
                self.assertTrue(Path(copied["dest"]).is_file())
                moved = _post({"action": "file_op", "op": "move", "path": str(base / "kopya.txt"), "dest": str(base / "tasindi.txt")})
                self.assertTrue(Path(moved["dest"]).is_file())
                self.assertFalse((base / "kopya.txt").exists())
        finally:
            srv.shutdown()
            srv.server_close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in args:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(BridgeSelfTests)
        res = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if res.wasSuccessful() else 1

    port = DEFAULT_PORT
    for i, a in enumerate(args):
        if a == "--port" and i + 1 < len(args):
            port = int(args[i + 1])

    srv = create_server(port)
    print(f"Özay PC Köprüsü çalışıyor: http://{BRIDGE_HOST}:{port} (Çıkmak için Ctrl+C)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nÖzay PC Köprüsü kapatılıyor...")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
