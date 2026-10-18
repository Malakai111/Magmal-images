import string
import json
import subprocess
import os
import sys
import time
from typing import Tuple, Optional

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

def fetch_tag_info(tag: str) -> Tuple[str, Optional[bool]]:
    """
    Fetch team info for a tag from Nitrotype API.
    Returns (tag, is_available) where True=available, False=taken, None=failed.
    """
    url = f"https://www.nitrotype.com/api/v2/teams/{tag}"
    max_retries = 3

    for attempt in range(max_retries + 1):
        try:
            cmd = ['curl', '-s', '-w', '\n%{http_code}',
                   '--max-time', '15', '--connect-timeout', '10']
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
                if attempt < max_retries:
                    time.sleep(2)
                    continue
                return tag, None

            if status == '429':
                if attempt < max_retries:
                    print(f"  {Colors.YELLOW}Rate limited on {tag}, retrying in 5s...{Colors.RESET}")
                    time.sleep(5)
                    continue
                return tag, None

            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                if attempt < max_retries:
                    time.sleep(2)
                    continue
                return tag, None

            if not isinstance(data, dict):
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

        except Exception:
            if attempt < max_retries:
                time.sleep(2)
                continue
            return tag, None

    return tag, None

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
    print_step("Scanning tags sequentially (rate-limited to avoid HTTP 429)...")

    for i, tag in enumerate(tags):
        tag_result, is_available = fetch_tag_info(tag)

        if is_available:
            available_tags.append(tag_result)
        elif is_available is False:
            taken_tags.append(tag_result)
        else:
            failed_tags.append(tag_result)

        if (i + 1) % 50 == 0 or (i + 1) == total:
            elapsed = time.time() - start_time
            print(f"\r{Colors.CYAN}[{i+1}/{total}] {Colors.GRAY}{elapsed:.1f}s elapsed{Colors.RESET}", end="")

        time.sleep(0.8)

    print()

    elapsed = time.time() - start_time

    print(f"\n{Colors.BOLD}{Colors.MAGENTA}{'-' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}SCAN COMPLETE{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}{'-' * 60}{Colors.RESET}")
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
        print(f"{Colors.YELLOW}{len(failed_tags)} tags could not be checked:{Colors.RESET}")
        for tag in failed_tags:
            print(f"  {Colors.GRAY}{tag}{Colors.RESET}")

    if available_tags:
        print(f"\n{Colors.BOLD}{Colors.CYAN}Available tags:{Colors.RESET}")
        sample = available_tags[:20]
        for i in range(0, len(sample), 5):
            row = sample[i:i+5]
            print(f"  {Colors.MAGENTA}{'  '.join(row)}{Colors.RESET}")
        if len(available_tags) > 20:
            print(f"  {Colors.GRAY}... and {len(available_tags) - 20} more{Colors.RESET}")

if __name__ == "__main__":
    main()
