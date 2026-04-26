# Discord OAuth2 credentials (replace with your own)
'''Magmal Discord Bot Configuration
====================================

DISCORD_CLIENT_ID = "1162868251081060422"
DISCORD_CLIENT_SECRET = "mVgYXQ1qZ9HIIMJ3JdL4pY4eSvtnz3lr"
DISCORD_REDIRECT_URI = "http://localhost:8000/discord/callback"
DISCORD_BOT_TOKEN = "MTE0OTA2NTIzNDg3OTg5MzUwNA.G4H_yU.cTPTPWssacCTGwvrKz0VrC4fR2yvJl0RuAhkZY"
DISCORD_API_BASE = "https://discord.com/api"
DISCORD_SCOPE = "identify guilds"

====================================
'''

import os

DISCORD_CLIENT_ID = "1149065234879893504"
DISCORD_CLIENT_SECRET = "nocM2YbH0v49AG02rzSfsTNkft-ZR6Wc"
DISCORD_REDIRECT_URI = os.environ.get(
	"DISCORD_REDIRECT_URI",
	"https://magmal-leaderboards.onrender.com/discord/callback"
)
DISCORD_BOT_TOKEN = "MTE0OTA2NTIzNDg3OTg5MzUwNA.G4H_yU.cTPTPWssacCTGwvrKz0VrC4fR2yvJl0RuAhkZY"
DISCORD_API_BASE = "https://discord.com/api"
DISCORD_SCOPE = "identify guilds"

 