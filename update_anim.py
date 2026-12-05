import json
import os
import sys
import time
from typing import Dict, List, Optional, Tuple

import requests


# Force UTF-8 output so the status prefixes render on Windows (cp1252) too.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


class Colors:
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    GRAY = "\033[90m"
    RESET = "\033[0m"


def print_success(message: str, prefix: str = "✓"):
    print(f"{Colors.GREEN}{Colors.BOLD}{prefix} {message}{Colors.RESET}")


def print_error(message: str, prefix: str = "✗"):
    print(f"{Colors.RED}{Colors.BOLD}{prefix} {message}{Colors.RESET}")


def print_info(message: str, prefix: str = "ℹ"):
    print(f"{Colors.CYAN}{prefix} {message}{Colors.RESET}")


def print_step(message: str, prefix: str = "→"):
    print(f"{Colors.BOLD}{Colors.CYAN}{prefix} {message}{Colors.RESET}")


# Car DATA (compositions, id map, names, spritesheets) — correct build format.
SOURCE_BASE = "https://raw.githubusercontent.com/Malakai111/NT-animations/main/ntrack/vendor"
# Engine (the renderer) — pulled straight from the original upstream source.
ENGINE_URL = "https://raw.githubusercontent.com/teachingcom/nt-animator/master/dist/index.js"
ANIM_DIR = os.path.join("static", "images", "cars", "anim")
CARS_DIR = os.path.join(ANIM_DIR, "cars")

# Data manifests mirrored from SOURCE_BASE (engine handled separately above).
CORE_FILES = ["car-data.json", "car-ids.json", "car-names.json"]


def download(url: str, dest: str, timeout: int = 60) -> bool:
    """Download a single file, return True on success."""
    try:
        r = requests.get(url, timeout=timeout)
        if r.status_code != 200:
            return False
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(r.content)
        return os.path.getsize(dest) > 0
    except Exception:
        return False


def download_core() -> bool:
    print_step("Downloading engine (teachingcom/nt-animator) + data manifests", "🌐")
    ok = True

    # Engine straight from the original upstream source.
    engine_dest = os.path.join(ANIM_DIR, "nt-animator.js")
    if download(ENGINE_URL, engine_dest):
        print_success("nt-animator.js (upstream)")
    else:
        print_error("Failed: nt-animator.js (upstream)")
        ok = False

    # Data manifests from the maintained build.
    for name in CORE_FILES:
        url = f"{SOURCE_BASE}/{name}"
        dest = os.path.join(ANIM_DIR, name)
        if download(url, dest):
            print_success(f"{name}")
        else:
            print_error(f"Failed: {name}")
            ok = False
    return ok


def get_car_keys() -> List[str]:
    """Return the list of car asset keys from car-data.json 'cars' object."""
    path = os.path.join(ANIM_DIR, "car-data.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return list(data.get("cars", {}).keys())


def bump_version() -> Optional[str]:
    """Set car-data.json 'version' to now (ISO) for cache-busting. Returns new version."""
    path = os.path.join(ANIM_DIR, "car-data.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    new_version = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    data["version"] = new_version
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return new_version


def download_spritesheets(keys: List[str]) -> Tuple[int, int]:
    print_step(f"Downloading {len(keys)} spritesheets")
    success = 0
    failed = 0
    for i, key in enumerate(keys, 1):
        url = f"{SOURCE_BASE}/cars/{key}.png"
        dest = os.path.join(CARS_DIR, f"{key}.png")
        if download(url, dest):
            success += 1
        else:
            failed += 1
            if failed <= 5:
                print_error(f"spritesheet failed: {key}")
        if i % 25 == 0 or i == len(keys):
            print_info(f"  {i}/{len(keys)} processed")
    return success, failed


def main():
    print(f"{Colors.BOLD}NT animation mirror <- {SOURCE_BASE}{Colors.RESET}\n")

    if not download_core():
        print_error("Core download failed; aborting.")
        sys.exit(1)

    keys = get_car_keys()
    print_success(f"Found {len(keys)} car keys in car-data.json")

    ok, bad = download_spritesheets(keys)

    version = bump_version()
    print_success(f"Bumped car-data.json version → {version}")

    print()
    if bad == 0:
        print_success(f"Done: {ok}/{len(keys)} spritesheets mirrored.")
    else:
        print_info(f"Done: {ok} ok, {bad} failed out of {len(keys)}.")


if __name__ == "__main__":
    main()