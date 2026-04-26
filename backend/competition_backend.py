"""
Competition Management System - Database Backend
Handles creation, updating, and retrieval of team competitions
"""

from functools import lru_cache
from datetime import datetime, timedelta


import json
import time
import copy
import re
import os 
import requests
import logging
import threading
from typing import Optional, Dict, List, Any, Tuple, Union
from datetime import datetime
from flask import request, session

from backend.resources.database import DBClient
from nitrotype import Racer

# Setup logging
logger = logging.getLogger(__name__)

# Constants
MAX_DESCRIPTION_LENGTH = 256
MIN_DURATION_HOURS = 1
MAX_DURATION_HOURS = 720
DEFAULT_CAR_PATH = '/cars/17_small_1.png'

# Initialize database client
dbclient = DBClient()


team_info_cache = {}
CACHE_DURATION = 300  # 5 minutes

# ==================== DATA RETRIEVAL ====================


def get_cached_team_info(team_tag: str) -> Optional[Dict]:
    """Get cached team info with 5 minute TTL"""
    cache_key = team_tag.upper()
    now = time.time()
    
    if cache_key in team_info_cache:
        cached_data, timestamp = team_info_cache[cache_key]
        if now - timestamp < CACHE_DURATION:
            return cached_data
    
    # Fetch fresh data
    team_data = fetch_team_data(team_tag)
    if team_data and 'results' in team_data:
        team_info_cache[cache_key] = (team_data['results'].get('info', {}), now)
        return team_data['results'].get('info', {})
    
    return None



def get_comp_data(compid: str) -> Tuple[Optional[Dict], DBClient]:
    """
    Retrieve competition data from database.
    
    Args:
        compid: Competition ID
        
    Returns:
        Tuple of (competition_data, dbclient) or (None, dbclient) if not found
    """
    collection = dbclient.db.team_comps
    data = dbclient.get_array(collection, {'compid': compid})
    return data, dbclient


def get_all_comps(filter_dict: Dict = None) -> Tuple:
    """
    Get all competitions matching filter.
    
    Args:
        filter_dict: MongoDB filter criteria
        
    Returns:
        Tuple of (cursor, dbclient)
    """
    if filter_dict is None:
        filter_dict = {}
    collection = dbclient.db.team_comps
    return collection.find(filter_dict), dbclient


def find_comps_by_author(username: str):
    """Find all competitions created by a specific author"""
    return dbclient.db.team_comps.find({'other.author': username})


def find_comps_by_invite(username: str):
    """Find competitions a user is invited to"""
    return dbclient.db.team_comps.find({'allowed': username})


def find_active_comps_by_author(username: str) -> List[Dict]:
    """
    Find active competitions created by author.
    
    Args:
        username: Author's username
        
    Returns:
        List of active competitions
    """
    current_time = time.time()
    comps = find_comps_by_author(username)
    active_comps = []
    
    for comp in comps:
        other = comp.get('other', {})
        start_time = other.get('startcomptime', 0)
        end_time = other.get('endcomptime', 0)
        
        if start_time <= current_time <= end_time and not other.get('ended', False):
            active_comps.append(comp)
    
    return active_comps


# ==================== API DATA FETCHING ====================

def fetch_team_data(team_tag: str) -> Optional[Dict]:
    """
    Fetch team data from NitroType API using curl with caching.
    """
    try:
        team_tag = team_tag.upper()
        
        # Check cache first
        cache_key = team_tag.upper()
        now = time.time()
        
        if cache_key in team_info_cache:
            cached_data, timestamp = team_info_cache[cache_key]
            if now - timestamp < CACHE_DURATION:
                logger.info(f"Using cached data for team {team_tag}")
                return cached_data
        
        url = f"https://www.nitrotype.com/api/v2/teams/{team_tag}"
        response = os.popen(f'curl -s "{url}"').read()
        
        if response:
            data = json.loads(response)
            if data.get('results'):
                logger.info(f"Successfully fetched team {team_tag}")
                # Cache the result
                team_info_cache[cache_key] = (data, now)
                return data
            else:
                logger.error(f"Invalid response for team {team_tag}")
                return None
        else:
            logger.error(f"Empty response for team {team_tag}")
            return None
            
    except Exception as e:
        logger.error(f"Error fetching team data for {team_tag}: {e}")
        return None
    

# ==================== COMPETITION UPDATING ====================

def should_update_competition(comp: Dict) -> bool:
    """
    Check if competition should be updated.
    
    Args:
        comp: Competition data
        
    Returns:
        True if update is needed, False otherwise
    """
    current_time = time.time()
    other = comp.get('other', {})
    start_time = other.get('startcomptime', 0)
    end_time = other.get('endcomptime', 0)
    
    # Don't update if not started or already ended
    if start_time > current_time or end_time < current_time:
        return False
    
    # Don't update if marked as ended
    if other.get('ended', False):
        return False
    
    return True


def calculate_player_stats(player: Dict, live_member: Dict) -> Dict:
    """
    Calculate player statistics based on live data.
    Matches the working formula from old code.
    """
    try:
        # Get current stats from live member
        typed = float(live_member.get('typed', 0))
        secs = float(live_member.get('secs', 0))
        errs = float(live_member.get('errs', 0))
    except (ValueError, TypeError):
        typed, secs, errs = 0, 0, 0
    
    # Get starting stats (handle both formats)
    starting_races = player.get('starting-races', player.get('starting_races', 0))
    ending_races = live_member.get('played', 0)
    total_races = ending_races - starting_races
    
    # Get starting typed, secs, errs
    starting_typed = player.get('starting-typed', player.get('starting_typed', 0))
    starting_secs = player.get('starting-secs', player.get('starting_secs', 0))
    starting_errs = player.get('starting-errs', player.get('starting_errs', 0))
    
    # Calculate deltas
    typed_delta = typed - starting_typed
    secs_delta = secs - starting_secs
    errs_delta = errs - starting_errs
    
    # Calculate WPM, accuracy, and points (MATCHING OLD CODE)
    try:
        if secs_delta > 0 and typed_delta > 0:
            # Old code formula: (delta_typed / 5) / (delta_secs) * 60
            # Note: Old code uses secs (not minutes), so multiply by 60 at the end
            wpm = (typed_delta / 5.0) / secs_delta * 60
            accuracy = 100 - ((errs_delta / typed_delta) * 100)
            # Points formula: total_races * (100 + (wpm / 2)) * (accuracy / 100)
            points = total_races * (100 + (wpm / 2)) * (accuracy / 100)
        else:
            wpm = 0.0
            accuracy = 100.0 if total_races == 0 else 0.0
            points = 0.0
    except (ZeroDivisionError, TypeError):
        wpm = 0.0
        accuracy = 0.0
        points = 0.0
    
    return {
        'wpm': round(wpm, 2),
        'accuracy': round(accuracy, 2),
        'points': round(points, 2),
        'total_races': total_races,
        'total-races': total_races,
        'ending_races': ending_races,
        'ending_typed': typed,
        'ending_secs': secs,
        'ending_errs': errs,
        'display': live_member.get('displayName', player.get('username')),
        'title': live_member.get('title', ''),
        'membership': live_member.get('membership', 'basic'),
        'carID': live_member.get('carID', 0),
        'carHueAngle': live_member.get('carHueAngle', 0),
        'still_in_team': True
    }


def update_competition(data: Dict, db_client: DBClient) -> Dict:
    """
    Update competition with latest team data.
    
    Args:
        data: Competition data
        db_client: Database client instance
        
    Returns:
        Updated competition data
    """
    if not should_update_competition(data):
        return data
    
    old_data = copy.deepcopy(data)
    other = data.get('other', {})
    players = data.get('players', [])
    team_tag = other.get('team', '')
    
    # Don't update if competition has ended
    if round(time.time()) >= other.get('endcomptime', 0):
        return data
    
    # Add debug logging
    for player in players:
        username = player.get('username')
        stats = {
            'total_races': player.get('total-races', 0),
            'wpm': player.get('wpm', 0),
            'accuracy': player.get('accuracy', 0),
            'points': player.get('points', 0)
        }
        if stats['total_races'] > 0:
            logger.info(f"Player {username}: races={stats['total_races']}, wpm={stats['wpm']}, accuracy={stats['accuracy']}, points={stats['points']}")
    
    # Fetch live team data
    team_info = fetch_team_data(team_tag)
    logger.debug(f"Fetched team_info for {team_tag}: {json.dumps(team_info)[:1000]}")
    if not team_info or 'results' not in team_info:
        logger.warning(f"No live data for team {team_tag}")
        return data

    live_members = {m['username']: m for m in team_info['results'].get('members', [])}
    logger.debug(f"Live members usernames: {list(live_members.keys())}")
    updated_players = []

    # Update existing players
    for player in players:
        username = player.get('username')
        live_member = live_members.get(username)
        logger.debug(f"Matching player username: {username} -> live_member: {bool(live_member)}")

        if live_member:
            stats = calculate_player_stats(player, live_member)
            updated_player = {
                **player,
                **stats,
                'still_in_team': True  # Use only this field
            }
            updated_players.append(updated_player)
        else:
            # Player left the team
            updated_player = player.copy()
            updated_player['still_in_team'] = False  # Use only this field
            updated_players.append(updated_player)

    # Add new members
    existing_usernames = {p['username'] for p in players}
    for username, live_member in live_members.items():
        if username not in existing_usernames:
            logger.debug(f"Adding new player to comp: {username}")
            new_player = create_new_player_entry(live_member)
            updated_players.append(new_player)

    data['players'] = updated_players

    # Save to database
    collection = db_client.db.team_comps
    db_client.update_array(collection, old_data, data)

    return data


def create_new_player_entry(live_member: Dict) -> Dict:
    """
    Create a new player entry from live member data.
    Matches the old code format.
    """
    try:
        typed = float(live_member.get('typed', 0))
        secs = float(live_member.get('secs', 0))
        errs = float(live_member.get('errs', 0))
    except (ValueError, TypeError):
        typed, secs, errs = 0, 0, 0
    
    return {
        "username": live_member.get('username'),
        "starting-races": live_member.get('played', 0),
        "ending-races": live_member.get('played', 0),
        "total-races": 0,
        "display": live_member.get('displayName') or live_member.get('username'),
        "still_in_team": True,
        "title": live_member.get('title', ''),
        "membership": live_member.get('membership', 'basic'),
        "starting-typed": typed,
        "ending-typed": typed,
        "starting-secs": secs,
        "ending-secs": secs,
        "starting-errs": errs,
        "ending-errs": errs,
        "carID": live_member.get('carID', 0),
        "carHueAngle": live_member.get('carHueAngle', 0),
        "wpm": 0,
        "accuracy": 0,
        "points": 0
    }

# ==================== COMPETITION CREATION ====================

def create_competition(
    compid: str,
    team: str,
    startcomptime: Union[int, float],
    endcomptime: Union[int, float],
    user: str,
    no_data: bool = False,
    public: bool = False,
    description: str = None
) -> Tuple[bool, str]:
    """
    Create a new competition.
    
    Args:
        compid: Competition ID
        team: Team tag
        startcomptime: Start timestamp
        endcomptime: End timestamp
        user: Creator username
        no_data: Skip baseline data capture
        public: Whether competition is public
        description: Competition description
        
    Returns:
        Tuple of (success, message)
    """
    db_client = DBClient()
    
    # Check if compid already exists
    existing_comp = db_client.get_array(db_client.db.team_comps, {'compid': str(compid)})
    special_types = ('daily', 'weekly', 'monthly')
    if existing_comp and not compid.endswith(special_types):
        return False, 'Competition ID already exists!'
    
    # Validate duration
    total_duration = int(endcomptime) - int(startcomptime)
    duration_hours = total_duration / 3600
    
    if duration_hours < MIN_DURATION_HOURS:
        return False, f'Duration must be at least {MIN_DURATION_HOURS} hour(s)'
    if duration_hours > MAX_DURATION_HOURS:
        return False, f'Duration cannot exceed {MAX_DURATION_HOURS} hours'
    
    # Fetch team data
    team_info = fetch_team_data(team)
    if not team_info or 'results' not in team_info:
        return False, "This team does not exist or cannot be accessed!"
    
    # Process description
    compdesc = description or "No description has been provided."
    if len(compdesc) > MAX_DESCRIPTION_LENGTH:
        compdesc = compdesc[:MAX_DESCRIPTION_LENGTH]
    
    # Build competition structure 
    other = {
        "team": team.upper(), 
        "startcomptime": float(startcomptime),
        "endcomptime": float(endcomptime),
        "totalduration": total_duration,
        "author": user,
        "compdesc": compdesc,
        "public": public,
        "ended": False,
        "created_at": time.time()
    }
    # Save tagColor, name, leagueTier if available
    info = team_info['results'].get('info', {})
    if info.get('tagColor'):
        other['team_tag_color'] = info['tagColor']
    if info.get('name'):
        other['team_name'] = info['name']
    if info.get('leagueTier') is not None:
        other['team_league_tier'] = info['leagueTier']

    competition = {
        "compid": str(compid),
        "players": [],
        "other": other
    }
    
    # Add players if baseline data is needed
    if not no_data:
        for member in team_info['results'].get('members', []):
            competition['players'].append(create_new_player_entry(member))
    
    # Save to database
    db_client.create_doc(db_client.db.team_comps, competition)
    logger.info(f"Created competition {compid} for team {team}")
    
    return True, "Competition created successfully!"


# ==================== LEADERBOARD GENERATION ====================

def get_leaderboard(compid: str, category: str = "races", include_left: bool = False) -> List[Tuple]:
    """
    Generate leaderboard for a competition.
    
    Args:
        compid: Competition ID
        category: Sort category ('races', 'points', 'speed', 'accuracy')
        include_left: Whether to include players who left the team
        
    Returns:
        List of tuples with leaderboard data
    """
    data, db_client = get_comp_data(compid)
    if not data:
        return []
    
    # Update competition data and save it back
    updated_data = update_competition(data, db_client)
    
    # Save the updated data back to database
    if updated_data != data:
        collection = db_client.db.team_comps
        db_client.update_array(collection, {'compid': compid}, updated_data)
        data = updated_data
    
    leaderboard_data = []
    
    for user in data.get('players', []):
        # Get still_in_team status (standardized field)
        still_in_team = user.get('still_in_team', True)
        
        # Skip users who left the team if include_left is False
        if not include_left and not still_in_team:
            continue
        
        # Get car image
        car_image = get_car_image(user.get('carID', 0), user.get('carHueAngle', 0))
        
        # Handle both hyphen and underscore formats for total_races
        total_races = user.get('total-races', user.get('total_races', 0))
        
        # Handle both formats for wpm and accuracy
        wpm = round(float(user.get('wpm', 0)), 2)
        accuracy = round(float(user.get('accuracy', 100)), 2)
        
        # Get points value - handle string format with commas
        points_value = user.get('points', 0)
        if isinstance(points_value, str):
            try:
                points_value = float(points_value.replace(',', '')) if points_value else 0
            except (ValueError, AttributeError):
                points_value = 0
        elif not isinstance(points_value, (int, float)):
            points_value = 0
        
        # Calculate points if needed (for races category or if points are 0)
        if category == "points" or points_value == 0:
            points = calculate_points(total_races, wpm, accuracy)
            formatted_points = "{:,}".format(round(points))
            points_value = points
        else:
            formatted_points = "{:,}".format(round(points_value)) if points_value else "0"
        
        # Get category value for sorting
        if category == "races":
            category_value = total_races
        elif category == "points":
            category_value = points_value
        elif category == "speed":
            category_value = wpm
        elif category == "accuracy":
            category_value = accuracy
        else:
            category_value = total_races
        
        leaderboard_data.append({
            'username': user.get('username', '').lower(),
            'display': user.get('display', user.get('username', 'Unknown')),
            'category_value': category_value,
            'total_races': total_races,
            'points': formatted_points,
            'points_value': points_value,
            'wpm': wpm,
            'accuracy': accuracy,
            'car_image': car_image,
            'title': user.get('title', ''),
            'membership': user.get('membership', 'basic'),
            'still_in_team': still_in_team,  # Include status for frontend
            'carID': user.get('carID', 0),
            'carHueAngle': user.get('carHueAngle', 0)
        })
    
    # Sort by category value (descending)
    leaderboard_data.sort(key=lambda x: x['category_value'], reverse=True)
    
    # Convert to tuple format for template compatibility
    result = []
    for item in leaderboard_data:
        result.append((
            item['username'],
            item['display'],
            (item['total_races'], item['points'], item['wpm'], item['accuracy']),
            item['car_image'],
            item['title'],
            item['membership'],
            item['still_in_team'],  # Add status to tuple
            item['carID'],
            item['carHueAngle']
        ))
    
    return result



def calculate_points(races: int, wpm: float, accuracy: float) -> float:
    """Calculate competition points for a player."""
    return races * (100 + (wpm / 2)) * (accuracy / 100)


# ==================== CAR MANAGEMENT ====================

def get_all_cars() -> Dict:
    """
    Fetch all car data from NitroType using curl.
    
    Returns:
        Dictionary of car data
    """
    try:
        # Use the same curl method that works
        url = 'https://www.nitrotype.com/index/d8dad03537419610ef21782a075dde2d94c465c61266-1266/bootstrap.js'
        response = os.popen(f'curl -s "{url}"').read()
        
        if response:
            # Extract car data using regex
            pattern = r'(\[\{\"id\"\:\d+,\"carID\":\d+.*\]\])(?:,\[\"P)'
            match = re.search(pattern, response)
            
            if match:
                car_data_str = '{"list": ' + ''.join(list(match.group(1))[:-1]) + '}'
                return json.loads(car_data_str)
    except Exception as e:
        logger.error(f"Error fetching car data: {e}")
    
    return {"list": []}


def get_car_image(car_id: int, hue_angle: int = 0) -> str:
    """
    Get car image URL for a given car ID.
    
    Args:
        car_id: Car ID
        hue_angle: Paint hue angle (0 for default)
        
    Returns:
        Car image URL path
    """
    try:
        car_data = get_all_cars()
        for car in car_data.get('list', []):
            if int(car_id) in [car.get('carID'), car.get('id')]:
                car_image = car.get('options', {}).get('smallSrc', DEFAULT_CAR_PATH)
                
                if hue_angle != 0:
                    car_image = car_image.replace('/cars/', '/cars/painted/')
                    car_image = car_image.replace('.png', f'_{hue_angle}.png')
                
                return car_image
    except Exception as e:
        logger.error(f"Error getting car image: {e}")
    
    return DEFAULT_CAR_PATH


# ==================== COMPETITION MANAGEMENT ====================

def delete_comp(compid: str, session_data: Dict) -> bool:
    """
    Delete a competition if user is the author.
    
    Args:
        compid: Competition ID
        session_data: Session data with user info
        
    Returns:
        True if deleted, False otherwise
    """
    data, _ = get_comp_data(compid)
    if not data:
        return False
    
    creator = str(data.get('other', {}).get('author', ''))
    session_user = str(session_data.get('username', ''))
    session_id = str(session_data.get('userid', ''))
    
    if creator == session_user or creator == session_id:
        result = dbclient.db.team_comps.delete_one({'compid': str(compid)})
        return result.deleted_count > 0
    
    return False


def archive_comp(compid: str, session_data: Dict) -> str:
    """
    Archive a competition.
    
    Args:
        compid: Competition ID
        session_data: Session data for authorization
        
    Returns:
        Status message
    """
    archived_collection = dbclient.db.archived
    comp_collection = dbclient.db.team_comps
    
    docs = list(dbclient.get_many(comp_collection, {'compid': str(compid)}))
    
    for doc in docs:
        try:
            archived_collection.insert_one(doc)
            comp_collection.delete_one({'compid': str(compid)})
        except Exception as e:
            logger.error(f"Error archiving competition: {e}")
            return f"Error: {e}"
    
    return 'Competition archived successfully'


def unarchive_comp(compid: str, session_data: Dict) -> str:
    """
    Unarchive a competition.
    
    Args:
        compid: Competition ID
        session_data: Session data for authorization
        
    Returns:
        Status message
    """
    archived_collection = dbclient.db.archived
    comp_collection = dbclient.db.team_comps
    
    docs = list(dbclient.get_many(archived_collection, {'compid': str(compid)}))
    
    for doc in docs:
        try:
            comp_collection.insert_one(doc)
            archived_collection.delete_one({'compid': str(compid)})
        except Exception as e:
            logger.error(f"Error unarchiving competition: {e}")
            return f"Error: {e}"
    
    return 'Competition unarchived successfully'


def edit_comp(compid: str, **changes) -> bool:
    """
    Edit competition properties.
    
    Args:
        compid: Competition ID
        **changes: Key-value pairs to update
        
    Returns:
        True if successful, False otherwise
    """
    data, db_client = get_comp_data(compid)
    if not data:
        return False
    
    if 'description' in changes:
        data['other']['compdesc'] = changes['description'][:MAX_DESCRIPTION_LENGTH]
    
    if 'public' in changes:
        data['other']['public'] = changes['public']
    
    # Add more editable fields as needed
    
    collection = db_client.db.team_comps
    db_client.update_array(collection, {'compid': compid}, data)
    return True


def invite_user(compid: str, username: str) -> bool:
    """
    Invite a user to a private competition.
    
    Args:
        compid: Competition ID
        username: Username to invite
        
    Returns:
        True if successful, False otherwise
    """
    comp_data, db_client = get_comp_data(compid)
    if not comp_data:
        return False
    
    allowed_users = comp_data.get('allowed', [])
    if username not in allowed_users:
        allowed_users.append(username)
        comp_data['allowed'] = allowed_users
        
        collection = db_client.db.team_comps
        db_client.update_array(collection, {'compid': compid}, comp_data)
    
    return True


# ==================== TIME UTILITIES ====================

def format_duration(seconds: float) -> str:
    """
    Format seconds into human-readable duration.
    
    Args:
        seconds: Duration in seconds
        
    Returns:
        Formatted duration string
    """
    seconds = int(seconds)
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    
    day_text = 'day' if days == 1 else 'days'
    
    if days > 0:
        return f"{days} {day_text}, {hours:02d}:{minutes:02d}:{secs:02d}"
    else:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def convert_secs(seconds: float) -> str:
    """Alias for format_duration for backward compatibility"""
    return format_duration(seconds)


def timestamp(ts: float) -> str:
    """Get formatted time remaining until timestamp"""
    return convert_secs(ts - time.time())


def get_time_remaining(timestamp: float) -> str:
    """Get formatted time remaining until timestamp"""
    remaining = timestamp - time.time()
    if remaining <= 0:
        return "Ended"
    return format_duration(remaining)


# ==================== COMPATIBILITY WRAPPERS ====================

def get_competition(comp_id: str) -> Optional[Dict]:
    """
    Wrapper for get_comp_data to match expected interface.
    Returns competition data directly.
    
    Args:
        comp_id: Competition ID
        
    Returns:
        Competition data dictionary or None if not found
    """
    data, _ = get_comp_data(comp_id)
    return data


def get_active_competitions(team_tag: str = None) -> List[Dict]:
    """
    Get active competitions.
    
    Args:
        team_tag: Optional team tag to filter by
        
    Returns:
        List of active competitions
    """
    all_comps, _ = get_all_comps()
    current_time = time.time()
    
    active = []
    for comp in all_comps:
        other = comp.get('other', {})
        start_time = other.get('startcomptime', 0)
        end_time = other.get('endcomptime', 0)
        
        if start_time <= current_time <= end_time and not other.get('ended', False):
            if team_tag is None or other.get('team', '').upper() == team_tag.upper():
                active.append(comp)
    
    return active


def get_scheduled_competitions(team_tag: str = None) -> List[Dict]:
    """
    Get scheduled (upcoming) competitions.
    
    Args:
        team_tag: Optional team tag to filter by
        
    Returns:
        List of scheduled competitions
    """
    all_comps, _ = get_all_comps()
    current_time = time.time()
    
    scheduled = []
    for comp in all_comps:
        other = comp.get('other', {})
        start_time = other.get('startcomptime', 0)
        
        if start_time > current_time:
            if team_tag is None or other.get('team', '').upper() == team_tag.upper():
                scheduled.append(comp)
    
    return scheduled


def get_completed_competitions(team_tag: str = None, limit: int = 50) -> List[Dict]:
    """
    Get completed competitions.
    
    Args:
        team_tag: Optional team tag to filter by
        limit: Maximum number of competitions to return
        
    Returns:
        List of completed competitions
    """
    all_comps, _ = get_all_comps()
    current_time = time.time()
    
    completed = []
    for comp in all_comps:
        other = comp.get('other', {})
        end_time = other.get('endcomptime', 0)
        ended = other.get('ended', False)
        
        if ended or end_time < current_time:
            if team_tag is None or other.get('team', '').upper() == team_tag.upper():
                # Add active member count to competition data
                players = comp.get('players', [])
                active_members = sum(1 for p in players if p.get('still_in_team', True))
                comp_copy = comp.copy()
                if 'active_members' not in comp_copy:
                    comp_copy['active_members'] = active_members
                completed.append(comp_copy)
    
    # Sort by end time (newest first)
    completed.sort(key=lambda x: x.get('other', {}).get('endcomptime', 0), reverse=True)
    return completed[:limit]



def get_competition_summary(comp_id: str) -> Optional[Dict]:
    """
    Get competition summary.
    
    Args:
        comp_id: Competition ID
        
    Returns:
        Competition summary dictionary or None if not found
    """
    competition = get_competition(comp_id)
    if not competition:
        return None
    
    players = competition.get('players', [])
    other = competition.get('other', {})
    
    total_races = sum(p.get('total-races', p.get('total_races', 0)) for p in players)
    total_points = sum(float(p.get('points', 0)) for p in players)
    
    # Use standardized still_in_team field
    active_members = sum(1 for p in players if p.get('still_in_team', True))
    left_members = len(players) - active_members
    
    # Sort by points for top performers
    sorted_players = sorted(players, key=lambda x: float(x.get('points', 0)), reverse=True)
    top_three = sorted_players[:3]
    
    current_time = time.time()
    start_time = other.get('startcomptime', 0)
    end_time = other.get('endcomptime', 0)
    
    # Calculate average stats (only for active members)
    active_players = [p for p in players if p.get('still_in_team', True)]
    if active_players:
        avg_wpm = sum(p.get('wpm', 0) for p in active_players) / len(active_players)
        avg_accuracy = sum(p.get('accuracy', 0) for p in active_players) / len(active_players)
    else:
        avg_wpm = 0
        avg_accuracy = 0
    
    return {
        'comp_id': competition.get('compid'),
        'team_tag': other.get('team'),
        'description': other.get('compdesc'),
        'total_members': len(players),
        'active_members': active_members,
        'left_members': left_members,
        'total_races': total_races,
        'total_points': round(total_points, 2),
        'avg_wpm': round(avg_wpm, 2),
        'avg_accuracy': round(avg_accuracy, 2),
        'top_performers': [
            {
                'rank': i + 1,
                'username': p.get('username'),
                'displayName': p.get('display', p.get('username')),
                'races': p.get('total-races', p.get('total_races', 0)),
                'points': float(p.get('points', 0))
            }
            for i, p in enumerate(top_three)
        ],
        'is_active': start_time <= current_time <= end_time and not other.get('ended', False),
        'is_scheduled': start_time > current_time,
        'is_completed': end_time < current_time or other.get('ended', False),
        'start_time': start_time,
        'end_time': end_time,
        'duration_hours': int((end_time - start_time) / 3600)
    }



def delete_competition(comp_id: str, session_data: dict = None) -> bool:
    """
    Wrapper for delete_comp to match expected interface.
    
    Args:
        comp_id: Competition ID
        session_data: Session data for authorization (optional)
        
    Returns:
        True if deleted successfully
    """
    if session_data:
        return delete_comp(comp_id, session_data)
    else:
        # Delete without authorization check (use carefully)
        result = dbclient.db.team_comps.delete_one({'compid': comp_id})
        return result.deleted_count > 0


# ==================== COMPATIBILITY FUNCTIONS ====================

def update_competition_live(competition: Dict) -> Dict:
    """
    Update a competition with live data (compatibility wrapper).
    
    Args:
        competition: Competition data dictionary (can be either old format or new format)
        
    Returns:
        Updated competition data
    """
    # Handle both old and new format
    if 'compid' in competition:
        comp_id = competition['compid']
    elif 'comp_id' in competition:
        comp_id = competition['comp_id']
    else:
        logger.warning("update_competition_live called without comp_id")
        return competition
    
    data, db_client = get_comp_data(comp_id)
    if data:
        updated_data = update_competition(data, db_client)
        return updated_data
    
    return competition


def load_competitions() -> List[Dict]:
    """
    Load all competitions (compatibility wrapper).
    
    Returns:
        List of all competitions
    """
    all_comps, _ = get_all_comps()
    return list(all_comps)


def save_competitions(competitions: List[Dict]) -> bool:
    """
    Save competitions (compatibility stub).
    Note: In database backend, saves happen automatically via update_competition.
    
    Args:
        competitions: List of competitions to save (ignored)
        
    Returns:
        Always returns True
    """
    # Database backend handles saves automatically
    # This stub exists for compatibility with old code
    logger.debug("save_competitions called (no-op in database backend)")
    return True


def start_live_updater(interval: int = 300) -> threading.Thread:
    """
    Start the live updater thread (compatibility stub).
    
    Args:
        interval: Update interval in seconds (ignored, uses background_updater)
        
    Returns:
        Thread object
    """
    thread = threading.Thread(target=background_updater, daemon=True)
    thread.start()
    logger.info(f"Live competition updater started (stub, using background_updater)")
    return thread


# ==================== BACKGROUND TASK ====================

def background_updater():
    """
    Background task to periodically update all active competitions.
    Runs every 60 seconds.
    """
    while True:
        try:
            logger.info("Running competition background update...")
            comps, _ = get_all_comps({'other.ended': False})
            
            comp_count = 0
            for comp in comps:
                current_time = time.time()
                end_time = comp.get('other', {}).get('endcomptime', 0)
                start_time = comp.get('other', {}).get('startcomptime', 0)
                
                if start_time <= current_time < end_time:
                    comp_count += 1
                    logger.info(f"Updating competition {comp.get('compid')} for team {comp.get('other', {}).get('team')}")
                    update_competition(comp, dbclient)
                elif current_time >= end_time and not comp.get('other', {}).get('ended', False):
                    # Mark competition as ended
                    comp['other']['ended'] = True
                    collection = dbclient.db.team_comps
                    dbclient.update_array(collection, {'compid': comp['compid']}, comp)
                    logger.info(f"Competition {comp.get('compid')} marked as ended")
            
            logger.info(f"Competition update complete: updated {comp_count} active competitions at {int(time.time())}")
        except Exception as e:
            logger.error(f"Error in background updater: {e}")
        
        time.sleep(660)


def bkg_task():
    """Alias for background_updater for backward compatibility"""
    background_updater()