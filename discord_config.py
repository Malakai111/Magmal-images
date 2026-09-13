import os

DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "1149065234879893504")
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "nocM2YbH0v49AG02rzSfsTNkft-ZR6Wc")
DISCORD_REDIRECT_URI = os.getenv(
    "DISCORD_REDIRECT_URI",
    "https://magmal-website.onrender.com/discord/callback"
)
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "MTE0OTA2NTIzNDg3OTg5MzUwNA.G4H_yU.cTPTPWssacCTGwvrKz0VrC4fR2yvJl0RuAhkZY")
DISCORD_API_BASE = "https://discord.com/api"
DISCORD_SCOPE = "identify guilds"