import string
import json
import os
import sys
import time
import requests

sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

class Colors:
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    WHITE = '\033[97m'
    RESET = '\033[0m'
    BOLD = '\033[1m'
    GRAY = '\033[90m'

BROWSER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept-Encoding': 'gzip, deflate',
    'Referer': 'https://www.nitrotype.com/teams',
    'Sec-Fetch-Dest': 'empty',
    'Sec-Fetch-Mode': 'cors',
    'Sec-Fetch-Site': 'same-origin',
    'DNT': '1',
}

SESSION = requests.Session()
SESSION.headers.update(BROWSER_HEADERS)

REQUEST_DELAY = 1.0
RATE_LIMIT_BACKOFF = 30

def print_success(message: str):
    print(f"{Colors.GREEN}{Colors.BOLD}[+] {message}{Colors.RESET}")

def print_info(message: str):
    print(f"{Colors.CYAN}[i] {message}{Colors.RESET}")

def print_step(message: str):
    print(f"{Colors.BOLD}{Colors.BLUE}[*] {message}{Colors.RESET}")

def generate_two_letter_tags() -> list:
    """Generate all 2-letter uppercase tag combinations (AA to ZZ)."""
    letters = string.ascii_uppercase
    return [a + b for a in letters for b in letters]

def fetch_tag(tag: str) -> Tuple[str, bool]:
    """
    Check if a 2-letter team tag is available on Nitrotype.
    Returns (tag, is_available) where True=available, False=taken.
    """
    url = f"https://www.nitrotype.com/api/v2/teams/{tag}"
    resp = SESSION.get(url, timeout=15)

    if resp.status_code == 429:
        return tag, "rate_limited"

    try:
        data = resp.json()
    except Exception:
        return tag, None

    api_status = data.get('status', '')
    results = data.get('results', {})

    if api_status == 'OK':
        if results.get('info'):
            return tag, False
        else:
            return tag, True
    elif api_status == 'INVALID_REQUEST' or results.get('noTeam'):
        return tag, True
    else:
        return tag, None

def load_progress():
    """Load previously saved progress."""
    progress_file = "tag_scan_progress.json"
    if os.path.exists(progress_file):
        try:
            with open(progress_file, 'r') as f:
                return json.load(f)
        except Exception:
            pass
    return {"available": [], "taken": [], "failed": []}

def save_progress(available, taken, failed):
    """Save progress to a JSON file."""
    progress_file = "tag_scan_progress.json"
    with open(progress_file, 'w') as f:
        json.dump({"available": available, "taken": taken, "failed": failed}, f)

def save_results(available, taken, failed, total):
    """Save results to a .txt file."""
    output_file = "available_team_tags.txt"
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("# Available Nitrotype 2-letter team tags\n")
        f.write(f"# Total scanned: {total}\n")
        f.write(f"# Available: {len(available)}\n")
        f.write(f"# Taken: {len(taken)}\n")
        f.write(f"# Failed: {len(failed)}\n")
        f.write(f"# Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("\n")
        for tag in available:
            f.write(f"{tag}\n")

def main():
    os.system('cls' if os.name == 'nt' else 'clear')

    print(f"\n{Colors.BOLD}{Colors.MAGENTA}{'=' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}  NITROTYPE TEAM TAG SCANNER{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}{'=' * 60}{Colors.RESET}\n")

    tags = generate_two_letter_tags()
    total = len(tags)
    print_info(f"Scanning {total} possible 2-letter team tags (AA to ZZ)")
    print_info(f"API endpoint: https://www.nitrotype.com/api/v2/teams/<tag>")

    progress = load_progress()
    available_tags = progress["available"]
    taken_tags = progress["taken"]
    failed_tags = progress["failed"]
    completed = len(available_tags) + len(taken_tags) + len(failed_tags)

    if completed > 0:
        print_info(f"Resuming from saved progress: {completed}/{total} already checked")

    start_time = time.time()

    remaining_tags = tags[completed:]
    print_step(f"Processing {len(remaining_tags)} remaining tags...")

    last_save = time.time()
    rate_limited = False

    for tag in remaining_tags:
        tag_result, is_available = fetch_tag(tag)

        if is_available == "rate_limited":
            rate_limited = True
            failed_tags.append(tag_result)
            print(f"  {Colors.YELLOW}Rate limited on {tag}, waiting {RATE_LIMIT_BACKOFF}s...{Colors.RESET}")
            time.sleep(RATE_LIMIT_BACKOFF)
            rate_limited = False
            continue

        if is_available:
            available_tags.append(tag_result)
        elif is_available is False:
            taken_tags.append(tag_result)
        else:
            failed_tags.append(tag_result)

        completed += 1
        time.sleep(REQUEST_DELAY)

        if completed % 25 == 0 or completed == total:
            elapsed = time.time() - start_time
            print(f"\r{Colors.CYAN}[{completed}/{total}] {Colors.GRAY}{elapsed:.1f}s - avail:{len(available_tags)} taken:{len(taken_tags)} failed:{len(failed_tags)}{Colors.RESET}", end="")
            save_progress(available_tags, taken_tags, failed_tags)
            last_save = time.time()

    print()

    elapsed = time.time() - start_time

    save_progress(available_tags, taken_tags, failed_tags)
    save_results(available_tags, taken_tags, failed_tags, total)

    print(f"\n{Colors.BOLD}{Colors.MAGENTA}{'-' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}SCAN COMPLETE{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}{'-' * 60}{Colors.RESET}")
    print(f"  {Colors.GREEN}Available: {len(available_tags)}{Colors.RESET}")
    print(f"  {Colors.RED}Taken:     {len(taken_tags)}{Colors.RESET}")
    print(f"  {Colors.YELLOW}Failed:    {len(failed_tags)}{Colors.RESET}")
    print(f"  {Colors.GRAY}Time:      {elapsed:.1f}s{Colors.RESET}")
    print_success(f"Saved {len(available_tags)} available tags to available_team_tags.txt")

    if failed_tags:
        print(f"{Colors.YELLOW}{len(failed_tags)} tags could not be checked:{Colors.RESET}")
        for tag in failed_tags[:20]:
            print(f"  {Colors.GRAY}{tag}{Colors.RESET}")
        if len(failed_tags) > 20:
            print(f"  {Colors.GRAY}... and {len(failed_tags) - 20} more{Colors.RESET}")

    if available_tags:
        print(f"\n{Colors.BOLD}{Colors.CYAN}Available tags:{Colors.RESET}")
        sample = available_tags[:20]
        for i in range(0, len(sample), 5):
            row = sample[i:i+5]
            print(f"  {Colors.MAGENTA}{'  '.join(row)}{Colors.RESET}")

if __name__ == "__main__":
    main()
