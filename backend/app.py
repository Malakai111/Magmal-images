# Place this after app is define

from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash

# Discord OAuth helpers
from backend.discord_oauth import discord_login, discord_callback
import logging
import json
import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from dateutil.relativedelta import relativedelta
import os
import sys
import threading
import time
# Add the parent directory to path for absolute imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Use absolute imports
from backend.config import *
from backend.period_utils import enumerate_daily_periods, enumerate_weekly_periods, enumerate_monthly_periods, get_period_duration
from backend.team_tracker import TeamTracker, start_tracker_thread
from backend.competition_backend import (
    create_competition as db_create_competition,
    get_competition as db_get_competition,
    get_active_competitions as db_get_active_competitions,
    get_scheduled_competitions as db_get_scheduled_competitions,
    get_completed_competitions as db_get_completed_competitions,
    delete_competition as db_delete_competition,
    get_competition_summary as db_get_competition_summary,
    find_comps_by_author,
    get_leaderboard,
    format_duration, 
    get_time_remaining,
    background_updater,
    start_live_updater,
    get_all_competitions,
    get_all_users_with_roles,
    get_user_role,
    update_user_role,
    is_admin,
    is_staff,
    add_bot_user,      # Add this
    remove_bot_user,   # Add this
    get_all_bots       # Add this
)

from backend.competition_helpers import get_competition_view_data
from backend.utils import fetch_team_data_from_api
from backend.hall_of_fame_fetcher import (
    add_hall_of_fame_extra_user,
    fetch_and_add_many_users,
    fetch_and_add_single_user,
    load_hall_of_fame_cache,
    load_hall_of_fame_extra_users,
    refresh_hall_of_fame_cache,
    sort_hall_of_fame_racers,
)

# Register blueprints
from backend.admin_panel import admin_bp


# Initialize Flask app
app = Flask(__name__, template_folder='templates', static_folder='../static')
app.secret_key = SECRET_KEY
app.register_blueprint(admin_bp)


# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, 'team_tracker.log')),
        logging.StreamHandler()
    ]
)

# Initialize tracker
tracker = TeamTracker()

# Hall of Fame refresh status tracking
hall_of_fame_refresh_status = {
    'in_progress': False,
    'started_at': None,
    'completed_at': None,
    'total_racers': 0,
    'failed_racers': 0,
    'error': None,
    'message': ''
}

# ==================== TEMPLATE FILTERS ====================

@app.template_filter('timestamp')
def timestamp_filter(timestamp):
    """Convert timestamp to readable date"""
    from datetime import datetime
    if not timestamp:
        return 'N/A'
    try:
        return datetime.fromtimestamp(float(timestamp)).strftime('%b %d, %Y')
    except (ValueError, TypeError):
        return str(timestamp)
    
@app.route('/api/admin/bots', methods=['GET'])
def api_get_bots():
    """Get all bot accounts"""
    if 'discord_user' not in session:
        return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401
    
    discord_user = session['discord_user']
    username = discord_user.get('username', '').lower()
    
    # Only admin can view bots
    if not is_admin(username):
        return jsonify({'status': 'ERROR', 'error': 'Unauthorized'}), 403
    
    bots = get_all_bots()
    return jsonify({'status': 'OK', 'bots': bots})


@app.route('/api/admin/bots', methods=['POST'])
def api_add_bot():
    """Add a bot account"""
    if 'discord_user' not in session:
        return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401
    
    discord_user = session['discord_user']
    username = discord_user.get('username', '').lower()
    
    # Only admin can add bots
    if not is_admin(username):
        return jsonify({'status': 'ERROR', 'error': 'Unauthorized'}), 403
    
    data = request.json
    bot_username = data.get('username')
    
    if not bot_username:
        return jsonify({'status': 'ERROR', 'error': 'Username is required'}), 400
    
    success, message = add_bot_user(bot_username, added_by=discord_user.get('username'))
    
    if success:
        return jsonify({'status': 'OK', 'message': message})
    else:
        return jsonify({'status': 'ERROR', 'error': message}), 400


@app.route('/api/admin/bots/<username>', methods=['DELETE'])
def api_remove_bot(username):
    """Remove a bot account"""
    if 'discord_user' not in session:
        return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401
    
    discord_user = session['discord_user']
    admin_username = discord_user.get('username', '').lower()
    
    # Only admin can remove bots
    if not is_admin(admin_username):
        return jsonify({'status': 'ERROR', 'error': 'Unauthorized'}), 403
    
    success, message = remove_bot_user(username)
    
    if success:
        return jsonify({'status': 'OK', 'message': message})
    else:
        return jsonify({'status': 'ERROR', 'error': message}), 404
    
@app.route('/debug/session')
def debug_session():
    """Debug endpoint to check session data"""
    if 'discord_user' not in session:
        return jsonify({"error": "Not logged in"}), 401
    
    discord_user = session['discord_user']
    
    return jsonify({
        "discord_user": {
            "username": discord_user.get('username'),
            "global_name": discord_user.get('global_name'),
            "id": discord_user.get('id'),
            "avatar": discord_user.get('avatar'),
            "all_keys": list(discord_user.keys())  # Show all available keys
        },
        "is_admin": is_admin(discord_user.get('username', '')),
        "full_user": discord_user  # Show everything in the session
    })

import math
# --- GLOBAL LEADERBOARD API ENDPOINTS ---
@app.route('/api/global/teams')
def api_global_teams():
    """Return leaderboard data for all tracked teams."""
    tracked_teams_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'tracked_teams.json')
    try:
        with open(tracked_teams_path, 'r', encoding='utf-8') as f:
            tracked_teams = json.load(f)
    except Exception:
        tracked_teams = []
    from backend.utils import fetch_team_data_from_api
    teams = []
    for idx, tag in enumerate(tracked_teams):
        team_data = fetch_team_data_from_api(tag)
        if not team_data or 'results' not in team_data:
            continue
        info = team_data['results'].get('info', {})
        members = team_data['results'].get('members', [])
        avg_wpm = 0
        peak_wpm = 0
        total_races = 0
        points = 0
        if members:
            avg_wpm = sum(float(m.get('wpm', 0)) for m in members) / len(members)
            peak_wpm = max(float(m.get('wpm', 0)) for m in members)
            total_races = sum(int(m.get('races', 0)) for m in members)
            points = sum(float(m.get('points', 0)) for m in members)
        teams.append({
            'rank': idx + 1,
            'tag': tag,
            'name': info.get('name', tag),
            'logo': info.get('logo', ''),
            'tagColor': info.get('tagColor', 'ffffff'),
            'member_count': len(members),
            'avg_wpm': avg_wpm,
            'peak_wpm': peak_wpm,
            'total_races': total_races,
            'points': points,
            'enrollment': info.get('enrollment', 'open'),
            'trendUp': True,  # Placeholder
            'trend': '0%',
            'carID': info.get('carID', None)  # Add carID for team
        })
    # Sort by points descending
    teams.sort(key=lambda t: t['points'], reverse=True)
    # Pagination
    page = int(request.args.get('page', 1))
    limit = int(request.args.get('limit', 20))
    start = (page - 1) * limit
    end = start + limit
    paged = teams[start:end]
    return jsonify({
        'status': 'OK',
        'teams': paged,
        'hasMore': end < len(teams)
    })

@app.route('/api/global/racers')
def api_global_racers():
    """Return leaderboard data for all racers across tracked teams."""
    tracked_teams_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'tracked_teams.json')
    try:
        with open(tracked_teams_path, 'r', encoding='utf-8') as f:
            tracked_teams = json.load(f)
    except Exception:
        tracked_teams = []
    from backend.utils import fetch_team_data_from_api
    racers = []
    unique_teams = set()
    for tag in tracked_teams:
        team_data = fetch_team_data_from_api(tag)
        if not team_data or 'results' not in team_data:
            continue
        info = team_data['results'].get('info', {})
        team_color = info.get('tagColor', 'ffffff')
        members = team_data['results'].get('members', [])
        for m in members:
            racers.append({
                'displayName': m.get('displayName', m.get('username', 'Unknown')),
                'username': m.get('username', 'Unknown'),
                'team_tag': tag,
                'team_color': team_color,
                'wpm': float(m.get('wpm', 0)),
                'accuracy': float(m.get('accuracy', 100)),
                'races': int(m.get('races', 0)),
                'points': float(m.get('points', 0)),
                'level': m.get('level', 1),
                'membership': m.get('membership', 'basic'),
                'title': m.get('title', ''),
                'activity': m.get('activity', []),
                'carID': m.get('carID', None),  # Add carID for racer
                'carHueAngle': m.get('carHueAngle', 0)  # Add carHueAngle for racer
            }) 
            unique_teams.add(tag) 
    # Sort by points descending
    racers.sort(key=lambda r: r['points'], reverse=True)
    # Pagination
    page = int(request.args.get('page', 1))
    limit = int(request.args.get('limit', 20))
    start = (page - 1) * limit 
    end = start + limit 
    paged = racers[start:end]
    return jsonify({
        'status': 'OK', 
        'racers': paged,
        'uniqueTeams': sorted(list(unique_teams)),
        'hasMore': end < len(racers)
    })

# ==================== API ROUTE - GLOBAL STATS FOR LEADERBOARD ====================



@app.route('/api/global/stats')
def api_global_stats():
    """Return total tracked teams and racers for global leaderboard."""
    tracked_teams_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'tracked_teams.json')
    try: 
        with open(tracked_teams_path, 'r', encoding='utf-8') as f:
            tracked_teams = json.load(f)
    except Exception:
        tracked_teams = []
    total_teams = len(tracked_teams)
    total_racers = 0
    from backend.utils import fetch_team_data_from_api
    for tag in tracked_teams:
        team_data = fetch_team_data_from_api(tag)
        if team_data and 'results' in team_data and 'members' in team_data['results']:
            total_racers += len(team_data['results']['members'])
    return jsonify({
        "totalTeams": total_teams,
        "totalRacers": total_racers
    })

@app.template_filter('datetime')
def datetime_filter(timestamp):
    """Convert timestamp to full datetime"""
    from datetime import datetime
    if not timestamp:
        return 'N/A'
    try:
        if isinstance(timestamp, (int, float)):
            dt = datetime.fromtimestamp(timestamp)
        elif isinstance(timestamp, str):
            try:
                dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            except Exception:
                dt = datetime.fromtimestamp(float(timestamp))
        else:
            return str(timestamp)
        return dt.strftime('%b %d, %Y at %I:%M %p')
    except Exception:
        return str(timestamp)


@app.template_filter('format_duration')
def format_duration_filter(seconds):
    """Format seconds into readable duration"""
    return format_duration(seconds)


@app.template_filter('time_remaining')
def time_remaining_filter(timestamp):
    """Get time remaining until timestamp"""
    return get_time_remaining(timestamp)


# ==================== PAGE ROUTES ====================

@app.route('/')
def landing_page():
    return render_template('index.html')

# ==================== NEWS API ====================

@app.route('/api/news/latest', methods=['GET'])
def api_news_latest():
    """Return the latest news item for the news ticker."""
    # Example: You can replace this with a database or file read
    # For now, return a static news item
    news = {
        "id": 1,
        "message": "Welcome to Magmal! Check out the new competitions and features.",
        "is_urgent": False,
        "timestamp": int(time.time())
    }
    return jsonify(news)

@app.route('/discord/login')
def discord_login_route():
    return discord_login()


@app.route('/discord/callback')
def discord_callback_route():
    return discord_callback()


@app.route('/profile')
def profile():
    """User profile page with database-backed caching"""
    if 'discord_user' not in session:
        return render_template('profile.html')
    
    discord_user = session['discord_user']
    discord_id = str(discord_user['id'])
    
    # Import profile database functions
    from backend.profile_db import get_user_profile, create_or_update_profile, get_cached_nt_data, is_nt_data_stale
    from backend.nt_user_lookup import get_nitrotype_username
    
    # Create or update profile in database
    profile = create_or_update_profile(
        discord_id=discord_id,
        discord_username=discord_user.get('username'),
        discord_avatar=discord_user.get('avatar')
    )
    
    # Check for NT username
    nt_username = get_nitrotype_username(discord_id)
    
    # Try to get cached NT data
    racer_stats = get_cached_nt_data(discord_id)
    
    # If no cached data or stale, fetch now (but don't wait for slow fetches)
    if not racer_stats and nt_username:
        # Fetch in the background instead of waiting
        import threading
        from backend.nt_fetcher import fetch_nt_data_for_user
        threading.Thread(
            target=fetch_nt_data_for_user,
            args=(nt_username, discord_id),
            daemon=True
        ).start()
        
        # Show a loading indicator or show placeholder
        racer_stats = {'loading': True}
    
    # Build user_data dictionary
    user_data = {'nt_username': nt_username}
    
    if racer_stats and not racer_stats.get('loading'):
        user_data['racer_stats'] = racer_stats
        
        if 'carID' in racer_stats and racer_stats['carID'] != "N/A":
            user_data['current_car_id'] = racer_stats['carID']
        
        owned_car_images = racer_stats.get('ownedCarImages', [])
        owned_car_ids = racer_stats.get('ownedCarIDs', [])
        owned_cars = list(zip(owned_car_images, owned_car_ids))
        user_data['owned_cars'] = owned_cars
        
        created_stamp = racer_stats.get('createdStamp')
        if created_stamp and created_stamp != 'N/A':
            try:
                join_date = datetime.fromtimestamp(int(created_stamp)).strftime('%B %d, %Y')
                user_data['join_date'] = join_date
            except Exception:
                user_data['join_date'] = None
    elif racer_stats and racer_stats.get('loading'):
        user_data['racer_stats'] = {'loading': True}
        user_data['loading'] = True
    
    # Load car data
    cars_data = []
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'nitrotype_data.json'), encoding='utf-8') as f:
            cars_data = json.load(f).get('CARS', [])
    except Exception:
        pass
    
    # Check if developer
    is_developer = False
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'developers.json'), encoding='utf-8') as f:
            devs = json.load(f).get('developers', [])
            if discord_user.get('username') in devs:
                is_developer = True
    except Exception:
        pass
    
    return render_template('profile.html', 
                           user_data=user_data, 
                           cars_data=cars_data, 
                           owned_cars=user_data.get('owned_cars', []), 
                           is_developer=is_developer,
                           discord_id=discord_id)



# Add these routes to your app.py

@app.route('/api/profile/customization', methods=['GET'])
def get_profile_customization():
    """Get user profile customization from database"""
    if 'discord_user' not in session:
        return jsonify({"status": "ERROR", "error": "Not authenticated"}), 401
    
    try:
        discord_id = str(session['discord_user']['id'])
        
        from backend.profile_db import get_customization
        
        customization = get_customization(discord_id)
        return jsonify({"status": "OK", "customization": customization})
    except Exception as e:
        logging.error(f"Error getting customization: {e}")
        return jsonify({"status": "ERROR", "error": str(e)}), 500


@app.route('/api/profile/customization', methods=['POST'])
def save_profile_customization():
    """Save user profile customization to database"""
    if 'discord_user' not in session:
        return jsonify({"status": "ERROR", "error": "Not authenticated"}), 401
    
    try:
        data = request.json
        discord_id = str(session['discord_user']['id'])
        
        from backend.profile_db import update_customization
        
        customization = {
            'accent_color': data.get('accent_color', '#64748b'),
            'title_color': data.get('title_color', '#f97316'),
            'font': data.get('font', 'Inter')
        }
        
        if update_customization(discord_id, customization):
            return jsonify({"status": "OK", "message": "Customization saved"})
        else:
            return jsonify({"status": "ERROR", "error": "Failed to save customization"}), 500
    except Exception as e:
        logging.error(f"Error saving customization: {e}")
        return jsonify({"status": "ERROR", "error": str(e)}), 500
    



@app.route('/competitions/<comp_id>/')
def competition_view(comp_id):
    """View a specific competition"""
    competition = db_get_competition(comp_id)
    if not competition:
        return render_template('competition_view.html', competition=None, error='Competition not found')
    
    # Get leaderboard data (including left members for toggle functionality)
    leaderboard_data = get_leaderboard(comp_id, "points", include_left=True)

    # Format competitors for template
    competitors = []
    import scrape_loots
    for idx, player_data in enumerate(leaderboard_data, 1):
        rank, username, display, stats, title, membership, still_in_team, team_tag, team_color, carID, carHueAngle = player_data
        total_races, points, wpm, accuracy = stats

        if carID == 153:
            try:
                scrape_loots.ensure_car_image(carID)
            except Exception as e:
                logging.warning(f"Failed to ensure car image for carID {carID}: {e}")

        competitors.append({
            'rank': idx,
            'username': username,
            'displayName': display,
            'races': total_races,
            'points': points.replace(',', '') if isinstance(points, str) else points,
            'wpm': wpm,
            'accuracy': accuracy,
            'title': title,
            'membership': membership,
            'carID': carID,
            'carHueAngle': carHueAngle,
            'still_in_team': still_in_team,
            'team_tag': team_tag,
            'team_color': team_color
        })

    # Competition info
    other = competition.get('other', {})
    start_time = other.get('startcomptime', 0)
    end_time = other.get('endcomptime', 0)
    current_time = time.time()
    # Calculate duration in hours for template
    duration_hours = 0
    if start_time and end_time and end_time > start_time:
        duration_hours = round((end_time - start_time) / 3600, 2)
    competition['duration_hours'] = duration_hours
    competition['start_time'] = start_time if start_time else None
    competition['end_time'] = end_time if end_time else None

    # Cross comp logic
    competition_type = other.get('competition_type', 'team')
    teams = other.get('teams', [])
    if competition_type == 'cross':
        team_name = other.get('compname') or 'Cross Competition'
        if not team_name or team_name.lower() == 'none':
            team_name = ' vs '.join(teams) if teams else 'Cross Competition'
        competition['competition_type'] = 'cross'
        competition['teams'] = teams
        competition['team_name'] = team_name
    else:
        competition['competition_type'] = 'team'
        competition['teams'] = [other.get('team', '')]
        competition['team_name'] = competition.get('team_name', other.get('team', ''))

    # Fetch team info for colors and name (single team only)
    team_tag = other.get('team', '')
    team_info = None
    team_color = "9a6db0"  # Default purple color
    if team_tag:
        from backend.competition_backend import fetch_team_data
        team_data = fetch_team_data(team_tag)
        if team_data and 'results' in team_data:
            team_info = team_data['results'].get('info', {})
            team_color = team_info.get('tagColor', '9a6db0')
            if competition['competition_type'] != 'cross':
                competition['team_name'] = team_info.get('name', team_tag)
                competition['league_tier'] = team_info.get('leagueTier')
    competition['team_color'] = team_color


    not_started = start_time > current_time
    is_active = start_time <= current_time <= (end_time + 60) and not other.get('ended', False)
    is_completed = (end_time + 60) < current_time or other.get('ended', False)
    competition['active'] = is_active
    competition['not_started'] = not_started
    competition['completed'] = is_completed

    # Stats (exclude 0-race players from averages)
    total_competitors = len(competitors)
    total_races = sum(c['races'] for c in competitors)
    speed_competitors = [c for c in competitors if c['races'] > 0]
    accuracy_competitors = [c for c in competitors if c['races'] > 0]
    avg_speed = round(sum(c['wpm'] for c in speed_competitors) / len(speed_competitors), 2) if speed_competitors else 0
    avg_accuracy = round(sum(c['accuracy'] for c in accuracy_competitors) / len(accuracy_competitors), 2) if accuracy_competitors else 0
    total_points = sum(float(c['points']) for c in competitors)

    return render_template(
        'competition_view.html',
        competition=competition,
        competitors=competitors,
        total_races=total_races,
        total_competitors=total_competitors,
        avg_speed=avg_speed,
        avg_accuracy=avg_accuracy,
        total_points=total_points,
        not_started=not_started,
        is_active=is_active,  
        is_completed=is_completed,
        now=current_time,
        start_time_ts=start_time
    )

@app.template_filter('css_rgb')
def hex_to_rgb(hex_color):
    """Convert hex color to RGB for CSS shadow""" 
    hex_color = hex_color.lstrip('#')
    if len(hex_color) == 6:
        r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
        return f"{r}, {g}, {b}"
    return "255, 153, 0"  # Default orange

@app.route('/competitions/') 
def competitions():
    """Show all competitions created by the logged-in user"""
    if 'discord_user' not in session:
        flash('Please log in to view your competitions', 'warning')
        return redirect(url_for('discord_login_route'))
    
    discord_user = session['discord_user']
    username = discord_user.get('username')
    user_id = str(discord_user.get('id'))
    
    # Find competitions by author (username or user_id)
    comps_by_username = list(find_comps_by_author(username))
    comps_by_id = list(find_comps_by_author(user_id))
    
    # Combine and deduplicate
    all_comps = {comp['compid']: comp for comp in comps_by_username + comps_by_id}
    my_comps = list(all_comps.values())
    
    current_time = time.time()
    active_comps = []
    upcoming_comps = []
    completed_comps = []
    
    for comp in my_comps:
        other = comp.get('other', {})
        start_time = other.get('startcomptime', 0)
        end_time = other.get('endcomptime', 0)
        ended = other.get('ended', False)
        
        if ended or end_time < current_time:
            completed_comps.append(comp)
        elif start_time > current_time:
            upcoming_comps.append(comp)
        elif start_time <= current_time <= end_time:
            active_comps.append(comp)
    
    # Sort by start time
    active_comps.sort(key=lambda x: x.get('other', {}).get('startcomptime', 0))
    upcoming_comps.sort(key=lambda x: x.get('other', {}).get('startcomptime', 0))
    completed_comps.sort(key=lambda x: x.get('other', {}).get('endcomptime', 0), reverse=True)
    
    return render_template(
        'my_competitions.html',
        active_competitions=active_comps,
        upcoming_competitions=upcoming_comps,
        completed_competitions=completed_comps,
        user=discord_user
    )
 

@app.route('/competition/team/create/')
def create_competition_route():
    """Page to create a new competition"""
    if 'discord_user' not in session:
        flash('Please log in to create a competition', 'warning')
        return redirect(url_for('discord_login_route'))
    return render_template('create_competition.html')


@app.route('/leaderboards/team/<tag>')
def team_leaderboard(tag):
    """Team leaderboard page"""
    tag = tag.upper()
    leaderboard = []
    
    team_data = fetch_team_data_from_api(tag)
    
    if tag not in tracker.tracked_teams:
        tracker.track_team(tag)
    
    if team_data and 'results' in team_data and 'members' in team_data['results']:
        captain_username = None
        if 'info' in team_data['results']:
            captain_username = team_data['results']['info'].get('captainUsername')
        
        for i, member in enumerate(team_data['results']['members'], 1):
            username = member.get('username', f'user{i}')
            role = member.get('role', 'member')
            is_captain = (captain_username and username == captain_username)
            is_officer = (role == 'officer' and not is_captain)
            
            leaderboard.append({
                'rank': i,
                'username': username,
                'displayName': member.get('displayName', username),
                'wpm': member.get('avgSpeed', random.randint(60, 180)),
                'accuracy': member.get('accuracy', round(random.uniform(95, 100), 2)),
                'racesPlayed': member.get('racesPlayed', 0),
                'highestSpeed': member.get('highestSpeed', 0),
                'role': role,
                'carID': member.get('carID'),
                'carHueAngle': member.get('carHueAngle'),
                'membership': member.get('membership'),
                'title': member.get('title'),
                'isOfficer': is_officer,
                'isCaptain': is_captain
            })
    else:
        # Demo data
        for i in range(1, 11):
            leaderboard.append({
                'rank': i,
                'username': f'user{i}',
                'displayName': f'User {i}',
                'wpm': random.randint(60, 180),
                'accuracy': round(random.uniform(95, 100), 2),
                'racesPlayed': random.randint(100, 5000),
                'highestSpeed': random.randint(80, 200),
                'role': 'member',
                'carID': 1,
                'carHueAngle': 0,
                'membership': 'basic',
                'title': '',
                'isOfficer': False,
                'isCaptain': False 
            }) 
    
    return render_template('leaderboard.html', leaderboard=leaderboard, team_data=team_data, team_tag=tag)

@app.route('/api/competition/<comp_id>/debug', methods=['GET'])
def debug_competition(comp_id):
    """Debug endpoint to check competition data"""
    try:
        competition = db_get_competition(comp_id)
        if not competition:
            return jsonify({"status": "ERROR", "error": "Competition not found"}), 404
        
        players = competition.get('players', [])
        debug_info = {
            "comp_id": competition.get('compid'),
            "team": competition.get('other', {}).get('team'),
            "start_time": competition.get('other', {}).get('startcomptime'),
            "end_time": competition.get('other', {}).get('endcomptime'),
            "ended": competition.get('other', {}).get('ended'),
            "total_players": len(players),
            "players": []
        }
        
        for player in players[:5]:  # Show first 5 players
            debug_info["players"].append({
                "username": player.get('username'),
                "starting_races": player.get('starting-races', player.get('starting_races', 0)),
                "ending_races": player.get('ending-races', player.get('ending_races', 0)),
                "total_races": player.get('total-races', player.get('total_races', 0)),
                "wpm": player.get('wpm', 0),
                "accuracy": player.get('accuracy', 0),
                "points": player.get('points', 0)
            })
        
        return jsonify({"status": "OK", "debug": debug_info})
    except Exception as e:
        logging.error(f"Error debugging competition: {e}")
        return jsonify({"status": "ERROR", "error": str(e)}), 500
    
@app.route('/api/competition/<comp_id>/manual-update', methods=['POST'])
def manual_update_competition(comp_id):
    """Manually trigger an update for a competition"""
    try:
        competition = db_get_competition(comp_id)
        if not competition:
            return jsonify({"status": "ERROR", "error": "Competition not found"}), 404
        
        # Force update
        from backend.competition_backend import update_competition, dbclient
        updated = update_competition(competition, dbclient)
        
        # Save to database
        collection = dbclient.db.team_comps
        dbclient.update_array(collection, {'compid': comp_id}, updated)
        
        # Get updated player stats
        players = updated.get('players', [])
        player_stats = []
        for player in players:
            player_stats.append({
                "username": player.get('username'),
                "total_races": player.get('total-races', player.get('total_races', 0)),
                "wpm": player.get('wpm', 0),
                "accuracy": player.get('accuracy', 0),
                "points": player.get('points', 0)
            })
        
        return jsonify({
            "status": "OK", 
            "message": "Competition updated manually",
            "players_updated": len(players),
            "player_stats": player_stats[:5]
        })
    except Exception as e:
        logging.error(f"Error manually updating competition: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"status": "ERROR", "error": str(e)}), 500
    

@app.route('/logout')
def logout():
    session.pop('username', None)
    session.pop('discord_user', None)
    return redirect(url_for('landing_page'))
 

import subprocess
import json
import re
from flask import render_template

def run_curl(url):
    """Execute curl command and return the response content."""
    result = subprocess.run(['curl', '-s', '-L', url], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None

def extract_ntbootstrap_data(content):
    """Extract the data array from NTBOOTSTRAP function."""
    # Find the start of the data array
    start_match = re.search(r'function NTBOOTSTRAP\(\)\{\s*var data = (\[)', content)
    if not start_match:
        print("Could not find start of data array")
        return None
    
    start_pos = start_match.start(1)
    
    # Now find the matching closing bracket
    bracket_count = 0
    in_string = False
    escape_next = False
    
    for i in range(start_pos, len(content)):
        char = content[i]
        
        if escape_next:
            escape_next = False
            continue
            
        if char == '\\':
            escape_next = True
            continue
            
        if char == '"' and not escape_next:
            in_string = not in_string
            continue
            
        if not in_string:
            if char == '[':
                bracket_count += 1
            elif char == ']':
                bracket_count -= 1
                if bracket_count == 0:
                    # Found the end of the data array
                    data_str = content[start_pos:i+1]
                    try:
                        data_array = json.loads(data_str)
                        return {'data': data_array}
                    except json.JSONDecodeError as e:
                        print(f"Failed to parse JSON: {e}")
                        return None
    
    print("Could not find end of data array")
    return None

def get_season_name():
    """Fetch and extract just the active season name from Nitro Type."""
    url = "https://www.nitrotype.com/index/nitrotype/bootstrap.js"
    try:
        content = run_curl(url) 
        if not content:
            return {"name": "The Elite", "start": None, "end": None}
        bootstrap_data = extract_ntbootstrap_data(content)
        if not bootstrap_data:
            return {"name": "The Elite", "start": None, "end": None}
        data_array = bootstrap_data['data']
        for item in data_array:
            if item[0] == 'ACTIVE_SEASONS':
                active_seasons = item[1] if len(item) > 1 else []
                if active_seasons and len(active_seasons) > 0:
                    season = active_seasons[0]
                    return {
                        "name": season.get('name', 'The Elite'),
                        "start": season.get('startStamp'),
                        "end": season.get('endStamp')
                    }
        return {"name": "The Elite", "start": None, "end": None}
    except Exception as e:
        print(f"Error fetching season data: {e}")
        return {"name": "The Elite", "start": None, "end": None}

@app.route('/leaderboard/season/')
@app.route('/leaderboards/season')
def global_leaderboard_page():
    """Legacy season leaderboard route -> Hall of Fame."""
    return redirect('/leaderboard/hall_of_fame?all_time')


@app.route('/leaderboard/hall_of_fame')
def hall_of_fame_page(): 
    """All-time Hall of Fame view."""
    season_info = get_season_name()
    all_time_mode = 'all_time' in request.args or request.args.get('mode') == 'all_time'
    can_refresh = False
    if 'discord_user' in session:
        username = (session['discord_user'].get('username') or '').lower()
        can_refresh = username == 'malakaii11'

    return render_template(
        'hall_of_fame.html',
        season_name=season_info.get('name', 'Hall of Fame'),
        all_time=all_time_mode,
        can_refresh=can_refresh,
        can_add_user=can_refresh,
    )


@app.route('/api/hall_of_fame/racers', methods=['GET'])
def api_hall_of_fame_racers():
    """Return cached Hall of Fame racers sorted by category."""
    try:
        category = request.args.get('category', 'races')
        team_filter = request.args.get('team', 'all')
        membership_filter = request.args.get('membership', 'all').lower()
        search = (request.args.get('search') or '').strip().lower()

        payload = load_hall_of_fame_cache()
        racers = payload.get('racers', [])

        # Only show racers that are explicitly in the extra-users list.
        # This filters out any team members that may be in the old cache.
        extra_users_set = {u.lower() for u in load_hall_of_fame_extra_users()}
        racers = [r for r in racers if (r.get('username') or '').lower() in extra_users_set]

        if team_filter and team_filter != 'all':
            if team_filter == 'none':
                racers = [r for r in racers if not (r.get('team_tag') or '').strip()]
            else:
                racers = [r for r in racers if (r.get('team_tag') or '').upper() == team_filter.upper()]
        if membership_filter and membership_filter != 'all':
            racers = [r for r in racers if (r.get('membership') or '').lower() == membership_filter]
        if search:
            racers = [
                r for r in racers
                if search in (r.get('username') or '').lower() or search in (r.get('displayName') or '').lower()
            ]
 
        if category == 'races':
            def _races_value(item):
                try:
                    return int(float(item.get('races', 0) or 0))
                except Exception:
                    return 0
            racers = [r for r in racers if _races_value(r) >= 50000]

        sorted_racers = sort_hall_of_fame_racers(racers, category)
        unique_teams = sorted({r.get('team_tag', '') for r in sorted_racers if r.get('team_tag')})

        return jsonify({
            'status': 'OK',
            'category': category,
            'updated_at': payload.get('updated_at'),
            'racers': sorted_racers,
            'uniqueTeams': unique_teams,
            'extraUsers': load_hall_of_fame_extra_users(),
            'total': len(sorted_racers),
        })
    except Exception as e:
        logging.error(f"Error loading Hall of Fame racers: {e}")
        return jsonify({'status': 'ERROR', 'error': str(e)}), 500

 
@app.route('/api/hall_of_fame/refresh/status', methods=['GET'])
def api_hall_of_fame_refresh_status():
    """Get the status of the Hall of Fame refresh process."""
    return jsonify({
        'status': 'OK',
        'refresh_status': hall_of_fame_refresh_status
    })

@app.route('/api/hall_of_fame/refresh', methods=['POST'])
def api_hall_of_fame_refresh():
    """Refresh Hall of Fame racer cache (owner only)."""
    global hall_of_fame_refresh_status
    
    try:
        if 'discord_user' not in session: 
            return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401

        username = (session['discord_user'].get('username') or '').lower()
        if username != 'malakaii11':
            return jsonify({'status': 'ERROR', 'error': 'Forbidden'}), 403

        # Check if refresh is already in progress
        if hall_of_fame_refresh_status['in_progress']:
            return jsonify({
                'status': 'OK',
                'message': 'Refresh already in progress',
                'refresh_status': hall_of_fame_refresh_status
            })

        # Reset status
        hall_of_fame_refresh_status = {
            'in_progress': True,
            'started_at': time.time(),
            'completed_at': None,
            'total_racers': 0,
            'failed_racers': 0,
            'error': None,
            'message': 'Refresh started'
        }

        # Start refresh in background thread
        def do_refresh():
            global hall_of_fame_refresh_status
            try:
                hall_of_fame_refresh_status['message'] = 'Loading tracked teams...'
                
                tracked_teams_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'tracked_teams.json')
                try: 
                    with open(tracked_teams_path, 'r', encoding='utf-8') as f:
                        tracked_teams = json.load(f)
                except Exception:
                    tracked_teams = []

                hall_of_fame_refresh_status['message'] = f'Fetching data for {len(tracked_teams)} teams...'
                extra_usernames = load_hall_of_fame_extra_users()
                
                hall_of_fame_refresh_status['message'] = 'Refreshing Hall of Fame cache...'
                payload = refresh_hall_of_fame_cache(extra_usernames=extra_usernames)
                
                hall_of_fame_refresh_status['total_racers'] = payload.get('total_racers', 0)
                hall_of_fame_refresh_status['failed_racers'] = payload.get('failed_racers', 0)
                hall_of_fame_refresh_status['completed_at'] = time.time()
                hall_of_fame_refresh_status['in_progress'] = False
                hall_of_fame_refresh_status['message'] = f'Completed! {payload.get("total_racers", 0)} racers loaded'
                
                logging.info(f"Hall of Fame refresh completed: {hall_of_fame_refresh_status['total_racers']} racers")
            except Exception as e:
                hall_of_fame_refresh_status['error'] = str(e)
                hall_of_fame_refresh_status['in_progress'] = False
                hall_of_fame_refresh_status['message'] = f'Error: {str(e)}'
                logging.error(f"Error in background Hall of Fame refresh: {e}")

        # Start the refresh in a background thread
        import threading
        thread = threading.Thread(target=do_refresh, daemon=True)
        thread.start()

        return jsonify({
            'status': 'OK',
            'message': 'Refresh started in the background. Check /api/hall_of_fame/refresh/status for progress.',
            'started_at': hall_of_fame_refresh_status['started_at']
        })
    except Exception as e:
        logging.error(f"Error starting Hall of Fame refresh: {e}")
        hall_of_fame_refresh_status['error'] = str(e)
        hall_of_fame_refresh_status['in_progress'] = False
        return jsonify({'status': 'ERROR', 'error': str(e)}), 500


@app.route('/admin/dashboard')
def admin_dashboard():
    """Admin dashboard with tab persistence"""
    if 'discord_user' not in session:
        flash('Please log in to access the admin dashboard', 'warning')
        return redirect(url_for('discord_login_route'))
    
    discord_user = session['discord_user']
    username = discord_user.get('username', '').lower()
    discord_id = str(discord_user.get('id'))
    
    # Check if user is admin (malakaii11 only)
    is_admin_user = is_admin(username)
    
    # Get all competitions
    all_comps = get_all_competitions()
    
    # Get all users with roles
    all_users = get_all_users_with_roles()
    
    # Get all bots from the bots collection
    bots = get_all_bots()
    
    # Get current user's role
    user_role = get_user_role(discord_id)
    
    # Calculate stats
    total_comps = len(all_comps)
    current_time = time.time()
    active_comps = sum(1 for c in all_comps if not c.get('ended', False) and c.get('start_time', 0) <= current_time <= c.get('end_time', 0))
    upcoming_comps = sum(1 for c in all_comps if c.get('start_time', 0) > current_time)
    completed_comps = sum(1 for c in all_comps if c.get('ended', False) or c.get('end_time', 0) < current_time)
    
    # Get recent activity (last 5 competitions)
    recent_comps = all_comps[:5]
    
    # Get unique teams from competitions
    teams = []
    for comp in all_comps:
        comp_teams = comp.get('teams', [])
        for team in comp_teams:
            if team and team not in teams:
                teams.append(team)
    
    return render_template(
        'admin_dashboard.html',
        competitions=all_comps,
        users=all_users,
        bots=bots,
        teams=teams,
        total_comps=total_comps,
        active_comps=active_comps,
        upcoming_comps=upcoming_comps,
        completed_comps=completed_comps,
        recent_comps=recent_comps,
        is_admin=is_admin_user,
        user_role=user_role,
        current_user=discord_user,
        now=current_time
    )

@app.route('/api/notifications/check', methods=['POST'])
def check_notifications():
    """Check for new notifications since last check"""
    if 'discord_user' not in session:
        return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401
    
    data = request.json
    last_check = data.get('lastCheck', 0)
    
    # Get recent events from your database
    events = []
    
    # Check for new competitions created since last check
    recent_comps = get_all_competitions()
    for comp in recent_comps:
        created_at = comp.get('created_at', 0)
        if created_at > last_check / 1000:  # Convert to seconds
            events.append({
                'type': 'competition_created',
                'compName': comp.get('name'),
                'author': comp.get('author'),
                'compId': comp.get('comp_id'),
                'timestamp': created_at
            })
    
    # Check for competitions that just ended
    for comp in recent_comps:
        end_time = comp.get('end_time', 0)
        if end_time > last_check / 1000 and end_time < time.time() + 60:
            events.append({
                'type': 'competition_ended',
                'compName': comp.get('name'),
                'compId': comp.get('comp_id'),
                'timestamp': end_time
            })
    
    # Check for staff role changes
    users = get_all_users_with_roles()
    for user in users:
        # You'll need to track when roles were changed in your database
        # This is a simplified example
        pass
    
    return jsonify({
        'status': 'OK',
        'events': events
    })


@app.route('/api/admin/users', methods=['GET'])
def api_get_users():
    """Get all users for admin panel"""
    if 'discord_user' not in session:
        return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401
    
    discord_user = session['discord_user']
    username = discord_user.get('username', '').lower()
    
    # Only admin can view all users
    if username != 'malakaii11':
        return jsonify({'status': 'ERROR', 'error': 'Unauthorized'}), 403
    
    users = get_all_users_with_roles()
    return jsonify({'status': 'OK', 'users': users})

@app.route('/api/admin/users/<discord_id>/role', methods=['PUT'])
def api_update_user_role(discord_id):
    """Update a user's role"""
    if 'discord_user' not in session:
        return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401
    
    discord_user = session['discord_user']
    username = discord_user.get('username', '').lower()
    
    # Only admin can update roles
    if username != 'malakaii11':
        return jsonify({'status': 'ERROR', 'error': 'Unauthorized'}), 403
    
    data = request.json
    new_role = data.get('role')
    
    if new_role not in ['user', 'staff', 'admin']:
        return jsonify({'status': 'ERROR', 'error': 'Invalid role'}), 400
    
    if update_user_role(discord_id, new_role):
        return jsonify({'status': 'OK', 'message': f'Role updated to {new_role}'})
    else:
        return jsonify({'status': 'ERROR', 'error': 'Failed to update role'}), 500
    

@app.route('/api/admin/users/<discord_id>/role', methods=['GET'])
def api_get_user_role(discord_id):
    """Get a user's role"""
    if 'discord_user' not in session:
        return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401
    
    role = get_user_role(discord_id)
    return jsonify({'status': 'OK', 'role': role})



@app.route('/api/hall_of_fame/add_user', methods=['POST'])
def api_hall_of_fame_add_user():
    """Add one or many standalone racers and fetch NitroType data immediately."""
    try:
        if 'discord_user' not in session:
            return jsonify({'status': 'ERROR', 'error': 'Not authenticated'}), 401

        discord_username = (session['discord_user'].get('username') or '').lower()
        if discord_username != 'malakaii11':
            return jsonify({'status': 'ERROR', 'error': 'Forbidden'}), 403

        req_payload = request.get_json(silent=True) or {}

        raw_usernames = req_payload.get('usernames')
        if isinstance(raw_usernames, list):
            candidates = raw_usernames
        else:
            single_username = req_payload.get('username')
            candidates = [single_username] if single_username else []

        normalized_usernames = []
        seen = set()
        for item in candidates:
            uname = str(item or '').strip()
            if not uname:
                continue
            lower = uname.lower()
            if lower in seen:
                continue
            seen.add(lower)
            normalized_usernames.append(uname)

        if not normalized_usernames:
            return jsonify({'status': 'ERROR', 'error': 'Username is required'}), 400

        existing_users = load_hall_of_fame_extra_users()
        existing_tracked = {u.lower() for u in existing_users}

        newly_tracked = []
        already_tracked = []

        for uname in normalized_usernames:
            lower = uname.lower()
            ok, _, _ = add_hall_of_fame_extra_user(uname)
            if ok:
                if lower in existing_tracked:
                    already_tracked.append(uname)
                else:
                    newly_tracked.append(uname)
                    existing_tracked.add(lower)
            else:
                already_tracked.append(uname)

        cache_payload = load_hall_of_fame_cache()
        already_in_cache = {
            (r.get('username') or '').strip().lower()
            for r in cache_payload.get('racers', [])
            if (r.get('username') or '').strip()
        }

        fetch_result = fetch_and_add_many_users(
            normalized_usernames,
            already_in_cache=already_in_cache,
        )

        users = load_hall_of_fame_extra_users()
        fetched_now = fetch_result.get('added', [])
        fetch_errors = fetch_result.get('errors', [])
        skipped = fetch_result.get('skipped', [])
        warnings = fetch_result.get('warnings', [])

        summary = {
            'requested': len(normalized_usernames),
            'newly_tracked': len(newly_tracked),
            'already_tracked': len(already_tracked),
            'fetched_now': len(fetched_now),
            'fetch_errors': len(fetch_errors),
            'skipped': len(skipped),
            'warnings': len(warnings),
        }

        message = (
            f"Tracked {summary['newly_tracked']} new racer(s), "
            f"fetched {summary['fetched_now']} racer(s) now"
        )
        if summary['fetch_errors']:
            message += f", {summary['fetch_errors']} fetch error(s)"
        message += '.'

        return jsonify({
            'status': 'OK',
            'message': message,
            'summary': summary,
            'tracked_new': newly_tracked,
            'tracked_existing': already_tracked,
            'fetched': fetched_now,
            'errors': fetch_errors,
            'skipped': skipped,
            'warnings': warnings,
            'extraUsers': users,
        })
    except Exception as e:
        logging.error(f"Error adding Hall of Fame user: {e}")
        return jsonify({'status': 'ERROR', 'error': str(e)}), 500

# ==================== API ROUTES - COMPETITIONS ==================== 

  
# Updated endpoint to handle multipart/form-data for banner upload
@app.route('/api/competition/create', methods=['POST'])  
def api_create_competition():
    """Create a new competition - supports single team OR multiple teams for cross comps, with optional banner upload"""
    try:
        # Accept both JSON and form-data 
        if request.content_type and request.content_type.startswith('multipart/form-data'):
            form = request.form
            files = request.files 
            # Parse fields
            team_tag = form.get('team_tag')
            teams = form.getlist('teams[]') or form.getlist('teams')
            duration_hours = form.get('duration_hours', type=float)
            comp_id = form.get('comp_id')
            description = form.get('description')
            public = form.get('public', 'true').lower() in ['true', '1', 'on']
            no_data = form.get('no_data', 'false').lower() in ['true', '1', 'on']
            start_time = form.get('start_time')
            banner_file = files.get('banner')
            is_season = form.get('is_season', 'false').lower() in ['true', '1', 'on']
            season_start = form.get('season_start')
            season_end = form.get('season_end')
        else:
            data = request.json or {}
            team_tag = data.get('team_tag')
            teams = data.get('teams')
            duration_hours = data.get('duration_hours')
            comp_id = data.get('comp_id')
            description = data.get('description')
            public = data.get('public', True)
            no_data = data.get('no_data', False)
            start_time = data.get('start_time')
            banner_file = None
            is_season = data.get('is_season', False)
            season_start = data.get('season_start')
            season_end = data.get('season_end')

        # Normalize teams list in one place regardless of content type.
        if isinstance(teams, list):
            teams = [str(t).strip().upper() for t in teams if str(t).strip()]
        else:
            teams = []

        # Determine competition type
        if teams and len(teams) > 1:
            competition_type = "cross"
            teams_list = teams
            if not teams_list or len(teams_list) < 2:
                return jsonify({"status": "ERROR", "error": "Cross competition requires at least 2 teams"}), 400
        elif team_tag:
            competition_type = "team"
            teams_list = [team_tag]
        else:
            return jsonify({"status": "ERROR", "error": "Either team_tag or teams array is required"}), 400

        if not duration_hours:
            return jsonify({"status": "ERROR", "error": "Duration hours is required"}), 400

        # Get author from session or request
        author = None
        if 'discord_user' in session:
            author = session['discord_user'].get('username')
        # No else: only allow session user for file upload



        # Calculate timestamps
        current_time = time.time()
        if is_season and season_start and season_end:
            # Season mode: use provided unix timestamps
            try:
                start_time_val = float(season_start)
                end_time = float(season_end)
            except Exception:
                return jsonify({"status": "ERROR", "error": "Invalid season timestamps"}), 400
        else:
            if start_time:
                try:
                    start_time_val = float(datetime.fromisoformat(start_time.replace('Z', '+00:00')).timestamp()) if isinstance(start_time, str) and '-' in start_time else float(start_time)
                except Exception:
                    start_time_val = current_time
            else:
                start_time_val = current_time
            end_time = start_time_val + (float(duration_hours) * 3600)

        # Allow start time in the past, but end time must be in the future
        # Allow start time in the past, but end time must be in the future (with buffer)
        # Add 60 second buffer to prevent immediate ending
        if end_time <= current_time + 60:
            return jsonify({"status": "ERROR", "error": "End time must be at least 1 minute in the future."}), 400
        
        # If start time is in the past by more than 1 hour, warn but allow (with note)
        if start_time_val < current_time - 3600:
            logging.warning(f"Creating competition with start time {start_time_val} which is more than 1 hour in the past")
            # Still allow it, but log warning
            
        # Generate comp_id if not provided
        if not comp_id:
            if competition_type == "cross":
                comp_id = f"cross_{'_'.join(teams_list)}_{int(start_time_val)}"
            else:
                comp_id = f"{team_tag.lower()}_{int(start_time_val)}"

        # Fetch team info for extra fields (use first team for display)
        from backend.utils import fetch_team_data_from_api
        first_team = teams_list[0]
        team_info = fetch_team_data_from_api(first_team)
        team_name = None
        team_tag_color = None
        team_league_tier = None
        if team_info and 'results' in team_info and 'info' in team_info['results']:
            info = team_info['results']['info']
            team_name = info.get('name')
            team_tag_color = info.get('tagColor')
            team_league_tier = info.get('leagueTier')

        # Handle banner upload
        banner_path = None
        if banner_file:
            # Save to static/banners/ with comp_id as filename
            ext = os.path.splitext(banner_file.filename)[1]
            safe_comp_id = ''.join(c for c in comp_id if c.isalnum() or c in ('_', '-'))
            banner_folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'banners')
            os.makedirs(banner_folder, exist_ok=True)
            banner_filename = f"{safe_comp_id}{ext}"
            banner_path = os.path.join(banner_folder, banner_filename)
            banner_file.save(banner_path)
            # Store as web path
            banner_path = f"/static/banners/{banner_filename}"

        # Create competition using database backend
        from backend.competition_backend import create_competition

        # Pass banner_path in description or as a new field if needed
        extra_description = description or ""
        if banner_path:
            extra_description = (extra_description + f"\n[BANNER]{banner_path}").strip()

        success, message = create_competition(
            compid=comp_id,
            teams=teams_list,
            startcomptime=start_time_val,
            endcomptime=end_time,
            user=author or "anonymous",
            no_data=no_data,
            public=public,
            description=extra_description,
            competition_type=competition_type
        )

        if success:
            return jsonify({
                "status": "OK",
                "message": message,
                "competition": {
                    "comp_id": comp_id,
                    "teams": teams_list if competition_type == "cross" else None,
                    "team_tag": team_tag if competition_type == "team" else None,
                    "competition_type": competition_type,
                    "start_time": start_time_val,
                    "end_time": end_time,
                    "duration_hours": duration_hours,
                    "team_name": team_name,
                    "team_tag_color": team_tag_color,
                    "team_league_tier": team_league_tier,
                    "banner": banner_path
                }
            })
        else:
            return jsonify({
                "status": "ERROR",
                "error": message
            }), 500


    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        logging.error(f"Error creating competition: {e}\n{tb}")
        return jsonify({"status": "ERROR", "error": f"{str(e)}\n{tb}"}), 500
# Remove legacy /admin/season/create and redirect to global_leaderboard.html
@app.route('/admin/season/create', methods=['GET', 'POST'])
def admin_season_create_redirect():
    # Always redirect to the global leaderboard or competition creation page
    return redirect(url_for('global_leaderboard_page'))


@app.route('/api/competition/<comp_id>', methods=['GET'])
def api_get_competition(comp_id):
    """Get competition data"""
    try:
        competition = db_get_competition(comp_id)
        if competition:
            # Convert for JSON response
            comp_data = {
                "comp_id": competition.get('compid'),
                "team_tag": competition.get('other', {}).get('team'),
                "start_time": competition.get('other', {}).get('startcomptime'),
                "end_time": competition.get('other', {}).get('endcomptime'),
                "description": competition.get('other', {}).get('compdesc'),
                "public": competition.get('other', {}).get('public'),
                "author": competition.get('other', {}).get('author'),
                "ended": competition.get('other', {}).get('ended'),
                "players": len(competition.get('players', []))
            }
            return jsonify({"status": "OK", "competition": comp_data})
        else:
            return jsonify({"status": "ERROR", "error": "Competition not found"}), 404
    except Exception as e:
        logging.error(f"Error fetching competition: {e}")
        return jsonify({"status": "ERROR", "error": str(e)}), 500


@app.route('/api/competition/<comp_id>/leaderboard', methods=['GET'])
def api_get_leaderboard(comp_id):
    """Get competition leaderboard"""
    try:
        category = request.args.get('category', 'points')
        include_left = request.args.get('include_left', 'false').lower() == 'true'
        leaderboard = get_leaderboard(comp_id, category, include_left=include_left)
        
        # Format leaderboard for JSON
        formatted_leaderboard = []
        for idx, player_data in enumerate(leaderboard, 1):
            # Unpack all 9 values
            username, display, stats, car_image, title, membership, still_in_team, carID, carHueAngle = player_data
            total_races, points, wpm, accuracy = stats
            formatted_leaderboard.append({
                'rank': idx,
                'username': username,
                'display': display,
                'races': total_races,
                'points': points,
                'wpm': wpm,
                'accuracy': accuracy,
                'title': title,
                'membership': membership,
                'car_image': car_image,
                'still_in_team': still_in_team,
                'carID': carID,
                'carHueAngle': carHueAngle
            })
        
        return jsonify({
            "status": "OK",
            "leaderboard": formatted_leaderboard,
            "category": category
        })
    except Exception as e:
        logging.error(f"Error fetching leaderboard: {e}")
        return jsonify({"status": "ERROR", "error": str(e)}), 500
    


@app.route('/api/competition/<comp_id>', methods=['DELETE'])
def api_delete_competition(comp_id):
    """Delete a competition"""
    try:
        if 'discord_user' not in session:
            return jsonify({"status": "ERROR", "error": "Not authenticated"}), 401

        discord_user = session.get('discord_user') or {}
        session_data = {
            'username': discord_user.get('username'),
            'userid': discord_user.get('id'),
        }

        if db_delete_competition(comp_id, session_data):
            return jsonify({"status": "OK", "message": "Competition deleted"})
        else:
            return jsonify({"status": "ERROR", "error": "Competition not found or unauthorized"}), 404
    except Exception as e:
        logging.error(f"Error deleting competition: {e}")
        return jsonify({"status": "ERROR", "error": str(e)}), 500


@app.route('/api/competitions/active', methods=['GET'])
def api_get_active_competitions():
    """Get active competitions"""
    try:
        team_tag = request.args.get('team_tag')
        competitions = db_get_active_competitions(team_tag)
        
        formatted_comps = []
        for comp in competitions:
            other = comp.get('other', {})
            formatted_comps.append({
                "comp_id": comp.get('compid'),
                "team_tag": other.get('team'),
                "start_time": other.get('startcomptime'),
                "end_time": other.get('endcomptime'),
                "description": other.get('compdesc')
            })
        
        return jsonify({"status": "OK", "competitions": formatted_comps})
    except Exception as e:
        logging.error(f"Error fetching active competitions: {e}")
        return jsonify({"status": "ERROR", "error": str(e)}), 500


@app.route('/api/competitions/my', methods=['GET'])
def api_get_my_competitions():
    """Get current user's competitions"""
    if 'discord_user' not in session:
        return jsonify({"status": "ERROR", "error": "Not authenticated"}), 401
    
    try:
        username = session['discord_user'].get('username')
        competitions = list(find_comps_by_author(username))
        
        formatted_comps = []
        for comp in competitions:
            other = comp.get('other', {})
            formatted_comps.append({
                "comp_id": comp.get('compid'),
                "team_tag": other.get('team'),
                "start_time": other.get('startcomptime'),
                "end_time": other.get('endcomptime'),
                "description": other.get('compdesc'),
                "ended": other.get('ended', False)
            })
        
        return jsonify({"status": "OK", "competitions": formatted_comps})
    except Exception as e:
        logging.error(f"Error fetching user competitions: {e}")
        return jsonify({"status": "ERROR", "error": str(e)}), 500


# ==================== API ROUTES - TEAM TRACKING ====================

@app.route("/api/status")
def tracker_status():
    return jsonify({
        "tracked_teams": list(tracker.tracked_teams),
        "running": tracker.running,
        "check_interval": CHECK_INTERVAL
    })


@app.route('/api/team/<tag>/current', methods=['GET'])
def get_current_team(tag):
    tag = tag.upper()
    db = tracker.load_database()
    if not db or tag not in db["teams"] or not db["teams"][tag]["snapshots"]:
        return jsonify({"error": "No data available"}), 404
    
    return jsonify({
        "status": "OK",
        "data": db["teams"][tag]["snapshots"][-1]
    })


@app.route('/season/tracker')
def season_tracker():
    """Display season tracker page with current season competition"""
    from backend.competition_backend import fetch_current_season_info, get_cached_comp_data, get_season_banner
    
    season_info = fetch_current_season_info() 
    season_comp_id = f"season_{season_info.get('id', 'current')}"
    season_comp = get_cached_comp_data(season_comp_id)
    
    if not season_comp:
        # No season competition exists yet
        return render_template(
            'season_tracker.html',
            season_name=season_info.get('name', 'No Active Season'),
            season_start=None,
            season_end=None,
            team_stats=[],
            total_teams=0,
            total_racers=0,
            season_image='/static/season_banners/default.jpg'
        )
    
    # Get competition data
    other = season_comp.get('other', {})
    start_time = other.get('startcomptime')
    end_time = other.get('endcomptime')
    teams = other.get('teams', [])
    
    # Get banner from description
    banner = get_season_banner(season_comp_id) or '/static/season_banners/default.jpg'
    
    # Get team stats from competition players
    players = season_comp.get('players', [])
    
    # Group by team and calculate stats
    team_stats = {}
    for player in players:
        if not player.get('still_in_team', True):
            continue
        
        team_tag = player.get('team_tag', '')
        if not team_tag:
            continue
        
        if team_tag not in team_stats:
            team_stats[team_tag] = {
                'tag': team_tag,
                'member_count': 0,
                'total_races': 0,
                'total_points': 0,
                'total_wpm': 0,
                'members': []
            }
        
        team_stats[team_tag]['member_count'] += 1
        team_stats[team_tag]['total_races'] += player.get('total-races', player.get('total_races', 0))
        team_stats[team_tag]['total_points'] += float(player.get('points', 0))
        team_stats[team_tag]['total_wpm'] += float(player.get('wpm', 0))
        team_stats[team_tag]['members'].append(player)
    
    # Calculate averages and prepare leaderboard
    leaderboard = []
    for team_tag, stats in team_stats.items():
        leaderboard.append({
            'tag': team_tag,
            'member_count': stats['member_count'],
            'total_races': stats['total_races'],
            'points': stats['total_points'],
            'avg_wpm': stats['total_wpm'] / stats['member_count'] if stats['member_count'] > 0 else 0,
            'rank': 0
        })
    
    # Sort by points
    leaderboard.sort(key=lambda x: x['points'], reverse=True)
    for idx, team in enumerate(leaderboard, 1):
        team['rank'] = idx
    
    total_teams = len(leaderboard)
    total_racers = sum(t['member_count'] for t in leaderboard)
    
    # Format dates
    def fmt(ts):
        if not ts:
            return ""
        return datetime.fromtimestamp(ts).strftime('%m/%d/%Y')
    
    return render_template(
        'season_tracker.html',
        season_name=season_info.get('name', 'Season'),
        season_start=fmt(start_time),
        season_end=fmt(end_time),
        team_stats=leaderboard,
        total_teams=total_teams,
        total_racers=total_racers,
        season_image=banner
    )



@app.route('/season/<season_name>')
def season_competition_view(season_name):
    """Route to view a season competition by season name (lowercase, underscores)"""
    comp_id = f'season_{season_name}'
    competition = db_get_competition(comp_id)
    if not competition:
        return render_template('competition_view.html', competition=None, error='Season competition not found')
    leaderboard_data = get_leaderboard(comp_id, "points", include_left=True)
    return render_template('competition_view.html', competition=competition, leaderboard_data=leaderboard_data)



# ==================== STARTUP ====================

if __name__ == '__main__':
    # Start the team tracker thread
    start_tracker_thread()
    
    # Start competition background updater
    updater_thread = threading.Thread(target=background_updater, daemon=True)
    updater_thread.start()
    logging.info("Competition background updater started")
    
    # REMOVE THIS LINE - we don't need separate season updater:
    # season_updater_thread = start_season_updater()
    
    # Start Nitro Type data fetcher
    from backend.nt_fetcher import start_nt_fetcher
    start_nt_fetcher()
    logging.info("Nitro Type data fetcher started")
    
    # Start scrape_loots daily scheduler
    try:
        from backend.scrape_loots_scheduler import run_scrape_loots_daily
        threading.Thread(target=run_scrape_loots_daily, daemon=True).start()
    except ImportError:
        logging.warning("scrape_loots_scheduler not available")
    
    # Run Flask app
    app.run(host=HOST, port=PORT, debug=DEBUG)