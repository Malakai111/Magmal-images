import requests
import json
import websocket
from websocket import create_connection, WebSocketTimeoutException
import time
import threading
import os
import sys
import ssl
import random
import string
import re
from bs4 import BeautifulSoup

# Get version hashes from bootstrap - CRITICAL for visibility
def getVersion():
    headers = {
        'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    }
    try:
        r = requests.get('https://www.nitrotype.com/garage', headers=headers, timeout=5).text.split('<script src="/index/')[1].split('/bootstrap.js"')[0].split('-')
        return r[0], int(r[1])
    except:
        return "0", 0  # Fallback

# HARDCODED ACCOUNTS - Added 2 more accounts
ACCOUNTS = [
    {"username": "frrace0", "password": "friendracebot", "type": "dq"},
    {"username": "frrace1", "password": "friendracebot", "type": "dq"},
    {"username": "frrace2", "password": "friendracebot", "type": "dq"},
    {"username": "frrace3", "password": "friendracebot", "type": "dq"},  # Will become racer if last
    {"username": "frrace4", "password": "friendracebot", "type": "dq"},  # Will become racer if last
    {"username": "frrace5", "password": "friendracebot", "type": "dq"}   # Will become racer if last
]
  
# TRACK INFO 
TRACK_LEADER = "tranq_"  # Target track leader
TRACK_LEADER_USER_ID = 24422673  #pbnl user ID: 31687503

# SETTINGS 
JOIN_DELAY = 1.0 
RETRY_DELAY = 3
RACER_RETRY_DELAY = 5
RUNNING = True 
USE_BOT_AS_LEADER = True  # Make one bot the track leader

# RACER BOT SETTINGS
RACER_STAY_BEHIND_PERCENT = 0.70
RACER_MIN_WPM = 25
RACER_MAX_WPM = 45 
RACER_ACCURACY = 0.88  

# Global variables
BOT_COUNT = 4  # Default to 4 bots
LOG_FILE = "nitrotype_bots_log.txt"
joined_bots = []  # Track which bots have joined
last_bot_lock = threading.Lock()  # Lock for thread safety
last_bot_assigned = False  # Track if last bot has been assigned

def get_bot_count_choice():
    """Ask user how many bots to use"""
    os.system('cls' if os.name == 'nt' else 'clear')
    
    print("╔══════════════════════════════════════════════════════════╗")
    print("║              NITROTYPE FILLER BOTS SETUP                ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()
    print(f"🎯 Target Track: {TRACK_LEADER}")
    print(f"🤖 Available Bots: {len(ACCOUNTS)} accounts")
    print()
    print("══════════════════════════════════════════════════════════")
    print("How many bots do you want to fill the track with?")
    print("══════════════════════════════════════════════════════════")
    print()
    print("1. 3 Bots (Fast fill, all DQ)")
    print("   • frrace0, frrace1, frrace2")
    print("   • All DQ immediately")
    print("   • Fast reconnection")
    print()
    print("2. 4 Bots (Last bot becomes racer)")
    print("   • First 3 bots: frrace0, frrace1, frrace2 (DQ)")
    print("   • Last bot: Random from frrace3, frrace4, frrace5")
    print("   • Last bot becomes typing bot that stays at 70%")
    print("   • If DQ bot joins last, it still becomes racer")
    print()
    print("══════════════════════════════════════════════════════════")
    
    while True:
        try:
            choice = input("\nSelect option (1 or 2): ").strip()
            if choice == "1":
                print("\n✅ Selected: 3 Bots (All DQ)")
                log_to_file(f"User selected: 3 Bots (All DQ)")
                return 3
            elif choice == "2":
                print("\n✅ Selected: 4 Bots (Last becomes racer)")
                log_to_file(f"User selected: 4 Bots (Last becomes racer)")
                return 4
            else:
                print("❌ Please enter 1 or 2")
        except KeyboardInterrupt:
            print("\n\n👋 Exiting...")
            log_to_file("Program exited by user")
            sys.exit(0)

def log_to_file(message):
    """Log messages to a text file"""
    try:
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] {message}\n"
        
        # Create log file if it doesn't exist
        if not os.path.exists(LOG_FILE):
            with open(LOG_FILE, 'w', encoding='utf-8') as f:
                f.write("=== NitroType Bots Log ===\n")
                f.write(f"Log started at: {timestamp}\n")
                f.write("=" * 50 + "\n")
        
        # Append to log file
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(log_entry)
            
        # Also print to console
        print(message)
        
    except Exception as e:
        print(f"Error logging to file: {e}")

def start_race_with_browser(username, password, track_name):
    """Use browser automation to create and start a race"""
    try:
        import asyncio
        from pyppeteer import launch
        
        async def _start():
            chrome_path = None
            chrome_paths = [
                os.path.join(os.environ.get('ProgramFiles', 'C:\\Program Files'), 'Google\\Chrome\\Application\\chrome.exe'),
                os.path.join(os.environ.get('ProgramFiles(x86)', 'C:\\Program Files (x86)'), 'Google\\Chrome\\Application\\chrome.exe'),
                os.path.expanduser('~\\AppData\\Local\\Google\\Chrome\\Application\\chrome.exe'),
            ]
            
            for path in chrome_paths:
                if os.path.exists(path):
                    chrome_path = path
                    break
            
            if not chrome_path:
                log_to_file("❌ Chrome not found for race start")
                return False
            
            browser = await launch({'executablePath': chrome_path, 'headless': False, 'handleSIGINT': False, 'handleSIGTERM': False, 'handleSIGHUP': False})
            page = await browser.newPage()
            
            try:
                log_to_file(f"🌐 Starting race with {username}...")
                
                # Login
                log_to_file(f"🔐 Logging in as {username}...")
                await page.goto('https://www.nitrotype.com/login')
                await page.waitForNavigation({'waitUntil': 'networkidle2'})
                
                username_input = await page.querySelector('input[type="text"]')
                password_input = await page.querySelector('input[type="password"]')
                
                if username_input and password_input:
                    await username_input.type(username)
                    await password_input.type(password)
                    
                    login_button = await page.querySelector('button[type="submit"]')
                    if login_button:
                        await login_button.click()
                        await page.waitForNavigation({'waitUntil': 'networkidle2'})
                        log_to_file(f"✅ Logged in as {username}")
                
                # Navigate to race page
                race_url = f'https://www.nitrotype.com/race/{track_name}'
                log_to_file(f"🚀 Navigating to race: {race_url}")
                await page.goto(race_url)
                await page.waitForTimeout(3000)
                
                # Wait for racers to join (up to 30 seconds)
                log_to_file(f"⏳ Waiting for racers to join...")
                racer_wait_time = 0
                max_wait = 30000  # 30 seconds
                
                while racer_wait_time < max_wait:
                    # Check if we have at least 3 other racers
                    racer_count = await page.evaluate('''
                        () => {
                            // Count racer elements
                            const lanes = document.querySelectorAll('.racev3-lane, .race-lane, .lane, [class*="lane"]');
                            const competitors = document.querySelectorAll('.racer, .competitor, [data-racer]');
                            const raceElements = document.querySelectorAll('[class*="race"][class*="lane"]');
                            
                            // Get the maximum count from different selectors
                            const count = Math.max(lanes.length, competitors.length, raceElements.length);
                            
                            // Log for debugging
                            console.log('Racer count:', {lanes: lanes.length, competitors: competitors.length, raceElements: raceElements.length, max: count});
                            
                            return count;
                        }
                    ''')
                    
                    log_to_file(f"[DEBUG] Current racer count: {racer_count}")
                    
                    # If we have enough racers, try to click start
                    if racer_count >= 3:
                        log_to_file(f"✅ {racer_count} racers detected! Looking for Start button...")
                        break
                    
                    await page.waitForTimeout(1000)
                    racer_wait_time += 1000
                
                # Now try to find and click the Start Race button
                log_to_file(f"🔍 Looking for Start Race button...")
                
                # Try to find the button
                start_button_found = await page.evaluate('''
                    () => {
                        // Try the exact selector from the HTML
                        let button = document.querySelector('button.racev3Pre-action.btn--primary');
                        
                        if (!button) {
                            // Try alternate selectors
                            button = document.querySelector('button.racev3Pre-action');
                        }
                        
                        if (!button) {
                            button = document.querySelector('button.btn--primary');
                        }
                        
                        if (!button) {
                            // Find button with "Start Race" text
                            const allButtons = document.querySelectorAll('button');
                            for (let b of allButtons) {
                                if (b.textContent.includes('Start')) {
                                    button = b;
                                    break;
                                }
                            }
                        }
                        
                        console.log('Button found:', button ? true : false);
                        if (button) {
                            console.log('Button HTML:', button.outerHTML.substring(0, 200));
                            return true;
                        }
                        return false;
                    }
                ''')
                
                if start_button_found:
                    log_to_file(f"✅ Start Race button found! Clicking...")
                    
                    # Click the button
                    await page.evaluate('''
                        () => {
                            let button = document.querySelector('button.racev3Pre-action.btn--primary');
                            if (!button) button = document.querySelector('button.racev3Pre-action');
                            if (!button) button = document.querySelector('button.btn--primary');
                            
                            if (!button) {
                                const allButtons = document.querySelectorAll('button');
                                for (let b of allButtons) {
                                    if (b.textContent.includes('Start')) {
                                        button = b;
                                        break;
                                    }
                                }
                            }
                            
                            if (button) {
                                button.click();
                                console.log('Button clicked!');
                                return true;
                            }
                            return false;
                        }
                    ''')
                    
                    log_to_file(f"🏁 START RACE button clicked!")
                    await page.waitForTimeout(3000)
                else:
                    log_to_file(f"⚠️  Could not find Start Race button")
                
                # Keep browser open for a bit
                await page.waitForTimeout(5000)
                await browser.close()
                return True
                
            except Exception as e:
                log_to_file(f"❌ Race start error: {str(e)}")
                await browser.close()
                return False
        
        asyncio.run(_start())
        
    except ImportError:
        log_to_file("⚠️  Pyppeteer not available for race start")
        return False

def nitroTypeLogin(username, password):
    """Login to NitroType and get token/cookies"""
    try:
        with requests.Session() as session:
            session.headers.update({
                'origin': 'https://www.nitrotype.com',
                'referer': 'https://www.nitrotype.com/login',
                'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'x-username': username,
            })
            
            session.get('https://nitrotype.com/login')
            
            login = session.post(
                'https://www.nitrotype.com/api/v2/auth/login/username',
                json={
                    'username': username,
                    'password': password,
                    'captchaToken': 'ignore',
                    'authCode': '',
                    'trustDevice': False,
                    'tz': 'America/Chicago',
                }
            )
            
            if login.status_code == 200 and login.json().get('status') == 'OK':
                results = login.json()['results']
                token = results['token']
                # Extract cookies from the session - these include auth cookies
                cookies = '; '.join([f'{c.name}={c.value}' for c in session.cookies])
                # Also capture response headers that might have Set-Cookie
                log_to_file(f"[DEBUG] Login response headers: {dict(login.headers).get('Set-Cookie', 'NO SET-COOKIE')[:100]}")
                user_id = results.get('userID')
                races_played = results.get('racesPlayed', 0)
                
                # Debug: Log what cookies we're extracting
                log_to_file(f"Successfully logged in: {username} (ID: {user_id})")
                log_to_file(f"[DEBUG] Cookies extracted: {cookies[:100] if cookies else 'NO COOKIES'}")
                
                return {
                    'token': token,
                    'cookies': cookies,
                    'user_id': user_id,
                    'username': username,
                    'racesPlayed': races_played
                }
            else:
                log_to_file(f"Failed to login {username}: Status {login.status_code}")
                return None
                
    except Exception as e:
        log_to_file(f"Error logging in {username}: {str(e)}")
        return None

def calculate_typing_time_per_letter(wpm, num_words):
    """Calculate time per letter based on WPM"""
    total_letters = num_words * 5 
    total_seconds = (60 / wpm) * num_words
    return total_seconds / total_letters

def startTyping(client, words, wpm, accuracy, stay_behind=False, leader_progress_callback=None):
    """Type the text with given WPM and accuracy"""
    target_accuracy = accuracy
    error_probability = 1 - target_accuracy
    c = 0
    e = 0
    word_s = words.replace(' ', ' \n').split('\n')
    
    for word_group in word_s:
        packet_count = 0
        packet = []
        for char in word_group:
            c += 1
            
            # Stay behind leader if specified
            if stay_behind and leader_progress_callback:
                leader_progress = leader_progress_callback()
                if leader_progress is not None:
                    our_progress = c / len(words.replace(' ', ''))
                    target_progress = leader_progress * RACER_STAY_BEHIND_PERCENT
                    if our_progress > target_progress:
                        time.sleep(random.uniform(0.1, 0.3))
            
            # Make occasional errors
            if random.random() < error_probability:
                wrong_char = random.choice([ch for ch in string.ascii_letters if ch != char])
                e += 1
                client.send('5' + json.dumps(
                    {"stream": "race", "msg": "update", "payload": {"e": e, "k": [[wrong_char, random.randint(1, 500), 1, None]]}},
                    separators=(',', ':')
                ))
            
            packet.append([char, random.randint(1, 500), None, None])
            
            # Typing delay
            time.sleep(calculate_typing_time_per_letter(wpm, len(words) / 5) * 1.2)
            
            # Send packet
            total_delay = sum(p[1] for p in packet if p[1])
            if total_delay >= 450 or len(packet) >= 5:
                client.send('5' + json.dumps(
                    {"stream": "race", "msg": "update", "payload": {"t": c, "k": packet}},
                    separators=(',', ':')
                ))
                packet_count += len(packet)
                packet = []
            elif packet_count + len(packet) == len(word_group):
                client.send('5' + json.dumps(
                    {"stream": "race", "msg": "update", "payload": {"t": c, "k": packet}},
                    separators=(',', ':')
                ))
                packet_count += len(packet)
                packet = []

def check_if_last_bot(username, total_bots):
    """Check if this bot is the last to join and should become racer"""
    global joined_bots, last_bot_assigned
    
    with last_bot_lock:
        # Add this bot to joined list
        if username not in joined_bots:
            joined_bots.append(username)
            log_to_file(f"Bot {username} joined. Total joined: {len(joined_bots)}/{total_bots}")
        
        # Check if this is the last bot and racer hasn't been assigned yet
        if len(joined_bots) == total_bots and not last_bot_assigned:
            last_bot_assigned = True
            log_to_file(f"🎯 {username} is the LAST bot and will become the RACER!")
            return True
    
    return False

def joinAndRace(login_data, track_leader, track_leader_user_id, bot_number, total_bots, bot_type="dq"):
    """Join a friend race - last bot becomes racer"""
    global RUNNING, last_bot_assigned
    
    username = login_data['username']
    
    while RUNNING:
        try:
            # Validate token exists
            if not login_data.get('token'):
                log_to_file(f"[Bot {bot_number}] ⚠️  Token missing, refreshing login...")
                return  # Will retry and re-login
            
            headers = {
                'Upgrade': 'websocket',
                'Origin': 'https://www.nitrotype.com',
                'Connection': 'Upgrade',
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
                'Sec-WebSocket-Version': '13',
                'Sec-WebSocket-Extensions': 'permessage-deflate; client_max_window_bits',
                'Cookie': login_data['cookies'],
                'Authorization': f'Bearer {login_data["token"]}',
            }
            
            ws_url = f'wss://realtime1ws.nitrotype.com/ws?token=' + login_data['token']
            log_to_file(f"[Bot {bot_number}] [DEBUG] WS Token present: {bool(login_data.get('token'))}")
            log_to_file(f"[Bot {bot_number}] [DEBUG] Cookies present: {bool(login_data.get('cookies'))}")
            
            client = create_connection(
                ws_url, 
                header=headers, 
                sslopt={"cert_reqs": ssl.CERT_REQUIRED, "ssl_version": ssl.PROTOCOL_TLSv1_2, 'check_host': True}
            )
            
            log_to_file(f"[Bot {bot_number}] ✅ {username} connected")
            
            # Brief delay to ensure connection is fully established
            time.sleep(0.5)
            
            # Send authentication message to establish user session BEFORE anything else
            auth_payload = {
                "stream": "user",
                "type": "authenticate",
                "payload": {
                    "token": login_data['token'],
                    "userID": login_data['user_id']
                }
            }
            client.send('5' + json.dumps(auth_payload, separators=(',', ':')))
            log_to_file(f"[Bot {bot_number}] 🔐 Sent authentication payload")
            time.sleep(0.2)
            
            # Send notification checkin FIRST (registers as real user)
            checkin_payload = {
                "stream": "notifications",
                "type": "checkin",
                "payload": {
                    "path": "/race",
                    "racesPlayed": login_data.get('racesPlayed', 0)
                }
            }
            client.send('5' + json.dumps(checkin_payload, separators=(',', ':')))
            log_to_file(f"[Bot {bot_number}] 📢 Sent checkin notification")
            
            time.sleep(0.2)
            
            # Get version hash for join
            VERSION_HASH, VERSION_INT = getVersion()
            
            # Send join message with correct payload format
            join_payload = {
                "stream": "race",
                "msg": "join",
                "payload": {
                    "update": "03417",
                    "cacheId": VERSION_HASH,
                    "cacheIdInteger": VERSION_INT,
                    "site": "nitrotype",
                    "trackLeader": track_leader,
                    "trackLeaderUserID": track_leader_user_id
                }
            }
            
            client.send('5' + json.dumps(join_payload, separators=(',', ':')))
            log_to_file(f"[Bot {bot_number}] 📤 Join payload sent for {track_leader}")
            
            # Check if this bot should become racer (last to join)
            should_be_racer = False
            if BOT_COUNT == 4:
                should_be_racer = check_if_last_bot(username, total_bots)
            
            # Store race info
            race_text = ""
            race_started = False
            leader_finished = False
            leader_progress = 0
            lesson_length = 0
            join_time = time.time()
            race_start_sent = False  # Track if we've sent start command
            
            def get_leader_progress():
                return leader_progress
            
            start_time = time.time()
            client.settimeout(1.0)
            
            # Stay in the race longer to prevent expiration - wait up to 10 minutes for race to start
            while time.time() - start_time < 600 and RUNNING:
                try:
                    msg = client.recv()
                    if msg:
                        # Handle PING messages
                        if msg == '1PING':
                            client.send('1PONG')
                            continue
                        
                        if msg.startswith('5'):
                            data = json.loads(msg[1:])
                            msg_type = data.get('msg', 'unknown')
                            stream = data.get('stream', 'unknown')
                            
                            # Log ALL server responses in full for debugging
                            log_to_file(f"[Bot {bot_number}] 📨 Full response: {json.dumps(data)[:200]}")
                            
                            # Handle wait for leader - race exists but hasn't started
                            if data.get('stream') == 'race' and data.get('msg') == 'wait for leader':
                                elapsed = int(time.time() - start_time)
                                log_to_file(f"[Bot {bot_number}] ⏳ Waiting for leader to start race... ({elapsed}s)")
                                continue
                            
                            if data.get('stream') == 'race' and data.get('msg') == 'status':
                                payload = data.get('payload', {})
                                
                                # Log race room details for debugging
                                if payload.get('room'):
                                    log_to_file(f"[Bot {bot_number}] 🏠 Race room: {payload.get('room')}")
                                if payload.get('players'):
                                    player_list = payload.get('players', [])
                                    player_count = len(player_list)
                                    player_names = [p.get('username', 'Unknown') for p in player_list[:3]]
                                    log_to_file(f"[Bot {bot_number}] 👥 Players: {player_count} - {player_names}")
                                
                                if payload.get('l'):
                                    race_text += payload['l']
                                    if not lesson_length:
                                        lesson_length = len(race_text.replace(' ', ''))
                                
                                if data.get('payload', {}).get('status') == 'racing':
                                    race_started = True
                                    log_to_file(f"[Bot {bot_number}] 🏁 Race started!")
                                    
                                    # Determine behavior based on bot type or if last bot
                                    if bot_type == "dq" and not should_be_racer:
                                        # Regular DQ bot
                                        time.sleep(random.uniform(2, 4))
                                        log_to_file(f"[Bot {bot_number}] ⚠️  {username} DQing after delay")
                                        client.close()
                                        time.sleep(RETRY_DELAY + random.uniform(0, 2))
                                        return
                                    
                                    else:
                                        # This is either a designated racer OR the last bot
                                        log_to_file(f"[Bot {bot_number}] 📝 {username} starting to type...")
                                        wpm = random.randint(RACER_MIN_WPM, RACER_MAX_WPM)
                                        log_to_file(f"[Bot {bot_number}] ⚡ Typing at {wpm} WPM")
                                        
                                        typing_thread = threading.Thread(
                                            target=startTyping,
                                            args=(client, race_text, wpm, RACER_ACCURACY, True, get_leader_progress),
                                            daemon=True
                                        )
                                        typing_thread.start()
                            
                            elif data.get('stream') == 'race' and data.get('msg') == 'update':
                                payload = data.get('payload', {})
                                
                                if payload.get('userID') == track_leader_user_id:
                                    if 't' in payload:
                                        leader_progress = payload['t'] / lesson_length if lesson_length > 0 else 0
                                    
                                    if payload.get('completeStamp'):
                                        leader_finished = True
                                        log_to_file(f"[Bot {bot_number}] 🎯 Leader finished!")
                                
                                if payload.get('userID') == login_data['user_id']:
                                    if leader_finished:
                                        # Wait longer before DQing
                                        time.sleep(random.uniform(2, 3))
                                        log_to_file(f"[Bot {bot_number}] ⚠️  {username} DQing after leader finished")
                                        client.close()
                                        time.sleep(RACER_RETRY_DELAY + random.uniform(0, 3))
                                        return
                            
                            # IMPORTANT: Log any unhandled message types to catch "Unable to Join Race"
                            else:
                                log_to_file(f"[Bot {bot_number}] ⚠️  UNHANDLED SERVER MESSAGE: stream='{data.get('stream')}' msg='{data.get('msg')}' payload={json.dumps(data.get('payload', {}))[:150]}")
                        else:
                            # Non-prefixed message
                            log_to_file(f"[Bot {bot_number}] 📨 Received non-JSON message: {msg[:50]}")
                
                except WebSocketTimeoutException:
                    # If we've been in the race for a while without activity, stay connected
                    if time.time() - join_time > 45:
                        log_to_file(f"[Bot {bot_number}] ⏱️  {username} stayed long enough, reconnecting")
                        client.close()
                        time.sleep(RETRY_DELAY)
                        return
                    continue
                except:
                    break
            
            # If we exit the loop naturally (timeout), reconnect
            client.close()
            log_to_file(f"[Bot {bot_number}] 🔄 {username} reconnecting after timeout")
            time.sleep(RETRY_DELAY)
                
        except Exception as e:
            error_msg = str(e)
            log_to_file(f"[Bot {bot_number}] ❌ Connection error: {error_msg}")
            
            # If token/auth error, force re-login
            if '400' in error_msg or 'Handshake' in error_msg or 'token' in error_msg.lower():
                log_to_file(f"[Bot {bot_number}] 🔐 Re-authenticating due to connection failure...")
                time.sleep(2)
            else:
                time.sleep(RETRY_DELAY)

def startBot(login_data, bot_number, total_bots, bot_type="dq"):
    """Start a bot"""
    global RUNNING
    
    # Add random initial delay to vary which bot joins last
    initial_delay = random.uniform(1, 5)  # Increased range for more variation
    time.sleep(initial_delay)
    
    username = login_data['username']
    password_stored = login_data.get('_password', '')
    connection_attempt = 0
    
    while RUNNING:
        try:
            connection_attempt += 1
            
            # Re-authenticate every 5 connection attempts to refresh token
            if connection_attempt > 5:
                log_to_file(f"[Bot {bot_number}] 🔄 Refreshing authentication...")
                fresh_login = nitroTypeLogin(username, password_stored)
                if fresh_login:
                    login_data.update(fresh_login)
                    connection_attempt = 0
                else:
                    log_to_file(f"[Bot {bot_number}] ❌ Re-authentication failed")
                    time.sleep(RETRY_DELAY)
                    continue
            
            joinAndRace(login_data, TRACK_LEADER, TRACK_LEADER_USER_ID, bot_number, total_bots, bot_type)
        except Exception as e:
            log_to_file(f"[Bot {bot_number}] ❌ Bot error: {e}")
            time.sleep(RETRY_DELAY)

def controlPanel():
    """Simple control panel"""
    global RUNNING, BOT_COUNT
    
    while True:
        try:
            time.sleep(2)
            # Simple keep-alive
        except KeyboardInterrupt:
            RUNNING = False
            log_to_file("\n\n🛑 Stopping all bots...")
            time.sleep(2)
            sys.exit(0)

def main():
    """Main function"""
    global RUNNING, BOT_COUNT, joined_bots, last_bot_assigned
    
    # Reset global variables
    joined_bots = []
    last_bot_assigned = False
    
    # Get user choice for bot count
    BOT_COUNT = get_bot_count_choice()
    
    # Filter accounts based on choice
    if BOT_COUNT == 3:
        # Use only first 3 accounts (all DQ)
        accounts_to_use = ACCOUNTS[:3]
        bot_description = "3 DQ Bots"
    else:
        # Use 4 accounts: first 3 DQ + frrace4
        accounts_to_use = [ACCOUNTS[0], ACCOUNTS[1], ACCOUNTS[2], ACCOUNTS[3]]  # frrace0, frrace1, frrace2, frrace4
        bot_description = f"3 DQ Bots + frrace4"
    
    os.system('cls' if os.name == 'nt' else 'clear')
    
    print("╔══════════════════════════════════════════════════════════╗")
    print("║              NITROTYPE FILLER BOTS                       ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()
    print(f"🎯 Target Track: {TRACK_LEADER}")
    print(f"🤖 Bot Configuration: {bot_description}")
    print(f"📝 Logging to: {LOG_FILE}")
    print()
    print("══════════════════════════════════════════════════════════")
    print("Accounts to be used:")
    print("══════════════════════════════════════════════════════════")
    
    for i, acc in enumerate(accounts_to_use, 1):
        if BOT_COUNT == 4 and i == 4:
            print(f"  {i}. {acc['username']} - 🏎️  WILL BECOME RACER IF LAST")
        else:
            print(f"  {i}. {acc['username']} - ⚠️  DQ BOT")
    
    print()
    print("══════════════════════════════════════════════════════════")
    print("🔐 Logging in accounts...")
    print("══════════════════════════════════════════════════════════")
    
    # Login to selected accounts
    login_datas = []
    for i, acc in enumerate(accounts_to_use, 1):
        print(f"\n[{i}/{len(accounts_to_use)}] Logging in {acc['username']}...")
        login_data = nitroTypeLogin(acc['username'], acc['password'])
        if login_data:
            login_data['type'] = acc['type']
            login_data['_password'] = acc['password']  # Store for re-authentication
            login_datas.append(login_data)
            print(f"✅ {acc['username']} logged in")
        else:
            print(f"❌ Failed to login {acc['username']}")
    
    if not login_datas:
        print("\n❌ No accounts could log in!")
        input("\nPress Enter to exit...")
        return
    
    print(f"\n✅ {len(login_datas)} accounts ready!")
    
    # If using bot as leader, start race with first bot (frrace0)
    if USE_BOT_AS_LEADER and TRACK_LEADER != "frrace0" and login_datas:
        leader_account = ACCOUNTS[0]  # frrace0
        leader_data = login_datas[0]
        
        # Set the leader user ID from login data
        global TRACK_LEADER_USER_ID
        TRACK_LEADER_USER_ID = leader_data.get('user_id')
        
        print(f"\n🏁 Starting browser to launch race with {leader_account['username']}...")
        print("   (Browser will start race automatically)")
        
        # Start race in separate thread
        race_thread = threading.Thread(
            target=start_race_with_browser,
            args=(leader_account['username'], leader_account['password'], TRACK_LEADER),
            daemon=True
        )
        race_thread.start()
        
        # Give it time to load
        time.sleep(3)
    
    # Start control panel in separate thread
    control_thread = threading.Thread(target=controlPanel, daemon=True)
    control_thread.start()
    
    # Start all bots
    print("\n" + "="*50)
    print("🤖 Starting bots...")
    print("="*50)
    
    bot_threads = []
    for i, login_data in enumerate(login_datas, 1):
        bot_type = login_data.get('type', 'dq')
        t = threading.Thread(
            target=startBot,
            args=(login_data, i, len(login_datas), bot_type),
            daemon=True
        )
        bot_threads.append(t)
        t.start()
        # Random delay between starting bots to increase chance of variation
        time.sleep(JOIN_DELAY + random.uniform(0, 2))
    
    print(f"\n✅ All {len(bot_threads)} bots started!")
    print()
    
    # Show behavior based on selection
    if BOT_COUNT == 3:
        print("📊 3-Bot Behavior:")
        print("   • All 3 bots: Join and DQ after 2-4 seconds")
        print("   • All bots: Reconnect every 3-5 seconds")
        print("   • Fast track filling, no typing bots")
    else:
        print("📊 4-Bot Behavior (NEW SYSTEM):")
        print("   • First 3 bots: frrace0, frrace1, frrace2 (DQ)")
        print(f"   • Fourth bot: {accounts_to_use[3]['username']}")
        print("   • WHICHEVER BOT JOINS LAST becomes the typing racer")
        print("   • Racer bot: Types at 25-45 WPM, stays at 70%")
        print("   • Racer bot: DQs when you finish")
        print("   • DQ bots: Reconnect every 3-5 seconds")
    
    print()
    print("💡 Bots will stay 45+ seconds to prevent race expiration")
    print("💡 Last bot to join becomes racer (random due to network delays)")
    print("💡 Press Ctrl+C to stop all bots")
    print(f"💡 All logs saved to: {LOG_FILE}")
    print("\n" + "="*50)
    
    # Keep main thread alive
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        RUNNING = False
        print("\n\n🛑 Stopping all bots...")
        time.sleep(2)
        print("👋 Done!")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 Program stopped by user.")
        sys.exit(0)