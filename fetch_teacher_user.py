import subprocess
import json
import sys
from typing import Optional


class Colors:
    GREEN = "\033[92m"
    RED = "\033[91m"
    CYAN = "\033[96m"
    YELLOW = "\033[93m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


BASE_URL = "https://teachers.nitrotype.com"
TOKEN = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpc3MiOiJodHRwOi8vdGVhY2hlcnMubml0cm90eXBlLmNvbS9hcGl2MS90ZWFjaGVyL3NjaG9vbHMvMzczMDIwIiwiaWF0IjoxNzk0NDY0MjQyLCJleHAiOjE3OTQ1MDc2MTMsIm5iZiI6MTc5NDQ2NDQxMywianRpIjoiUTlXSGI5d1B6WnQ4QXo4USIsInN1YiI6IjY5MDM0MyIsInBydiI6IjNkOWVhMmFjZDRiMzQwZjY1ZDZhZGEyY2Y1NjVlNjRkNDg0NjI3NzAiLCJpZGVudGlmaWVyIjoidGVhY2hlcl9pZCIsImxvZ2luX3R5cGUiOiJnb29nbGUiLCJ0ZWFjaGVyX2lkIjo2OTAzNDMsImRpc3RyaWN0X2lkIjozNzE4MzksInNjaG9vbF9pZCI6MzczMDIwLCJyb2xlIjoiZGlzdHJpY3RfYWRtaW4iLCJ0aW1lem9uZSI6IkFtZXJpY2EvTmV3X1lvcmsiLCJzc29fdG9rZW4iOiJ5YTI5LmEwQWVoZlRPbjc0MGhnbVB4LVJIZ1NMM2g3X1dIRnhRU1pSVU95eFBPeXJJdHQteENrMElCclpBMk9WbGdodTVQZmUzQXcyMG15bHktX3BPN1BWUElEYVFmZ3I1TVRaQXhQZGktRnIwQlVXbUZ4RFlYaHl3U0dGckVHWGlUZzJITTlkbVlqU3FIb2VxQm1DcEhXTzFoNk00VnoybF9NMFN0UHo5NGRBSzY2UkRUMTA4cWFWY1cyVGpMTXp4ajI5QTJXT2hEMDNVOGFDZ1lLQWZvU0FRNFNGUUhHWDJNaTVzSEliUU9hRWxXdk5VZm5uT1NhQncwMjA2Iiwic3NvX3Rva2VuX2V4cGlyZSI6MTc5NDQ2Nzg0MCwicHJpbWFyeV9yb2xlIjoiZGlzdHJpY3RfYWRtaW4ifQ.nAaWEwVfmZovoQnkX3SHdhY0Tg8l4iUdljbHLEaj7b8"


def run_curl(url: str, token: str, insecure: bool = False, timeout: int = 30) -> Optional[str]:
    """Execute curl command and return response."""
    cmd = [
        "curl", "-s", "--max-time", str(timeout), "--connect-timeout", "10",
        "-H", f"Authorization: Bearer {token}",
        "-H", "Accept: application/json",
        url,
    ]
    if insecure:
        cmd.insert(2, "-k")
        print(f"{Colors.YELLOW}⚠  Using insecure connection (SSL verification disabled){Colors.RESET}")

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=timeout)
        return result.stdout
    except subprocess.CalledProcessError as e:
        print(f"{Colors.RED}curl failed with exit code {e.returncode}{Colors.RESET}")
        if e.stderr:
            print(f"  stderr: {e.stderr[:500]}")
        return None
    except FileNotFoundError:
        print(f"{Colors.RED}curl command not found. Please install curl.{Colors.RESET}")
        return None
    except subprocess.TimeoutExpired:
        print(f"{Colors.RED}curl timed out after {timeout}s{Colors.RESET}")
        return None


def fetch_teacher_user(token: str, user_id: int):
    url = f"{BASE_URL}/apiv1/teacher/users/{user_id}"
    print(f"{Colors.BOLD}{Colors.CYAN}GET {url}{Colors.RESET}")

    body = run_curl(url, token)
    if body is None:
        return None

    print(f"{Colors.GREEN}Response:{Colors.RESET}")
    try:
        parsed = json.loads(body)
        print(json.dumps(parsed, indent=2, ensure_ascii=False))
    except json.JSONDecodeError:
        print(body[:3000])

    return body


def main():
    user_id = int(sys.argv[1]) if len(sys.argv) > 1 else 537528
    token = sys.argv[2] if len(sys.argv) > 2 else TOKEN

    if token == "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpc3MiOiJodHRwOi8vdGVhY2hlcnMubml0cm90eXBlLmNvbS9hcGl2MS90ZWFjaGVyL3NjaG9vbHMvMzczMDIwIiwiaWF0IjoxNzk0NDY0MjQyLCJleHAiOjE3OTQ1MDc2MTMsIm5iZiI6MTc5NDQ2NDQxMywianRpIjoiUTlXSGI5d1B6WnQ4QXo4USIsInN1YiI6IjY5MDM0MyIsInBydiI6IjNkOWVhMmFjZDRiMzQwZjY1ZDZhZGEyY2Y1NjVlNjRkNDg0NjI3NzAiLCJpZGVudGlmaWVyIjoidGVhY2hlcl9pZCIsImxvZ2luX3R5cGUiOiJnb29nbGUiLCJ0ZWFjaGVyX2lkIjo2OTAzNDMsImRpc3RyaWN0X2lkIjozNzE4MzksInNjaG9vbF9pZCI6MzczMDIwLCJyb2xlIjoiZGlzdHJpY3RfYWRtaW4iLCJ0aW1lem9uZSI6IkFtZXJpY2EvTmV3X1lvcmsiLCJzc29fdG9rZW4iOiJ5YTI5LmEwQWVoZlRPbjc0MGhnbVB4LVJIZ1NMM2g3X1dIRnhRU1pSVU95eFBPeXJJdHQteENrMElCclpBMk9WbGdodTVQZmUzQXcyMG15bHktX3BPN1BWUElEYVFmZ3I1TVRaQXhQZGktRnIwQlVXbUZ4RFlYaHl3U0dGckVHWGlUZzJITTlkbVlqU3FIb2VxQm1DcEhXTzFoNk00VnoybF9NMFN0UHo5NGRBSzY2UkRUMTA4cWFWY1cyVGpMTXp4ajI5QTJXT2hEMDNVOGFDZ1lLQWZvU0FRNFNGUUhHWDJNaTVzSEliUU9hRWxXdk5VZm5uT1NhQncwMjA2Iiwic3NvX3Rva2VuX2V4cGlyZSI6MTc5NDQ2Nzg0MCwicHJpbWFyeV9yb2xlIjoiZGlzdHJpY3RfYWRtaW4ifQ.nAaWEwVfmZovoQnkX3SHdhY0Tg8l4iUdljbHLEaj7b8":
        print(f"{Colors.YELLOW}⚠  Replace TOKEN with your actual bearer token.{Colors.RESET}")

    fetch_teacher_user(token, user_id)


if __name__ == "__main__":
    main()
