import itertools
import string
import json
import subprocess
import os
import concurrent.futures
import time
from typing import Tuple, Optional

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

def print_success(message: str):
    print(f"{Colors.GREEN}{Colors.BOLD}[+] {message}{Colors.RESET}")

def print_error(message: str):
    print(f"{Colors.RED}{Colors.BOLD}[-] {message}{Colors.RESET}")

def print_info(message: str):
    print(f"{Colors.CYAN}[i] {message}{Colors.RESET}")

def print_step(message: str):
    print(f"{Colors.BOLD}{Colors.BLUE}[*] {message}{Colors.RESET}")

def generate_two_letter_tags() -> list:
    """Generate all 2-letter uppercase tag combinations (AA to ZZ)."""
    letters = string.ascii_uppercase
    tags = [a + b for a in letters for b in letters]
    return tags

def check_tag(tag: str, max_retries: int = 2) -> Tuple[str, bool, str]:
    """
    Check if a 2-letter team tag is available on Nitrotype.
    Returns (tag, is_available, detail).
    A tag is available if the team does not exist.
    """
    url = f"https://www.nitrotype.com/api/v2/teams/{tag}"

    for attempt in range(max_retries + 1):
        try:
            cmd = ['curl', '-s',
                   '-w', '\n%{http_code}',
                   '--max-time', '15',
                   '--connect-timeout', '10']

            for key, value in BROWSER_HEADERS.items():
                cmd.extend(['-H', f'{key}: {value}'])

            cmd.append(url)

            result = subprocess.run(cmd, capture_output=True, text=True, check=True)

            parts = result.stdout.rsplit('\n', 1)
            if len(parts) == 2:
                body, status = parts
            else:
                body = result.stdout
                status = '000'

            if status == '000':
                detail = 'Request timed out or failed to connect'
                continue

            if status == '200':
                try:
                    data = json.loads(body)
                    if isinstance(data, dict):
                        success = data.get('success', False)
                        if success:
                            if data.get('data') and data['data'].get('team'):
                                return tag, False, f"Team exists (HTTP {status})"
                            else:
                                return tag, True, f"No team found (HTTP {status})"
                    return tag, False, f"HTTP {status}"
                except json.JSONDecodeError:
                    return tag, False, f"HTTP {status} (non-JSON response)"
            else:
                return tag, True, f"Not found (HTTP {status})"

        except subprocess.CalledProcessError as e:
            detail = f"curl error: {e}"
            continue
        except Exception as e:
            detail = f"Error: {e}"
            continue

    return tag, None, detail

def main():
    os.system('cls' if os.name == 'nt' else 'clear')

    print(f"\n{Colors.BOLD}{Colors.MAGENTA}{'=' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}  NITROTYPE TEAM TAG SCANNER{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}{'=' * 60}{Colors.RESET}\n")

    tags = generate_two_letter_tags()
    total = len(tags)
    print_info(f"Scanning {total} possible 2-letter team tags (AA to ZZ)")
    print_info(f"API endpoint: https://www.nitrotype.com/api/v2/teams/<tag>")

    available_tags = []
    taken_tags = []
    failed_tags = []

    start_time = time.time()

    print_step(f"Starting scan with 15 parallel workers...")

    batch_size = 50
    completed = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=15) as executor:
        future_to_tag = {executor.submit(check_tag, tag): tag for tag in tags}

        for future in concurrent.futures.as_completed(future_to_tag):
            tag, is_available, detail = future.result()
            completed += 1

            if completed % 50 == 0 or completed == total:
                elapsed = time.time() - start_time
                rate = completed / elapsed if elapsed > 0 else 0
                remaining = (total - completed) / rate if rate > 0 else 0
                print(f"\r{Colors.CYAN}[{completed}/{total}] {Colors.GRAY}{elapsed:.1f}s elapsed, ~{remaining:.1f}s remaining{Colors.RESET}", end="")

            if is_available:
                available_tags.append(tag)
            elif is_available is False:
                taken_tags.append(tag)
            else:
                failed_tags.append((tag, detail))

    print()

    elapsed = time.time() - start_time

    print(f"\n{Colors.BOLD}{Colors.MAGENTA}{'─' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}SCAN COMPLETE{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}{'─' * 60}{Colors.RESET}")
    print(f"  {Colors.GREEN}Available: {len(available_tags)}{Colors.RESET}")
    print(f"  {Colors.RED}Taken:     {len(taken_tags)}{Colors.RESET}")
    print(f"  {Colors.YELLOW}Failed:    {len(failed_tags)}{Colors.RESET}")
    print(f"  {Colors.GRAY}Time:      {elapsed:.1f}s{Colors.RESET}")

    output_file = "available_team_tags.txt"
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("# Available Nitrotype 2-letter team tags\n")
        f.write(f"# Total scanned: {total}\n")
        f.write(f"# Available: {len(available_tags)}\n")
        f.write(f"# Taken: {len(taken_tags)}\n")
        f.write(f"# Failed: {len(failed_tags)}\n")
        f.write(f"# Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("\n")
        for tag in available_tags:
            f.write(f"{tag}\n")

    print_success(f"Saved {len(available_tags)} available tags to {output_file}")

    if failed_tags:
        print_warning_msg = f"{Colors.YELLOW}{len(failed_tags)} tags could not be checked:{Colors.RESET}"
        print(print_warning_msg)
        for tag, detail in failed_tags:
            print(f"  {Colors.GRAY}{tag}: {detail}{Colors.RESET}")

    if available_tags:
        print(f"\n{Colors.BOLD}{Colors.CYAN}Sample available tags:{Colors.RESET}")
        sample = available_tags[:20]
        for i in range(0, len(sample), 5):
            row = sample[i:i+5]
            print(f"  {Colors.MAGENTA}{'  '.join(row)}{Colors.RESET}")
        if len(available_tags) > 20:
            print(f"  {Colors.GRAY}... and {len(available_tags) - 20} more{Colors.RESET}")

if __name__ == "__main__":
    main()
