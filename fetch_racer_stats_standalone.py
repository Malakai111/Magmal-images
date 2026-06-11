import os
import json
import re
import random
import asyncio
from bs4 import BeautifulSoup
try:
    from playwright.async_api import async_playwright
except ImportError:
    async_playwright = None

def fetch_racer_info_curl(username):
    url = f"https://www.nitrotype.com/racer/{username}"
    curl_command = (
        f'curl -s "{url}" '
        f'-H "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/112.0.5615.138 Safari/537.36" '
        f'-H "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8"'
    )
    try:
        response = os.popen(curl_command).read()
        if not response:
            return {"error": f"Empty response from curl for {username}"}
        soup = BeautifulSoup(response, 'html.parser')
        for script in soup.find_all('script'):
            if script.string and 'RACER_INFO' in script.string:
                racer_info_str = re.findall(r'{".+}', script.string)
                if racer_info_str:
                    racer_info = json.loads(racer_info_str[0])
                    racer_info["fetch_method"] = "curl"
                    return racer_info
        return {"error": f"RACER_INFO not found for {username} in curl response"}
    except Exception as e:
        return {"error": f"Curl error for {username}: {type(e).__name__}: {str(e)}"}

async def fetch_racer_info_playwright(username):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox"
            ]
        )
        context = await browser.new_context(
            viewport={"width": random.randint(1024, 1920), "height": random.randint(768, 1080)},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/112.0.5615.138 Safari/537.36"
        )
        page = await context.new_page()
        try:
            await page.goto(f'https://www.nitrotype.com/racer/{username}')
            await asyncio.sleep(random.uniform(2, 4))
            await page.wait_for_load_state('networkidle')
            page_content = await page.content()
            soup = BeautifulSoup(page_content, 'html.parser')
            for script in soup.find_all('script'):
                if script.string and 'RACER_INFO' in script.string:
                    racer_info_str = re.findall(r'{".+}', script.string)
                    if racer_info_str:
                        racer_info = json.loads(racer_info_str[0])
                        racer_info["fetch_method"] = "playwright"
                        return racer_info
            return {"error": f"RACER_INFO not found for {username} in Playwright response"}
        except Exception as e:
            return {"error": f"Playwright error for {username}: {type(e).__name__}: {str(e)}"}
        finally:
            await browser.close()



async def fetch_racer_info(username):
    curl_result = fetch_racer_info_curl(username)
    if "error" not in curl_result:
        return curl_result
    if async_playwright is not None:
        return await fetch_racer_info_playwright(username)
    else:
        return {"error": "Playwright not installed and curl failed."}

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        username = sys.argv[1]
    else:
        username = input("Enter Nitro Type username: ")
    try:
        result = asyncio.run(fetch_racer_info(username))
    except Exception as e:
        result = {"error": str(e)}
    print(json.dumps(result, ensure_ascii=False))
