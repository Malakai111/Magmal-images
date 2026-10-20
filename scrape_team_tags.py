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
    'Referer': 'https://www.nitrotype.com/teams',
}

session = requests.Session()
session.headers.update(BROWSER_HEADERS)

REQUEST_DELAY = 1.0
BATCH_WAIT = 300
MAX_RETRY_PASSES = 300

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

def check_tag(tag: str) -> int:
    """
    Check if a 2-letter team tag is available via Nitrotype API.
    Returns 1=available, 0=taken, -1=failed/rate-limited.
    """
    url = f"https://www.nitrotype.com/api/v2/teams/{tag}"

    try:
        resp = session.get(url, timeout=15)
    except requests.RequestException:
        return -1

    if resp.status_code == 429:
        return -1

    try:
        data = resp.json()
    except Exception:
        return -1

    api_status = data.get('status', '')
    results = data.get('results', {})

    if api_status == 'OK':
        if results.get('info'):
            return 0
        else:
            return 1
    elif api_status == 'INVALID_REQUEST' or results.get('noTeam'):
        return 1
    else:
        return -1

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
    global session

    os.system('cls' if os.name == 'nt' else 'clear')

    print(f"\n{Colors.BOLD}{Colors.MAGENTA}{'=' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}  NITROTYPE TEAM TAG SCANNER{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}{'=' * 60}{Colors.RESET}\n")

    tags = generate_two_letter_tags()
    total = len(tags)
    print_info(f"Scanning {total} possible 2-letter team tags (AA to ZZ)")
    print_info(f"API endpoint: https://www.nitrotype.com/api/v2/teams/<tag>")

    progress = load_progress()
    available_tags = set(progress.get("available", []))
    taken_tags = set(progress.get("taken", []))
    failed_tags = list(progress.get("failed", []))

    processed = available_tags | taken_tags
    if processed:
        print_info(f"Resuming from progress: {len(processed)}/{total} already checked")
        print_info(f"  Available: {len(available_tags)}, Taken: {len(taken_tags)}, Failed: {len(failed_tags)}")
        remaining = [t for t in tags if t not in processed]
    else:
        print_info(f"Starting fresh scan of {total} tags")
        remaining = tags

    start_time = time.time()
    print_step(f"First pass: checking {len(remaining)} remaining tags...")

    pass_num = 1
    while remaining and pass_num <= MAX_RETRY_PASSES:
        new_remaining = []
        checked_this_pass = 0

        for tag in remaining:
            result = check_tag(tag)

            if result == 1:
                available_tags.add(tag)
                checked_this_pass += 1
            elif result == 0:
                taken_tags.add(tag)
                checked_this_pass += 1
            else:
                new_remaining.append(tag)

            total_checked = len(available_tags) + len(taken_tags)
            if total_checked % 25 == 0 or total_checked == total:
                elapsed = time.time() - start_time
                print(f"\r{Colors.CYAN}[{total_checked}/{total}] {Colors.GRAY}{elapsed:.1f}s - avail:{len(available_tags)} taken:{len(taken_tags)} failed:{len(new_remaining)}{Colors.RESET}", end="")
                save_progress(list(available_tags), list(taken_tags), new_remaining)

            time.sleep(REQUEST_DELAY)

        remaining = new_remaining

        if remaining:
            print(f"\n\n  {Colors.YELLOW}Pass {pass_num} complete: {checked_this_pass} checked, {len(remaining)} failed (rate-limited){Colors.RESET}")
            print(f"  {Colors.YELLOW}Waiting {BATCH_WAIT}s before retry pass...{Colors.RESET}")
            print(f"  {Colors.GRAY}Progress saved to tag_scan_progress.json{Colors.RESET}")
            time.sleep(BATCH_WAIT)
            pass_num += 1

    save_progress(list(available_tags), list(taken_tags), remaining)
    save_results(list(available_tags), list(taken_tags), remaining, total)

    elapsed = time.time() - start_time

    print()
    print(f"\n{Colors.BOLD}{Colors.MAGENTA}{'-' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}SCAN COMPLETE{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}{'-' * 60}{Colors.RESET}")
    print(f"  {Colors.GREEN}Available: {len(available_tags)}{Colors.RESET}")
    print(f"  {Colors.RED}Taken:     {len(taken_tags)}{Colors.RESET}")
    print(f"  {Colors.YELLOW}Failed:    {len(remaining)}{Colors.RESET}")
    print(f"  {Colors.GRAY}Time:      {elapsed:.1f}s{Colors.RESET}")
    print(f"  {Colors.GRAY}Passes:    {pass_num}{Colors.RESET}")
    print_success(f"Saved {len(available_tags)} available tags to available_team_tags.txt")

    if remaining:
        print(f"{Colors.YELLOW}{len(remaining)} tags could not be checked (rate-limited).{Colors.RESET}")
        print(f"  {Colors.YELLOW}Re-run the script to retry failed tags.{Colors.RESET}")

    if available_tags:
        print(f"\n{Colors.BOLD}{Colors.CYAN}Available tags:{Colors.RESET}")
        sorted_avail = sorted(available_tags)
        for i in range(0, len(sorted_avail), 5):
            row = sorted_avail[i:i+5]
            print(f"  {Colors.MAGENTA}{'  '.join(row)}{Colors.RESET}")

if __name__ == "__main__":
    main()
