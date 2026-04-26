from flask import redirect, request, session, url_for
import requests
import os
from backend.config import SECRET_KEY
from discord_config import DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET, DISCORD_REDIRECT_URI, DISCORD_API_BASE, DISCORD_SCOPE

def discord_login():
    discord_auth_url = (
        f"{DISCORD_API_BASE}/oauth2/authorize?client_id={DISCORD_CLIENT_ID}"
        f"&redirect_uri={DISCORD_REDIRECT_URI}"
        f"&response_type=code&scope={DISCORD_SCOPE.replace(' ', '%20')}"
    )
    return redirect(discord_auth_url)

def discord_callback():
    code = request.args.get('code')
    if not code:
        return "No code provided", 400
    data = {
        'client_id': DISCORD_CLIENT_ID,
        'client_secret': DISCORD_CLIENT_SECRET,
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': DISCORD_REDIRECT_URI,
        'scope': DISCORD_SCOPE
    }
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    token_url = f"{DISCORD_API_BASE}/oauth2/token"
    r = requests.post(token_url, data=data, headers=headers)
    if r.status_code != 200:
        return f"Failed to get token: {r.text}", 400
    tokens = r.json()
    access_token = tokens['access_token']
    user_url = f"{DISCORD_API_BASE}/users/@me"
    user_resp = requests.get(user_url, headers={"Authorization": f"Bearer {access_token}"})
    if user_resp.status_code != 200:
        return f"Failed to fetch user: {user_resp.text}", 400
    user = user_resp.json()
    session['discord_user'] = user
    return redirect(url_for('landing_page'))
