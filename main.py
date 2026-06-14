#!/usr/bin/env python3
"""
Guitar Tab Finder
Detects the current YouTube Music song from Chrome and opens the best
Official or Chords tab on Ultimate Guitar.
"""

import sys
import re
import json
import webbrowser
from urllib.parse import quote_plus

import asyncio
import requests

# ---------------------------------------------------------------------------
# Step 1: Detect the current song
# ---------------------------------------------------------------------------

async def _smtc_get_song():
    from winsdk.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as GSMTCSM,
    )
    manager = await GSMTCSM.request_async()

    # Try the current session first, then all sessions
    sessions = []
    current = manager.get_current_session()
    if current:
        sessions.append(current)
    for s in manager.get_sessions():
        if s not in sessions:
            sessions.append(s)

    for session in sessions:
        try:
            props = await session.try_get_media_properties_async()
            if props and props.title:
                return props.title.strip(), (props.artist or "").strip() or None
        except Exception:
            continue
    return None, None


def get_song_from_smtc():
    """
    Reads the Windows 'Now Playing' media session (SMTC).
    Works with Chrome/YouTube Music in any tab, any focus state — no Chrome config needed.
    """
    try:
        song, artist = asyncio.run(_smtc_get_song())
        return song, artist
    except Exception:
        return None, None


def get_song_from_chrome_devtools():
    """
    Queries Chrome's remote debugging port (9222) for a YouTube Music tab.
    Only works if Chrome was launched with --remote-debugging-port=9222.
    """
    try:
        resp = requests.get("http://localhost:9222/json/list", timeout=2)
        for tab in resp.json():
            title = tab.get("title", "")
            url = tab.get("url", "")
            if "music.youtube.com" in url or "youtube.com" in url:
                song, artist = _parse_yt_music_title(title)
                if song:
                    return song, artist
    except Exception:
        pass
    return None, None


def get_song_from_window_titles():
    """
    Scans Chrome window titles — only works when YouTube Music is the active,
    focused Chrome tab. Last-resort fallback.
    """
    try:
        import win32gui

        matches = []

        def callback(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if "YouTube Music" in title:
                    matches.append(title)

        win32gui.EnumWindows(callback, None)

        for title in matches:
            song, artist = _parse_yt_music_title(title)
            if song:
                return song, artist
    except ImportError:
        pass
    return None, None


def _parse_yt_music_title(title):
    title = re.sub(r'\s*-\s*(?:Google Chrome|Chromium|Microsoft Edge|Brave)\s*$', '', title)
    m = re.match(r'^(.+?)\s*-\s*(.+?)\s*-\s*YouTube Music$', title)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    m = re.match(r'^(.+?)\s*-\s*YouTube Music$', title)
    if m:
        return m.group(1).strip(), None
    return None, None


def get_current_song():
    """SMTC → Chrome DevTools Protocol → window title (each as fallback)."""
    song, artist = get_song_from_smtc()
    if song:
        print("  (detected via Windows Now Playing / SMTC)")
        return song, artist

    song, artist = get_song_from_chrome_devtools()
    if song:
        print("  (detected via Chrome DevTools Protocol)")
        return song, artist

    song, artist = get_song_from_window_titles()
    if song:
        print("  (detected via Chrome window title)")
        return song, artist

    return None, None


# ---------------------------------------------------------------------------
# Step 2: Search Ultimate Guitar
# ---------------------------------------------------------------------------

def search_ultimate_guitar(song, artist=None):
    """
    Fetches UG search results and parses the JSON embedded in the page.
    Returns (results_list, search_url).
    """
    query = f"{song} {artist}" if artist else song
    search_url = (
        f"https://www.ultimate-guitar.com/search.php"
        f"?search_type=title&value={quote_plus(query)}"
    )

    html = _fetch_ug(search_url)
    if html is None:
        return [], search_url

    results = _parse_ug_results(html)
    return results, search_url


def _fetch_ug(url):
    """
    Fetches a UG page using Chrome TLS fingerprint impersonation to bypass bot detection.
    Falls back to plain requests if curl_cffi is not installed.
    """
    try:
        from curl_cffi import requests as cffi_requests
        resp = cffi_requests.get(url, impersonate="chrome120", timeout=15)
        resp.raise_for_status()
        return resp.text
    except ImportError:
        pass

    # Plain requests fallback (may 403 on some networks)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        print(f"Warning: could not fetch UG page — {e}")
        return None


def _parse_ug_results(html):
    """
    Tries multiple patterns to extract the results JSON that UG embeds in HTML.
    """
    # Pattern 1: data-content attribute on a div (HTML-entity-encoded JSON)
    m = re.search(r'data-content="(\{.+?\})"', html)
    if m:
        raw = m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&#039;", "'")
        try:
            data = json.loads(raw)
            results = (
                data.get("store", {})
                    .get("page", {})
                    .get("data", {})
                    .get("results", [])
            )
            if results:
                return results
        except json.JSONDecodeError:
            pass

    # Pattern 2: window.UGAPP.store.page = {...}
    m = re.search(
        r'window\.UGAPP\.store\.page\s*=\s*(\{.+?\});\s*(?:\n|$)',
        html, re.DOTALL
    )
    if m:
        try:
            data = json.loads(m.group(1))
            results = data.get("data", {}).get("results", [])
            if results:
                return results
        except json.JSONDecodeError:
            pass

    # Pattern 3: broader search for results array
    m = re.search(r'"results"\s*:\s*(\[.+?\])\s*,\s*"pagination"', html, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass

    return []


# ---------------------------------------------------------------------------
# Step 3: Pick the best tab
# ---------------------------------------------------------------------------

def find_best_tabs(results):
    """
    Returns (best_official, best_chords) — either can be None if not found.
    """
    def vote_count(r):
        try:
            return int(r.get("votes", 0))
        except (ValueError, TypeError):
            return 0

    official = [r for r in results if r.get("type", "").lower() == "official"]
    chords   = [r for r in results if r.get("type", "").lower() == "chords"]

    best_official = max(official, key=vote_count) if official else None
    best_chords   = max(chords,   key=vote_count) if chords   else None

    return best_official, best_chords


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("Scanning Chrome for YouTube Music...")
    song, artist = get_current_song()

    if not song:
        print(
            "\nERROR: Could not detect what's playing.\n"
            "\nMake sure YouTube Music is open in Chrome and a song is playing.\n"
            "You should see the song name in the Windows volume popup (Now Playing).\n"
            "\nIf it still fails, try pressing a media key (play/pause) to wake\n"
            "the Windows media session, then run again.\n"
        )
        sys.exit(1)

    if artist:
        print(f'Detected: "{song}" by {artist}')
    else:
        print(f'Detected: "{song}"')

    print("\nSearching Ultimate Guitar...")
    results, search_url = search_ultimate_guitar(song, artist)

    if not results:
        print(
            "Could not parse tab results from Ultimate Guitar "
            "(their page structure may have changed).\n"
            "Opening search page instead..."
        )
        webbrowser.open(search_url)
        return

    best_official, best_chords = find_best_tabs(results)

    if not best_official and not best_chords:
        print("No Official or Chords tabs found. Opening search results...")
        webbrowser.open(search_url)
        return

    def tab_url(t):
        return t.get("tab_url") or t.get("url") or search_url

    # Open chords first so it lands in the background, then official on top
    if best_chords:
        url = tab_url(best_chords)
        print(f'Chords:   {best_chords.get("votes", "?")} votes — {url}')
        webbrowser.open_new(url)

    if best_official:
        url = tab_url(best_official)
        print(f'Official: {best_official.get("votes", "?")} votes — {url}')
        webbrowser.open_new(url)
    elif best_chords:
        print("(No Official tab found — only Chords opened)")


if __name__ == "__main__":
    main()
