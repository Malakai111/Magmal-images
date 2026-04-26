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
    background_updater
)
from backend.competition_helpers import get_competition_view_data
from backend.utils import fetch_team_data_from_api

# Initialize Flask app
app = Flask(__name__, template_folder='templates', static_folder='../static')
app.secret_key = SECRET_KEY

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
    



@app.route('/competitions/<comp_id>')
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
        username, display, stats, car_image, title, membership, still_in_team, carID, carHueAngle = player_data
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
            'still_in_team': still_in_team
        })
    
    # Competition info
    other = competition.get('other', {})
    start_time = other.get('startcomptime', 0)
    end_time = other.get('endcomptime', 0)
    current_time = time.time()
    
    # Fetch team info for colors and name
    team_tag = other.get('team', '')
    team_info = None
    team_color = "9a6db0"  # Default purple color
    team_name = team_tag
    
    if team_tag:
        from backend.competition_backend import fetch_team_data
        team_data = fetch_team_data(team_tag)
        if team_data and 'results' in team_data:
            team_info = team_data['results'].get('info', {})
            team_color = team_info.get('tagColor', '9a6db0')
            team_name = team_info.get('name', team_tag)
    
    # Determine competition status
    not_started = start_time > current_time
    is_active = start_time <= current_time <= end_time and not other.get('ended', False)
    is_completed = end_time < current_time or other.get('ended', False)
    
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
        competition={
            'comp_id': competition.get('compid'),
            'team_tag': team_tag,
            'team_name': team_name,
            'team_color': team_color,
            'team_tag_color': other.get('team_tag_color'),
            'description': other.get('compdesc'),
            'start_time': start_time,
            'end_time': end_time,
            'active': is_active,
            'public': other.get('public', True),
            'author': other.get('author'),
            'created_at': other.get('created_at'),
            'duration_hours': int((end_time - start_time) / 3600) if end_time and start_time else 0,
            'league_tier': other.get('team_league_tier'),
        },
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

@app.route('/my-competitions')
def my_competitions():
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


@app.route('/global')
def global_leaderboard_page():
    return render_template('global_leaderboard.html')


# ==================== API ROUTES - COMPETITIONS ====================

@app.route('/api/competition/create', methods=['POST'])
def api_create_competition():
    """Create a new competition using the database backend"""
    try:
        data = request.json
        
        # Validate required fields
        team_tag = data.get('team_tag')
        duration_hours = data.get('duration_hours')
        
        if not team_tag:
            return jsonify({"status": "ERROR", "error": "Team tag is required"}), 400
        
        if not duration_hours:
            return jsonify({"status": "ERROR", "error": "Duration hours is required"}), 400
        
        # Get author from session or request
        author = None
        if 'discord_user' in session:
            author = session['discord_user'].get('username')
        elif data.get('author'):
            author = data.get('author')
        
        # Calculate timestamps
        current_time = time.time()
        start_time = data.get('start_time', current_time)
        
        # Handle different start_time formats
        if isinstance(start_time, str):
            try:
                start_time = datetime.fromisoformat(start_time.replace('Z', '+00:00')).timestamp()
            except Exception:
                start_time = current_time
        elif isinstance(start_time, (int, float)):
            start_time = float(start_time)
        else:
            start_time = current_time
        
        end_time = start_time + (duration_hours * 3600)
        
        # Generate comp_id if not provided
        comp_id = data.get('comp_id')
        if not comp_id:
            comp_id = f"{team_tag.lower()}_{int(start_time)}"
        
        # Fetch team info for extra fields
        from backend.utils import fetch_team_data_from_api
        team_info = fetch_team_data_from_api(team_tag)
        team_name = None
        team_tag_color = None
        team_league_tier = None
        if team_info and 'results' in team_info and 'info' in team_info['results']:
            info = team_info['results']['info']
            team_name = info.get('name')
            team_tag_color = info.get('tagColor')
            team_league_tier = info.get('leagueTier')

        # Create competition using database backend
        success, message = db_create_competition(
            compid=comp_id,
            team=team_tag,
            startcomptime=start_time,
            endcomptime=end_time,
            user=author or "anonymous",
            no_data=data.get('no_data', False),
            public=data.get('public', True),
            description=data.get('description')
        )

        if success:
            return jsonify({
                "status": "OK",
                "message": message,
                "competition": {
                    "comp_id": comp_id,
                    "team_tag": team_tag,
                    "start_time": start_time,
                    "end_time": end_time,
                    "duration_hours": duration_hours,
                    "team_name": team_name,
                    "team_tag_color": team_tag_color,
                    "team_league_tier": team_league_tier
                }
            })
        else:
            return jsonify({
                "status": "ERROR",
                "error": message
            }), 500
            
    except Exception as e:
        logging.error(f"Error creating competition: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"status": "ERROR", "error": str(e)}), 500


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
        
        if db_delete_competition(comp_id, session):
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


# ==================== STARTUP ====================

if __name__ == '__main__':
    # Start the team tracker thread
    start_tracker_thread()
    
    # Start competition background updater
    updater_thread = threading.Thread(target=background_updater, daemon=True)
    updater_thread.start()
    logging.info("Competition background updater started")
    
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