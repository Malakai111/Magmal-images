"""Hall of Fame racer fetching with request throttling and local cache."""

import asyncio
import json
import os
import random
import re
import subprocess
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List

from bs4 import BeautifulSoup
import requests

try:
    from colorama import Fore, Style, init as colorama_init

    colorama_init(autoreset=True)
    _COLOR_OK = True
except Exception:  # pragma: no cover - optional dependency
    _COLOR_OK = False

_ANSI_COLORS = {
    "green": "\x1b[32m",
    "yellow": "\x1b[33m",
    "red": "\x1b[31m",
    "cyan": "\x1b[36m",
    "blue": "\x1b[34m",
    "reset": "\x1b[0m",
}


def _ansi_supported() -> bool:
    """Best-effort check for ANSI color support when colorama is not installed."""
    if _COLOR_OK:
        return True
    if os.name != "nt":
        return True
    return bool(os.environ.get("WT_SESSION") or os.environ.get("ANSICON") or os.environ.get("ConEmuANSI"))


def _color(text: str, ansi: str) -> str:
    if _COLOR_OK:
        return f"{ansi}{text}{Style.RESET_ALL}"
    if _ansi_supported():
        return f"{ansi}{text}{_ANSI_COLORS['reset']}"
    return text


def _log(message: str, level: str = "info") -> None:
    if level == "ok":
        prefix = _color("[OK]", Fore.GREEN if _COLOR_OK else _ANSI_COLORS["green"])
    elif level == "warn":
        prefix = _color("[WARN]", Fore.YELLOW if _COLOR_OK else _ANSI_COLORS["yellow"])
    elif level == "error":
        prefix = _color("[ERR]", Fore.RED if _COLOR_OK else _ANSI_COLORS["red"])
    elif level == "fetch":
        prefix = _color("[FETCH]", Fore.CYAN if _COLOR_OK else _ANSI_COLORS["cyan"])
    else:
        prefix = _color("[INFO]", Fore.BLUE if _COLOR_OK else _ANSI_COLORS["blue"])
    print(f"{prefix} {message}", flush=True)


REQUESTS_PER_MINUTE = 20
MIN_DELAY = 0.5
MAX_DELAY = 1.5
MAX_CONCURRENCY = 3

_GLOBAL_REQUEST_LOG = deque(maxlen=REQUESTS_PER_MINUTE)
_ADAPTIVE_BACKOFF = 0.0

_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
]


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": random.choice(_USER_AGENTS),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "DNT": "1",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        }
    )
    return session


_SESSION = _make_session()


def _extract_racer_info_from_html(html: str) -> Dict[str, Any] | None:
    """Extract RACER_INFO payload from NitroType racer HTML."""
    if not html:
        return None

    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script"):
        script_text = script.string or script.text or ""
        if "RACER_INFO" not in script_text:
            continue

        # Fast regex attempt similar to the bot implementation.
        regex_matches = re.findall(r'{".+}', script_text)
        if regex_matches:
            try:
                return json.loads(regex_matches[0])
            except json.JSONDecodeError:
                pass

        # Fallback: robust brace-counting extraction.
        parsed = _extract_json_object(script_text, "RACER_INFO")
        if parsed:
            return parsed

    return None


def _extract_json_object(script_text: str, marker: str) -> Dict[str, Any] | None:
    marker_index = script_text.find(marker)
    if marker_index == -1:
        return None

    brace_start = script_text.find("{", marker_index)
    if brace_start == -1:
        return None

    in_string = False
    escape_next = False
    brace_count = 0

    for i in range(brace_start, len(script_text)):
        ch = script_text[i]

        if escape_next:
            escape_next = False
            continue

        if ch == "\\":
            escape_next = True
            continue

        if ch == '"':
            in_string = not in_string
            continue

        if in_string:
            continue

        if ch == "{":
            brace_count += 1
        elif ch == "}":
            brace_count -= 1
            if brace_count == 0:
                raw_json = script_text[brace_start : i + 1]
                try:
                    return json.loads(raw_json)
                except json.JSONDecodeError:
                    return None

    return None


def _calculate_average_races_per_day(races_played: Any, created_stamp: Any) -> float:
    races = _safe_int(races_played)
    created = _safe_int(created_stamp)
    if not races or not created:
        return 0.0
    elapsed_days = (int(time.time()) - created) / (60 * 60 * 24)
    if elapsed_days <= 0:
        return 0.0
    return round(races / elapsed_days, 2)


def _get_cars_owned(racer_info: Dict[str, Any]) -> int:
    cars = racer_info.get("cars", [])
    if not isinstance(cars, list):
        return 0
    return sum(1 for car in cars if isinstance(car, (list, tuple)) and len(car) > 1 and car[1] == "owned")


def _extract_all_data(data: Dict[str, Any]) -> Dict[str, Any]:
    result = {k: v for k, v in data.items() if v not in (None, [], {})}

    created_stamp = data.get("createdStamp") or data.get("created")
    account_created_date = "N/A"
    if created_stamp:
        try:
            account_created_date = datetime.fromtimestamp(
                _safe_int(created_stamp), timezone.utc
            ).strftime("%B %d, %Y at %I:%M %p UTC")
        except (ValueError, OSError):
            account_created_date = "N/A"

    cars_owned = _get_cars_owned(data)
    result["_metadata"] = {
        "account_created_date": account_created_date,
        "account_created_stamp": created_stamp,
        "average_races_per_day": _calculate_average_races_per_day(data.get("racesPlayed", 0), created_stamp),
        "cars_owned": cars_owned,
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "fetch_timestamp": time.time(),
    }

    result["all_time_metrics"] = {
        "races": _safe_int(data.get("racesPlayed") or data.get("races")),
        "nitro_used": _safe_int(
            data.get("nitrosUsed")
            or data.get("nitros")
            or data.get("nitroUsed")
            or data.get("nitro_used")
        ),
        "profile_views": _safe_int(
            data.get("profileViews")
            or data.get("views")
            or data.get("viewsCount")
            or data.get("profile_views")
        ),
        "cars_owned": cars_owned,
        "longest_session": _safe_int(
            data.get("longestSession")
            or data.get("longest_session")
            or data.get("sessionLongest")
        ),
        "races_per_day": _calculate_average_races_per_day(
            data.get("racesPlayed") or data.get("races"),
            created_stamp,
        ),
    } 

    result["username"] = data.get("username")
    result["displayName"] = data.get("displayName") or data.get("username")
    result["title"] = data.get("title", "")
    result["membership"] = data.get("membership", "basic")
    result["wpm"] = float(data.get("wpm", 0) or 0)
    result["accuracy"] = float(data.get("accuracy", 0) or 0)
    result["carID"] = data.get("carID")
    result["carHueAngle"] = data.get("carHueAngle", 0) 
    result["tag"] = data.get("tag") or ""  
    result["tagColor"] = data.get("tagColor") or ""

    return result 
 

def _fetch_racer_info_curl(username: str) -> Dict[str, Any]:
    url = f"https://www.nitrotype.com/racer/{username}"

    curl_command = (
        f'curl -s "{url}" '
        f'-H "User-Agent: {_SESSION.headers["User-Agent"]}" '
        f'-H "Accept: {_SESSION.headers["Accept"]}"'
    )

    try:
        proc = subprocess.run(curl_command, shell=True, capture_output=True, timeout=30)
        # Decode manually to handle non-ASCII display names (e.g. emoji, special chars)
        try:
            response = proc.stdout.decode("utf-8")
        except UnicodeDecodeError:
            try:
                response = proc.stdout.decode("latin-1")
            except Exception:
                response = proc.stdout.decode("utf-8", errors="ignore")

        if "Too Many Requests" in response or not response.strip():
            return {"error": "Rate limited by NitroType", "stage": "rate_limited"}

        parsed = _extract_racer_info_from_html(response)
        if parsed:
            result_data = _extract_all_data(parsed)
            result_data["fetch_method"] = "curl"
            return result_data

        return {"error": f"No racer data found for {username}", "stage": "html_parsing"}
    except Exception as exc:  # pragma: no cover - network and system interaction
        return {"error": f"Error (curl): {type(exc).__name__}: {exc}", "stage": "curl_exception"}


async def _fetch_racer_info_playwright(username: str) -> Dict[str, Any]:
    """Fetch racer info using Playwright as fallback when direct HTTP parsing fails."""
    try:
        from playwright.async_api import async_playwright
    except Exception as exc:
        return {
            "error": f"Playwright unavailable: {type(exc).__name__}: {exc}",
            "stage": "playwright_import_error",
        }

    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=True,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                ],
            )
            context = await browser.new_context(
                viewport={"width": random.randint(1024, 1920), "height": random.randint(768, 1080)},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/112.0.5615.138 Safari/537.36"
                ),
            )
            page = await context.new_page()

            try:
                page.set_default_timeout(60000)
                await page.goto(
                    f"https://www.nitrotype.com/racer/{username}",
                    wait_until="domcontentloaded",
                    timeout=60000,
                )
                await asyncio.sleep(random.uniform(2, 4))

                html = await page.content()
                parsed = _extract_racer_info_from_html(html)
                if not parsed:
                    return {"error": f"RACER_INFO not found for {username} in Playwright response", "stage": "html_parsing"}

                result_data = _extract_all_data(parsed)
                result_data["fetch_method"] = "playwright"
                return result_data
            finally:
                await browser.close()
    except Exception as exc:
        return {"error": f"Playwright error for {username}: {type(exc).__name__}: {exc}", "stage": "playwright_exception"}


def _fetch_racer_info_requests(username: str) -> Dict[str, Any]:
    url = f"https://www.nitrotype.com/racer/{username}"
    try:
        response = _SESSION.get(url, timeout=25)
        if response.status_code == 429:
            return {"error": "Rate limited by NitroType", "stage": "rate_limited"}
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}", "stage": "http_error"}

        soup = BeautifulSoup(response.text, "html.parser")
        for script in soup.find_all("script"):
            script_text = script.string or script.text or ""
            if "RACER_INFO" not in script_text:
                continue
            parsed = _extract_json_object(script_text, "RACER_INFO")
            if parsed:
                result_data = _extract_all_data(parsed)
                result_data["fetch_method"] = "requests"
                return result_data

        return {"error": f"No racer data found for {username}", "stage": "html_parsing"}
    except Exception as exc:  # pragma: no cover - network and system interaction
        return {"error": f"Error (requests): {type(exc).__name__}: {exc}", "stage": "requests_exception"}


async def _throttle_request() -> None:
    global _ADAPTIVE_BACKOFF
    now = time.time()
    while len(_GLOBAL_REQUEST_LOG) >= REQUESTS_PER_MINUTE:
        if now - _GLOBAL_REQUEST_LOG[0] < 60:
            await asyncio.sleep(1)
            now = time.time()
        else:
            _GLOBAL_REQUEST_LOG.popleft()

    _GLOBAL_REQUEST_LOG.append(now)
    await asyncio.sleep(random.uniform(MIN_DELAY, MAX_DELAY) + _ADAPTIVE_BACKOFF)


async def _fetch_racer_info(username: str) -> Dict[str, Any]:
    await _throttle_request()

    primary = _fetch_racer_info_curl(username)
    if "error" not in primary:
        return primary

    playwright_result = await _fetch_racer_info_playwright(username)
    if "error" not in playwright_result:
        return playwright_result

    secondary = _fetch_racer_info_requests(username)
    if "error" not in secondary:
        return secondary

    # Keep a detailed chain so failures are debuggable.
    return {
        "error": (
            "Fetch method failed: "
            f"curl=({primary.get('error', 'unknown')}), "
            f"playwright=({playwright_result.get('error', 'unknown')}), "
            f"requests=({secondary.get('error', 'unknown')})"
        ),
        "stage": "fetch_failed",
        "curl_error": primary.get("error"),
        "curl_stage": primary.get("stage"),
        "playwright_error": playwright_result.get("error"),
        "playwright_stage": playwright_result.get("stage"),
        "requests_error": secondary.get("error"),
        "requests_stage": secondary.get("stage"),
    }


TRANSIENT_STAGES = {
    "rate_limited",
    "playwright_exception",
    "requests_exception",
    "http_error",
    "curl_exception",
    "html_parsing",
    "fetch_failed",
}


async def _fetch_with_limit(username: str, semaphore: asyncio.Semaphore, retries: int = 3) -> Dict[str, Any]:
    global _ADAPTIVE_BACKOFF
    async with semaphore:
        for attempt in range(retries):
            _log(f"{username} (attempt {attempt + 1}/{retries})", "fetch")
            result = await _fetch_racer_info(username)

            # True success path
            if "error" not in result:
                _ADAPTIVE_BACKOFF = max(0.0, _ADAPTIVE_BACKOFF - 0.2)
                method = result.get("fetch_method")
                if method:
                    _log(f"{username} success: fetched data from Nitro Type via {method}", "ok")
                else:
                    _log(f"{username} success: fetched data from Nitro Type", "ok")
                return result

            # Retry transient responses (rate limits, timeouts, parsing failures)
            if result.get("stage") in TRANSIENT_STAGES:
                _ADAPTIVE_BACKOFF = min(10.0, _ADAPTIVE_BACKOFF + 1.0)
                wait_time = (2 ** attempt) + random.random() + _ADAPTIVE_BACKOFF
                _log(
                    f"{username} transient failure ({result.get('stage')}), retrying in {wait_time:.1f}s",
                    "warn",
                )
                await asyncio.sleep(wait_time)
                continue

            # Any other error should fail immediately
            _log(f"{username} failed: {result.get('error', 'fetch failed')}", "error")
            return result

        _log(f"{username} failed after retries", "error")
        return {"error": "Failed after retries", "stage": "fetch_failed"}


async def _fetch_many(usernames: List[str]) -> Dict[str, Dict[str, Any]]:
    semaphore = asyncio.Semaphore(MAX_CONCURRENCY)
    tasks = [_fetch_with_limit(username, semaphore) for username in usernames]
    results = await asyncio.gather(*tasks)
    return {username: result for username, result in zip(usernames, results)}


def _repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cache_path() -> str:
    return os.path.join(_repo_root(), "hall_of_fame_racers.json")


def _extra_users_path() -> str:
    return os.path.join(_repo_root(), "hall_of_fame_extra_users.json")


def _failed_racers_path() -> str:
    return os.path.join(_repo_root(), "hall_of_fame_failed_racers.json")


def load_hall_of_fame_extra_users() -> List[str]:
    path = _extra_users_path()
    if not os.path.exists(path):
        return []

    try:
        with open(path, "r", encoding="utf-8") as file:
            payload = json.load(file)
            if isinstance(payload, list):
                return [str(item).strip() for item in payload if str(item).strip()]
    except Exception:
        pass
    return []


def _save_hall_of_fame_extra_users(usernames: List[str]) -> None:
    normalized = sorted({u.strip() for u in usernames if u and u.strip()})
    path = _extra_users_path()
    with open(path, "w", encoding="utf-8") as file:
        json.dump(normalized, file, ensure_ascii=True, indent=2)


def add_hall_of_fame_extra_user(username: str) -> tuple[bool, str, List[str]]:
    username = (username or "").strip()
    if not username:
        return False, "Username is required", load_hall_of_fame_extra_users()

    existing = load_hall_of_fame_extra_users()
    lowered = {u.lower() for u in existing}
    if username.lower() not in lowered:
        existing.append(username)
        _save_hall_of_fame_extra_users(existing)
    return True, f"Added {username}", load_hall_of_fame_extra_users()


def load_hall_of_fame_cache() -> Dict[str, Any]:
    path = _cache_path()
    if not os.path.exists(path):
        return {"updated_at": None, "racers": []}

    try:
        with open(path, "r", encoding="utf-8") as file:
            payload = json.load(file)
            if isinstance(payload, dict):
                return payload
    except Exception:
        pass

    return {"updated_at": None, "racers": []}


def _save_hall_of_fame_cache(payload: Dict[str, Any]) -> None:
    path = _cache_path()
    with open(path, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=True, indent=2)


def _save_failed_racers(payload: Dict[str, Any]) -> None:
    path = _failed_racers_path()
    with open(path, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=True, indent=2)


def refresh_hall_of_fame_cache(
    extra_usernames: List[str] | None = None,
    # legacy params kept for call-site compat but ignored
    tracked_teams: List[str] | None = None,
    fetch_team_data_from_api: Callable | None = None,
) -> Dict[str, Any]:
    """Re-fetch all users listed in extra_usernames and rebuild the cache.

    Team-based fetching has been removed; only the JSON extra-users list
    drives the Hall of Fame.
    """
    usernames = [u.strip() for u in (extra_usernames or []) if (u or "").strip()]
    _log(f"Starting Hall of Fame refresh for {len(usernames)} extra user(s) (teams ignored)")

    if not usernames:
        payload: Dict[str, Any] = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "total_racers": 0,
            "failed_racers": 0,
            "racers": [],
        }
        _save_hall_of_fame_cache(payload)
        _save_failed_racers({"updated_at": payload["updated_at"], "failed_racers": []})
        return payload

    fetched_results = asyncio.run(_fetch_many(usernames))

    racers: List[Dict[str, Any]] = []
    failed_racers: List[Dict[str, Any]] = []
    for username in usernames:
        fetched = fetched_results.get(username, {})
        if not isinstance(fetched, dict) or "error" in fetched:
            error_message = (fetched or {}).get("error", "unknown error")
            _log(f"{username} failed: {error_message}", "error")
            failed_racers.append({
                "username": username,
                "error": error_message,
                "stage": (fetched or {}).get("stage"),
            })
            continue

        _log(f"{username} fetched successfully", "ok")
        metrics = fetched.get("all_time_metrics") or {}
        racer = {
            "username": username,
            "displayName": fetched.get("displayName") or username,
            "team_tag": fetched.get("tag") or "",
            "team_color": fetched.get("tagColor") or "64748b",
            "membership": fetched.get("membership", "basic"),
            "title": fetched.get("title", ""),
            "wpm": float(fetched.get("wpm", 0) or 0),
            "accuracy": float(fetched.get("accuracy", 0) or 0),
            "races": _safe_int(metrics.get("races", 0)),
            "points": 0.0,
            "carID": fetched.get("carID"),
            "carHueAngle": fetched.get("carHueAngle", 0),
            "nitro_used": _safe_int(metrics.get("nitro_used", 0)),
            "profile_views": _safe_int(metrics.get("profile_views", 0)),
            "cars_owned": _safe_int(metrics.get("cars_owned", 0)),
            "longest_session": _safe_int(metrics.get("longest_session", 0)),
            "races_per_day": _safe_float(metrics.get("races_per_day", 0.0)),
            "fetch_method": fetched.get("fetch_method"),
            "fetch_error": None,
        }
        racers.append(racer)

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_racers": len(racers),
        "failed_racers": len(failed_racers),
        "racers": racers,
    }
    _save_hall_of_fame_cache(payload)
    _save_failed_racers({
        "updated_at": payload["updated_at"],
        "failed_racers": failed_racers,
        "total_failed": len(failed_racers),
    })
    _log(f"Hall of Fame cache updated with {len(racers)} racer(s)", "ok")
    return payload


def fetch_and_add_many_users(
    usernames: List[str],
    min_races: int | None = None,
    already_in_cache: set | None = None,
) -> Dict[str, Any]:
    """Batch-fetch many users and inject qualified ones into the cache.

    Args:
        usernames:        Ordered list of NitroType usernames to process.
        min_races:        If set, reject racers whose race count is below this.
        already_in_cache: Lowercase usernames already present in the cache;
                          these are skipped immediately.

    Returns a dict with keys: added, skipped, warnings, errors.
    """
    if already_in_cache is None:
        already_in_cache = set()

    to_fetch = [u for u in usernames if u.lower() not in already_in_cache]

    if not to_fetch:
        return {
            "added": [],
            "skipped": [{"username": u, "reason": "already added"} for u in usernames],
            "warnings": [],
            "errors": [],
        }

    _log(f"Batch fetching {len(to_fetch)} user(s)", "fetch")
    fetched_results = asyncio.run(_fetch_many(to_fetch))

    # Load cache once, update in memory, save once at the end
    payload = load_hall_of_fame_cache()
    racers: List[Dict[str, Any]] = payload.get("racers", [])
    cache_index = {(r.get("username") or "").lower(): i for i, r in enumerate(racers)}

    added: List[str] = []
    skipped: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    for username in usernames:
        key = username.lower()

        if key in already_in_cache:
            skipped.append({"username": username, "reason": "already added"})
            continue

        fetched = fetched_results.get(username, {})

        if not isinstance(fetched, dict) or "error" in fetched:
            errors.append({"username": username, "error": (fetched or {}).get("error", "fetch failed")})
            continue

        metrics = fetched.get("all_time_metrics") or {}
        racer: Dict[str, Any] = {
            "username": username,
            "displayName": fetched.get("displayName") or username,
            "team_tag": fetched.get("tag") or "",
            "team_color": fetched.get("tagColor") or "64748b",
            "membership": fetched.get("membership", "basic"),
            "title": fetched.get("title", ""),
            "wpm": float(fetched.get("wpm", 0) or 0),
            "accuracy": float(fetched.get("accuracy", 0) or 0),
            "races": _safe_int(metrics.get("races", 0)),
            "points": 0.0,
            "carID": fetched.get("carID"),
            "carHueAngle": fetched.get("carHueAngle", 0),
            "nitro_used": _safe_int(metrics.get("nitro_used", 0)),
            "profile_views": _safe_int(metrics.get("profile_views", 0)),
            "cars_owned": _safe_int(metrics.get("cars_owned", 0)),
            "longest_session": _safe_int(metrics.get("longest_session", 0)),
            "races_per_day": _safe_float(metrics.get("races_per_day", 0.0)),
            "fetch_method": fetched.get("fetch_method"),
            "fetch_error": None,
        }

        if min_races is not None and racer["races"] < int(min_races):
            warnings.append({
                "username": username,
                "reason": "racer doesn't meet the requirement of 50,000 races",
                "races": racer["races"],
            })
            continue

        if key in cache_index:
            racers[cache_index[key]] = racer
        else:
            cache_index[key] = len(racers)
            racers.append(racer)

        added.append(username)

    payload["racers"] = racers
    payload["total_racers"] = len(racers)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_hall_of_fame_cache(payload)

    return {"added": added, "skipped": skipped, "warnings": warnings, "errors": errors}


def fetch_and_add_single_user(username: str, min_races: int | None = None) -> tuple[bool, str, Dict[str, Any]]:
    """Fetch a single user's NitroType data and inject/update them in the cache."""
    username = (username or "").strip()
    if not username:
        return False, "Username is required", {}

    _log(f"Fetching single user: {username}", "fetch")
    fetched = asyncio.run(_fetch_with_limit(username, asyncio.Semaphore(1)))

    if "error" in fetched:
        _log(f"Failed to fetch {username}: {fetched['error']}", "error")
        return False, fetched["error"], {}

    metrics = fetched.get("all_time_metrics") or {}
    racer = {
        "username": username,
        "displayName": fetched.get("displayName") or username,
        "team_tag": fetched.get("tag") or "",
        "team_color": fetched.get("tagColor") or "64748b",
        "membership": fetched.get("membership", "basic"),
        "title": fetched.get("title", ""),
        "wpm": float(fetched.get("wpm", 0) or 0),
        "accuracy": float(fetched.get("accuracy", 0) or 0),
        "races": _safe_int(metrics.get("races", 0)),
        "points": 0.0,
        "carID": fetched.get("carID"),
        "carHueAngle": fetched.get("carHueAngle", 0),
        "nitro_used": _safe_int(metrics.get("nitro_used", 0)),
        "profile_views": _safe_int(metrics.get("profile_views", 0)),
        "cars_owned": _safe_int(metrics.get("cars_owned", 0)),
        "longest_session": _safe_int(metrics.get("longest_session", 0)),
        "races_per_day": _safe_float(metrics.get("races_per_day", 0.0)),
        "fetch_method": fetched.get("fetch_method"),
        "fetch_error": None,
    }

    if min_races is not None and racer["races"] < int(min_races):
        return False, "racer doesn't meet the requirement of 50,000 races", racer

    payload = load_hall_of_fame_cache()
    racers = payload.get("racers", [])

    # Replace existing entry if already present, else append
    existing_index = next(
        (i for i, r in enumerate(racers) if (r.get("username") or "").lower() == username.lower()),
        None,
    )
    if existing_index is not None:
        racers[existing_index] = racer
    else:
        racers.append(racer)

    payload["racers"] = racers
    payload["total_racers"] = len(racers)
    _save_hall_of_fame_cache(payload)
    _log(f"Injected {username} into cache (total {len(racers)} racers)", "ok")
    return True, f"Fetched and added {username}", racer


def sort_hall_of_fame_racers(racers: List[Dict[str, Any]], category: str) -> List[Dict[str, Any]]:
    category_map = {
        "races": "races",
        "nitro_used": "nitro_used",
        "profile_views": "profile_views",
        "cars_owned": "cars_owned",
        "longest_session": "longest_session",
        "races_per_day": "races_per_day",
    }

    metric = category_map.get(category, "races")

    def _metric_value(racer: Dict[str, Any]) -> float:
        if metric == "races_per_day":
            return _safe_float(racer.get(metric, 0.0))
        return float(_safe_int(racer.get(metric, 0)))

    sorted_racers = sorted(racers, key=_metric_value, reverse=True)

    for index, racer in enumerate(sorted_racers, start=1):
        racer["rank"] = index
        current_value = _metric_value(racer)
        racer["metric_value"] = current_value
        if index == 1:
            racer["gap_to_next"] = None
        else:
            previous_value = _metric_value(sorted_racers[index - 2])
            racer["gap_to_next"] = max(0.0, previous_value - current_value)

    return sorted_racers
