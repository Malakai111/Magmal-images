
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

# This file is now Flask-compatible and can be imported directly.

def fetch_racer_info_curl(username):
    """Fetch racer info using curl with headers."""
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
                    result = process_racer_info(racer_info)
                    result["fetch_method"] = "curl"
                    return result
        return {"error": f"RACER_INFO not found for {username} in curl response"}
    
    except Exception as e:
        return {"error": f"Curl error for {username}: {type(e).__name__}: {str(e)}"}

async def fetch_racer_info_playwright(username):
    """Fetch racer info using Playwright as a fallback."""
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
                        result = process_racer_info(racer_info)
                        result["fetch_method"] = "playwright"
                        return result
            return {"error": f"RACER_INFO not found for {username} in Playwright response"}

        except Exception as e:
            return {"error": f"Playwright error for {username}: {type(e).__name__}: {str(e)}"}
        
        finally:
            await browser.close()

def process_racer_info(racer_info):
    """Process racer info into the expected format."""
    cars_owned = sum(1 for car in racer_info.get("cars", []) if car[1] == "owned")
    owned_cars = [car for car in racer_info.get("cars", []) if car[1] == "owned"]
    car_ids = [car[0] for car in racer_info.get("cars", [])]
    owned_car_ids = [car[0] for car in owned_cars]
    owned_car_images = [f"/static/images/cars/{car_id}.png" for car_id in owned_car_ids]

    loot = [
        {
            "lootID": item.get("lootID"),
            "type": item.get("type"),
            "name": item.get("name"),
            "rarity": item.get("options", {}).get("rarity"),
            "equipped": item.get("equipped", 0),
            "image_url": f"https://www.nitrotype.com{item.get('options', {}).get('src', '')}",
            "createdStamp": item.get("createdStamp")
        }
        for item in racer_info.get("loot", [])
    ]

    return {
        "username": racer_info.get("username", "N/A"),
        "userID": racer_info.get("userID", "N/A"),
        "racesPlayed": racer_info.get("racesPlayed", "N/A"),
        "displayName": racer_info.get("displayName", "N/A"),
        "title": racer_info.get("title", "N/A"),
        "membership": racer_info.get("membership", "Basic"),
        "level": racer_info.get("level", "N/A"),
        "experience": racer_info.get("experience", "N/A"),
        "nitros": racer_info.get("nitros", "N/A"),
        "longestSession": racer_info.get("longestSession", "N/A"),
        "avgSpeed": racer_info.get("avgSpeed", "N/A"),
        "highestSpeed": racer_info.get("highestSpeed", "N/A"),
        "leagueTier": racer_info.get("leagueTier", "N/A"),
        "profileViews": racer_info.get("profileViews", "N/A"),
        "nitrosUsed": racer_info.get("nitrosUsed", "N/A"),
        "allowFriendRequests": bool(racer_info.get("allowFriendRequests", 0)),
        "lookingForTeam": bool(racer_info.get("lookingForTeam", 0)),
        "tag": racer_info.get("tag", "N/A"),
        "tagColor": racer_info.get("tagColor", "N/A"),
        "teamID": racer_info.get("teamID", "N/A"),
        "carID": racer_info.get("carID", "N/A"),
        "totalCars": racer_info.get("totalCars", "N/A"),
        "carHueAngle": racer_info.get("carHueAngle", "N/A"), 
        "createdStamp": racer_info.get("createdStamp", "N/A"),
        "carsOwned": cars_owned,
        "carIDs": car_ids,
        "OwnedCars": owned_cars,
        "ownedCarIDs": owned_car_ids,
        "ownedCarImages": owned_car_images,
        "loot": loot,
    }        
 
async def fetch_racer_info(username):
    """Main function: try curl first, fall back to Playwright if it fails."""
 
    curl_result = fetch_racer_info_curl(username)
    if "error" not in curl_result:  
        return curl_result
    if async_playwright is not None:
        return await fetch_racer_info_playwright(username) 
    else:
        return {"error": "Playwright not installed and curl failed."} 