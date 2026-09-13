"""
Competition Management System - Database Backend
Handles creation, updating, and retrieval of team competitions
Supports both single-team and cross-team competitions
"""

from functools import lru_cache
from datetime import datetime, timedelta
import json
import time
import copy
import re
import os 
import logging
import threading
from typing import Optional, Dict, List, Any, Tuple, Union
from flask import request, session

from backend.resources.database import DBClient

# Setup logging
logger = logging.getLogger(__name__)

# Constants
MAX_DESCRIPTION_LENGTH = 256
MIN_DURATION_HOURS = 1
MAX_DURATION_HOURS = 720
DEFAULT_CAR_PATH = '/cars/17_small_1.png'
CACHE_DURATION = 300  # 5 minutes
COMPETITION_CACHE_DURATION = 30  # 30 seconds for competition data

# Initialize database client
dbclient = DBClient()

# Caches
team_info_cache = {}
competition_cache = {}
car_cache = None
car_cache_time = 0
CAR_CACHE_DURATION = 3600  # 1 hour


# ==================== OPTIMIZED DATA RETRIEVAL ====================

def get_comp_data(compid: str) -> Tuple[Optional[Dict], DBClient]:
    """Retrieve competition data from database - OPTIMIZED"""
    collection = dbclient.db.team_comps
    data = dbclient.get_array(collection, {'compid': compid})
    return data, dbclient


def get_cached_comp_data(compid: str) -> Optional[Dict]:
    """Get cached competition data with TTL"""
    cache_key = compid
    now = time.time()
    
    if cache_key in competition_cache:
        cached_data, timestamp = competition_cache[cache_key]
        if now - timestamp < COMPETITION_CACHE_DURATION:
            return copy.deepcopy(cached_data)
    
    data, _ = get_comp_data(compid)
    if data:
        competition_cache[cache_key] = (copy.deepcopy(data), now)
    return data


def invalidate_comp_cache(compid: str):
    """Invalidate competition cache"""
    if compid in competition_cache:
        del competition_cache[compid]


def get_all_comps(filter_dict: Dict = None, projection: Dict = None, limit: int = 0) -> List[Dict]:
    """Get competitions with optional projection for performance"""
    if filter_dict is None:
        filter_dict = {}
    if projection is None:
        projection = {}
    collection = dbclient.db.team_comps
    
    cursor = collection.find(filter_dict, projection)
    if limit > 0:
        cursor = cursor.limit(limit)
    
    return list(cursor)


def find_comps_by_author(username: str, limit: int = 50) -> List[Dict]:
    """Find competitions by author with limit"""
    return get_all_comps({'other.author': username}, limit=limit)


def find_active_comps_by_author(username: str, limit: int = 10) -> List[Dict]:
    """Find active competitions created by author"""
    current_time = time.time()
    comps = find_comps_by_author(username, limit)
    active_comps = []
    
    for comp in comps:
        other = comp.get('other', {})
        start_time = other.get('startcomptime', 0)
        end_time = other.get('endcomptime', 0)
        
        if start_time <= current_time <= end_time and not other.get('ended', False):
            active_comps.append(comp)
    
    return active_comps


# Add these functions to your backend/competition_backend.py

def get_scheduled_competitions(team_tag: str = None) -> List[Dict]:
    """
    Get scheduled (upcoming) competitions.
    
    Args:
        team_tag: Optional team tag to filter by
        
    Returns:
        List of scheduled competitions
    """
    all_comps = get_all_comps()
    current_time = time.time()
    
    scheduled = []
    for comp in all_comps:
        other = comp.get('other', {})
        start_time = other.get('startcomptime', 0)
        
        # FIX: Only include if start time is in the future and not ended
        if start_time > current_time and not other.get('ended', False):
            # Check if it's a cross competition or single team
            if team_tag is None:
                scheduled.append(comp)
            else:
                competition_type = other.get('competition_type', 'team')
                if competition_type == 'cross':
                    teams = other.get('teams', [])
                    if team_tag.upper() in [t.upper() for t in teams]:
                        scheduled.append(comp)
                else:
                    if other.get('team', '').upper() == team_tag.upper():
                        scheduled.append(comp)
    
    # Sort by start time (earliest first)
    scheduled.sort(key=lambda x: x.get('other', {}).get('startcomptime', 0))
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
    all_comps = get_all_comps()
    current_time = time.time()
    
    completed = []
    for comp in all_comps:
        other = comp.get('other', {})
        end_time = other.get('endcomptime', 0)
        ended = other.get('ended', False)
        
        # FIX: Competition is completed if it's marked ended OR end time is in the past
        if ended or end_time < current_time:
            if team_tag is None:
                completed.append(comp)
            else:
                competition_type = other.get('competition_type', 'team')
                if competition_type == 'cross':
                    teams = other.get('teams', [])
                    if team_tag.upper() in [t.upper() for t in teams]:
                        # Add active member count
                        players = comp.get('players', [])
                        active_members = sum(1 for p in players if p.get('still_in_team', True))
                        comp_copy = comp.copy()
                        comp_copy['active_members'] = active_members
                        completed.append(comp_copy)
                else:
                    if other.get('team', '').upper() == team_tag.upper():
                        players = comp.get('players', [])
                        active_members = sum(1 for p in players if p.get('still_in_team', True))
                        comp_copy = comp.copy()
                        comp_copy['active_members'] = active_members
                        completed.append(comp_copy)
    
    # Sort by end time (newest first)
    completed.sort(key=lambda x: x.get('other', {}).get('endcomptime', 0), reverse=True)
    return completed[:limit]


def find_comps_by_author(username: str, limit: int = 100) -> List[Dict]:
    """
    Find competitions created by a specific author.
    
    Args:
        username: Author username
        limit: Maximum number to return
        
    Returns:
        List of competitions
    """
    all_comps = get_all_comps()
    result = []
    for comp in all_comps:
        if len(result) >= limit:
            break
        other = comp.get('other', {})
        author = other.get('author', '')
        if author == username:
            result.append(comp)
    return result


def find_comps_by_invite(username: str) -> List[Dict]:
    """
    Find competitions a user is invited to.
    
    Args:
        username: Username to check
        
    Returns:
        List of competitions
    """
    all_comps = get_all_comps()
    invited = []
    for comp in all_comps:
        allowed = comp.get('allowed', [])
        if username in allowed:
            invited.append(comp)
    return invited


def delete_competition(comp_id: str, session_data: dict = None) -> bool:
    """
    Delete a competition by ID.
    
    Args:
        comp_id: Competition ID
        session_data: Session data for authorization (optional)
        
    Returns:
        True if deleted successfully
    """
    data, _ = get_comp_data(comp_id)
    if not data:
        return False
    
    # Check authorization if session data provided
    if session_data:
        creator = str(data.get('other', {}).get('author', ''))
        session_user = str(session_data.get('username', ''))
        session_id = str(session_data.get('userid', ''))
        
        if creator != session_user and creator != session_id:
            return False
    
    # Delete the competition
    collection = dbclient.db.team_comps
    result = collection.delete_one({'compid': str(comp_id)})
    
    # Invalidate cache
    if comp_id in competition_cache:
        del competition_cache[comp_id]
    
    return result.deleted_count > 0


# ==================== OPTIMIZED API DATA FETCHING ====================

def fetch_team_data(team_tag: str) -> Optional[Dict]:
    """Fetch team data from NitroType API with caching"""
    try:
        team_tag = team_tag.upper()
        
        cache_key = team_tag
        now = time.time()
        
        if cache_key in team_info_cache:
            cached_data, timestamp = team_info_cache[cache_key]
            if now - timestamp < CACHE_DURATION:
                return cached_data
        
        # Use requests for better performance
        url = f"https://www.nitrotype.com/api/v2/teams/{team_tag}"
        
        try:
            import requests
            response = requests.get(url, timeout=10, headers={
                'User-Agent': 'Mozilla/5.0 (compatible; CompetitionBot/1.0)'
            })
            if response.status_code == 200:
                data = response.json()
                if data.get('results'):
                    team_info_cache[cache_key] = (data, now)
                    return data
        except ImportError:
            # Fallback to curl
            response = os.popen(f'curl -s --max-time 10 "{url}"').read()
            if response:
                data = json.loads(response)
                if data.get('results'):
                    team_info_cache[cache_key] = (data, now)
                    return data
        
        return None
            
    except Exception as e:
        logger.error(f"Error fetching team data for {team_tag}: {e}")
        return None


def fetch_multiple_teams_data(team_tags: List[str]) -> Dict[str, Dict]:
    """Fetch data for multiple teams"""
    teams_data = {}
    for team_tag in team_tags:
        if team_tag:
            team_data = fetch_team_data(team_tag)
            if team_data and 'results' in team_data:
                teams_data[team_tag.upper()] = team_data
    return teams_data


# ==================== COMPETITION UPDATING ====================

def should_update_competition(comp: Dict) -> bool:
    """Check if competition should be updated"""
    current_time = time.time()
    other = comp.get('other', {})
    start_time = other.get('startcomptime', 0)
    end_time = other.get('endcomptime', 0)
    
    # Don't update if already ended
    if other.get('ended', False):
        return False
    
    # Don't update if not started yet (add 5 second buffer for immediate starts)
    if start_time > current_time + 5:
        return False
    
    # Only update if end_time is at least 5 seconds in the future
    # This prevents updating competitions that have just ended
    if end_time <= current_time - 5:
        return False
    
    return True


def calculate_player_stats(player: Dict, live_member: Dict) -> Dict:
    """Calculate player statistics based on live data"""
    try:
        typed = float(live_member.get('typed', 0))
        secs = float(live_member.get('secs', 0))
        errs = float(live_member.get('errs', 0))
    except (ValueError, TypeError):
        typed, secs, errs = 0, 0, 0
    
    starting_races = player.get('starting-races', player.get('starting_races', 0))
    ending_races = live_member.get('played', 0)
    total_races = ending_races - starting_races
    
    starting_typed = player.get('starting-typed', player.get('starting_typed', 0))
    starting_secs = player.get('starting-secs', player.get('starting_secs', 0))
    starting_errs = player.get('starting-errs', player.get('starting_errs', 0))
    
    typed_delta = typed - starting_typed
    secs_delta = secs - starting_secs
    errs_delta = errs - starting_errs
    
    if total_races > 0 and secs_delta > 0 and typed_delta > 0:
        wpm = (typed_delta / 5.0) / secs_delta * 60
        accuracy = 100 - ((errs_delta / typed_delta) * 100)
        points = total_races * (100 + (wpm / 2)) * (accuracy / 100)
    else:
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
    """Update competition with latest team data - supports cross-comp"""
    if not should_update_competition(data):
        return data
    
    old_data = copy.deepcopy(data)
    other = data.get('other', {})
    players = data.get('players', [])
    
    # Determine teams (support both old and new format)
    competition_type = other.get('competition_type', 'team')
    if competition_type == 'cross':
        team_tags = other.get('teams', [])
    else:
        team_tags = [other.get('team', '')]
    
    # Quick end check
    if round(time.time()) >= other.get('endcomptime', 0):
        return data
    
    # Fetch all teams data
    all_live_members = {}
    for team_tag in team_tags:
        if team_tag:
            team_info = fetch_team_data(team_tag)
            if team_info and 'results' in team_info:
                team_data = team_info['results']
                for member in team_data.get('members', []):
                    all_live_members[member['username']] = {
                        **member,
                        'team_tag': team_tag
                    }
    
    if not all_live_members and team_tags:
        return data
    
    # Update players
    updated_players = []
    existing_usernames = set()
    
    for player in players:
        username = player.get('username')
        existing_usernames.add(username)
        live_member = all_live_members.get(username)
        
        if live_member:
            stats = calculate_player_stats(player, live_member)
            updated_player = {
                **player,
                **stats,
                'still_in_team': True,
                'team_tag': live_member.get('team_tag', player.get('team_tag'))
            }
        else:
            updated_player = player.copy()
            updated_player['still_in_team'] = False
        
        updated_players.append(updated_player)
    
    # Add new members
    for username, live_member in all_live_members.items():
        if username not in existing_usernames:
            new_player = create_new_player_entry(live_member)
            new_player['team_tag'] = live_member.get('team_tag')
            updated_players.append(new_player)
    
    data['players'] = updated_players
    data['other']['last_update'] = time.time()
    
    # Save to database
    collection = db_client.db.team_comps
    db_client.update_array(collection, old_data, data)
    
    # Invalidate cache
    invalidate_comp_cache(data.get('compid'))
    
    return data


def create_new_player_entry(live_member: Dict) -> Dict:
    """Create a new player entry from live member data"""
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

def generate_comp_id() -> str:
    """Generate a unique competition ID"""
    import random
    import string
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))


# Add these functions to your competition_backend.py

def get_all_competitions():
    """Get all competitions from the database with creator info"""
    try:
        collection = dbclient.db.team_comps
        competitions = list(collection.find({}))
        
        # Format the competitions for display
        formatted_comps = []
        for comp in competitions:
            other = comp.get('other', {})
            formatted_comps.append({
                'comp_id': comp.get('compid'),
                'name': other.get('compname') or other.get('team') or 'Untitled Competition',
                'type': other.get('competition_type', 'team'),
                'teams': other.get('teams', []),
                'start_time': other.get('startcomptime'),
                'end_time': other.get('endcomptime'),
                'ended': other.get('ended', False),
                'author': other.get('author', 'Unknown'),
                'public': other.get('public', True),
                'player_count': len(comp.get('players', [])),
                'created_at': comp.get('created_at', other.get('startcomptime'))
            })
        
        # Sort by creation time (newest first)
        formatted_comps.sort(key=lambda x: x.get('created_at', 0), reverse=True)
        return formatted_comps
    except Exception as e:
        logging.error(f"Error getting all competitions: {e}")
        return []

def get_all_users_with_roles():
    """Get all users and their roles from the database"""
    try:
        # Get all users from your user database
        # This assumes you have a users collection
        collection = dbclient.db.users
        users = list(collection.find({}))
        
        formatted_users = []
        for user in users:
            formatted_users.append({
                'username': user.get('username'),
                'discord_id': user.get('discord_id'),
                'display_name': user.get('display_name', user.get('username')),
                'role': user.get('role', 'user'),  # 'user', 'staff', 'admin'
                'joined_at': user.get('created_at', user.get('joined_at')),
                'avatar': user.get('avatar'),
                'is_active': user.get('is_active', True)
            })
        
        return formatted_users
    except Exception as e:
        logging.error(f"Error getting users: {e}")
        return []

def update_user_role(discord_id, new_role):
    """Update a user's role"""
    try:
        collection = dbclient.db.users
        result = collection.update_one(
            {'discord_id': discord_id},
            {'$set': {'role': new_role}}
        )
        return result.modified_count > 0
    except Exception as e:
        logging.error(f"Error updating user role: {e}")
        return False

def get_user_role(discord_id):
    """Get a user's role"""
    try:
        collection = dbclient.db.users
        user = collection.find_one({'discord_id': discord_id})
        if user:
            return user.get('role', 'user')
        return 'user'
    except Exception as e:
        logging.error(f"Error getting user role: {e}")
        return 'user'


# Add these functions to your competition_backend.py

def add_bot_user(username, added_by=None):
    """Add a Nitro Type username as a bot to the bots collection"""
    try:
        collection = dbclient.db.bots
        
        # Check if bot already exists
        existing = collection.find_one({'username': username})
        if existing:
            return False, f"Bot '{username}' already exists"
        
        # Add bot
        bot_data = {
            'username': username,
            'added_by': added_by or 'system',
            'added_at': int(time.time()),
            'is_active': True
        }
        collection.insert_one(bot_data)
        return True, f"Bot '{username}' added successfully"
    except Exception as e:
        logging.error(f"Error adding bot: {e}")
        return False, str(e)

def remove_bot_user(username):
    """Remove a bot from the bots collection"""
    try:
        collection = dbclient.db.bots
        result = collection.delete_one({'username': username})
        if result.deleted_count > 0:
            return True, f"Bot '{username}' removed successfully"
        return False, f"Bot '{username}' not found"
    except Exception as e:
        logging.error(f"Error removing bot: {e}")
        return False, str(e)

def get_all_bots():
    """Get all bots from the bots collection"""
    try:
        collection = dbclient.db.bots
        bots = list(collection.find({}))
        
        # Format for display
        formatted_bots = []
        for bot in bots:
            formatted_bots.append({
                'username': bot.get('username'),
                'added_by': bot.get('added_by', 'Unknown'),
                'added_at': bot.get('added_at'),
                'is_active': bot.get('is_active', True)
            })
        
        # Sort by username
        formatted_bots.sort(key=lambda x: x.get('username', '').lower())
        return formatted_bots
    except Exception as e:
        logging.error(f"Error getting bots: {e}")
        return []

def is_bot(username):
    """Check if a username is a bot"""
    try:
        collection = dbclient.db.bots
        return collection.find_one({'username': username}) is not None
    except Exception as e:
        logging.error(f"Error checking bot: {e}")
        return False



def is_admin(username):
    """Check if a user is an admin"""
    # Only malakaii11 is admin
    return username and username.lower() == 'malakaii11'

def is_staff(discord_id):
    """Check if a user has staff role"""
    role = get_user_role(discord_id)
    return role in ['staff', 'admin']


def create_competition(
    compid: str,
    teams: Union[str, List[str]],
    startcomptime: Union[int, float],
    endcomptime: Union[int, float],
    user: str,
    no_data: bool = False,
    public: bool = False,
    description: str = None,
    competition_type: str = "team"
) -> Tuple[bool, str]:
    """Create a new competition - supports single and multiple teams"""
    db_client = DBClient()
    
    # Normalize teams to list
    if isinstance(teams, str):
        teams = [teams]
        competition_type = "team"
    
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
    
    # FIX: Validate that competition hasn't already ended
    # Validate that competition hasn't already ended (with 60 second buffer)
    current_time = time.time()
    if endcomptime <= current_time + 60:
        return False, 'Cannot create a competition that ends in less than 1 minute! Please choose a later end time.'
    
    # Validate start time is not too far in the past (more than 1 hour)
    # Allow start times up to 1 hour in the past, but log warning 
    if startcomptime < current_time - 3600:
        logger.warning(f"Creating competition with start time {startcomptime} which is more than 1 hour in the past")
        # Still allow it, but with a note in the response
    
    logger.info(f"Creating competition {compid}: start={startcomptime}, end={endcomptime}, now={current_time}")
    
    # Fetch all teams data
    teams_data = {}
    teams_info = {}
    
    for team_tag in teams:
        team_info = fetch_team_data(team_tag)
        if not team_info or 'results' not in team_info:
            return False, f"Team '{team_tag}' does not exist or cannot be accessed!"
        teams_data[team_tag.upper()] = team_info['results'].get('members', [])
        teams_info[team_tag.upper()] = team_info['results'].get('info', {})
    
    # Process description
    compdesc = description or "No description has been provided."
    if len(compdesc) > MAX_DESCRIPTION_LENGTH:
        compdesc = compdesc[:MAX_DESCRIPTION_LENGTH]
    
    # Build competition structure
    # FIX: Set 'ended' to False initially
    other = {
        "teams": [t.upper() for t in teams],
        "team": teams[0].upper() if competition_type == "team" else None,
        "competition_type": competition_type,
        "startcomptime": float(startcomptime),
        "endcomptime": float(endcomptime),
        "totalduration": total_duration,
        "author": user,
        "compdesc": compdesc,
        "public": public,
        "ended": False,  # Explicitly set to False
        "created_at": time.time(),
        "team_info": {}
    }
    
    # Store team metadata
    for team_tag, info in teams_info.items():
        other["team_info"][team_tag] = {
            "tagColor": info.get('tagColor', ''),
            "name": info.get('name', team_tag),
            "leagueTier": info.get('leagueTier')
        }
    
    competition = {
        "compid": str(compid),
        "players": [],
        "other": other
    }
    
    # Add players with team affiliation
    if not no_data:
        for team_tag, members in teams_data.items():
            for member in members:
                player_entry = create_new_player_entry(member)
                player_entry['team_tag'] = team_tag
                competition['players'].append(player_entry)
    
    # Save to database
    db_client.create_doc(db_client.db.team_comps, competition)
    logger.info(f"Created {competition_type} competition {compid} for teams: {', '.join(teams)}")
    
    return True, "Competition created successfully!"


# ==================== OPTIMIZED LEADERBOARD GENERATION ====================

def get_leaderboard(compid: str, category: str = "races", include_left: bool = False, group_by_team: bool = False) -> Union[List[Tuple], Dict]:
    """Generate leaderboard - OPTIMIZED with caching"""
    data = get_cached_comp_data(compid)
    if not data:
        return [] if not group_by_team else {}
    
    # Only update if needed (not too frequent)
    current_time = time.time()
    other = data.get('other', {})
    last_update = other.get('last_update', 0)
    end_time = other.get('endcomptime', 0)
    
    # Once the competition is clearly over, mark it ended in storage but keep
    # serving the last captured player stats instead of returning empty data.
    if current_time > end_time + 300:  # 5 minutes after end time
        if not other.get('ended', False):
            logger.info(f"Marking competition {compid} as ended from leaderboard check")
            data['other']['ended'] = True
            collection = dbclient.db.team_comps
            dbclient.update_array(collection, {'compid': compid}, data)
            invalidate_comp_cache(compid)
            other = data.get('other', {})
    
    # Update only every 60 seconds max for active comps
    # Only update if competition is actually active (not ended yet)
    if current_time - last_update > 60 and should_update_competition(data):
        db_client = DBClient()
        updated_data = update_competition(data, db_client)
        if updated_data != data:
            data = updated_data
        else:
            data['other']['last_update'] = current_time
    
    # Build leaderboard quickly
    leaderboard_data = []
    competition_type = data.get('other', {}).get('competition_type', 'team')
    team_info = data.get('other', {}).get('team_info', {})
    
    for user in data.get('players', []):
        still_in_team = user.get('still_in_team', True)
        
        if not include_left and not still_in_team:
            continue
        
        total_races = user.get('total-races', user.get('total_races', 0))
        wpm = round(float(user.get('wpm', 0)), 2)
        accuracy = round(float(user.get('accuracy', 0)), 2)
        
        points_value = user.get('points', 0)
        if isinstance(points_value, str):
            try:
                points_value = float(points_value.replace(',', ''))
            except:
                points_value = 0
        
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
        
        team_tag = user.get('team_tag', '')
        team_color = team_info.get(team_tag, {}).get('tagColor', 'f97316') if competition_type == 'cross' else ''
        
        leaderboard_data.append({
            'username': user.get('username', '').lower(),
            'display': user.get('display', user.get('username', 'Unknown')),
            'category_value': category_value,
            'total_races': total_races,
            'points': points_value,
            'wpm': wpm,
            'accuracy': accuracy,
            'title': user.get('title', ''),
            'membership': user.get('membership', 'basic'),
            'still_in_team': still_in_team,
            'team_tag': team_tag,
            'team_color': team_color,
            'carID': user.get('carID', 0),
            'carHueAngle': user.get('carHueAngle', 0)
        })
    
    if group_by_team and competition_type == 'cross':
        # Group by team
        teams_dict = {}
        for item in leaderboard_data:
            team = item['team_tag'] or "Unknown"
            if team not in teams_dict:
                teams_dict[team] = []
            teams_dict[team].append(item)
        
        # Sort and add ranks within team
        for team in teams_dict:
            teams_dict[team].sort(key=lambda x: x['category_value'], reverse=True)
            for idx, member in enumerate(teams_dict[team], 1):
                member['team_rank'] = idx
        
        # Calculate team totals
        team_stats = {}
        for team, members in teams_dict.items():
            team_stats[team] = {
                'total_races': sum(m['total_races'] for m in members),
                'total_points': sum(m['points'] for m in members),
                'avg_wpm': sum(m['wpm'] for m in members) / len(members) if members else 0,
                'avg_accuracy': sum(m['accuracy'] for m in members) / len(members) if members else 0,
                'member_count': len(members),
                'members': members,
                'team_color': team_info.get(team, {}).get('tagColor', 'f97316')
            }
        
        return team_stats
    
    # Sort overall
    leaderboard_data.sort(key=lambda x: x['category_value'], reverse=True)
    
    # Convert to tuple format for template
    result = []
    for idx, item in enumerate(leaderboard_data, 1):
        result.append((
            idx,
            item['username'],
            item['display'],
            (item['total_races'], f"{item['points']:,.0f}", item['wpm'], item['accuracy']),
            item['title'],
            item['membership'],
            item['still_in_team'],
            item['team_tag'],
            item['team_color'],
            item['carID'],
            item['carHueAngle']
        ))
    
    return result


def calculate_points(races: int, wpm: float, accuracy: float) -> float:
    """Calculate competition points"""
    return races * (100 + (wpm / 2)) * (accuracy / 100) if races > 0 else 0


# ==================== OPTIMIZED CAR MANAGEMENT ====================

def get_all_cars() -> Dict:
    """Fetch car data with long cache"""
    global car_cache, car_cache_time
    
    now = time.time()
    if car_cache and (now - car_cache_time) < CAR_CACHE_DURATION:
        return car_cache
    
    try:
        import requests
        url = 'https://www.nitrotype.com/index/d8dad03537419610ef21782a075dde2d94c465c61266-1266/bootstrap.js'
        response = requests.get(url, timeout=10)
        
        if response.status_code == 200:
            pattern = r'(\[\{\"id\"\:\d+,\"carID\":\d+.*\]\])(?:,\[\"P)'
            match = re.search(pattern, response.text)
            
            if match:
                car_data_str = '{"list": ' + ''.join(list(match.group(1))[:-1]) + '}'
                car_cache = json.loads(car_data_str)
                car_cache_time = now
                return car_cache
    except Exception as e:
        logger.error(f"Error fetching car data: {e}")
    
    return {"list": []}


def get_car_image(car_id: int, hue_angle: int = 0) -> str:
    """Get car image URL - cached"""
    try:
        car_data = get_all_cars()
        for car in car_data.get('list', []):
            if int(car_id) in [car.get('carID'), car.get('id')]:
                car_image = car.get('options', {}).get('smallSrc', DEFAULT_CAR_PATH)
                
                if hue_angle and hue_angle != 0:
                    car_image = car_image.replace('/cars/', '/cars/painted/')
                    car_image = car_image.replace('.png', f'_{hue_angle}.png')
                
                return car_image
    except Exception:
        pass
    
    return DEFAULT_CAR_PATH


# ==================== COMPETITION QUERIES ====================

def get_competition_summary(comp_id: str) -> Optional[Dict]:
    """Get competition summary - OPTIMIZED"""
    data = get_cached_comp_data(comp_id)
    if not data:
        return None
    
    players = data.get('players', [])
    other = data.get('other', {})
    
    active_players = [p for p in players if p.get('still_in_team', True)]
    total_races = sum(p.get('total-races', p.get('total_races', 0)) for p in active_players)
    total_points = sum(float(p.get('points', 0)) for p in active_players)
    
    if active_players:
        avg_wpm = sum(p.get('wpm', 0) for p in active_players) / len(active_players)
        avg_accuracy = sum(p.get('accuracy', 0) for p in active_players) / len(active_players)
    else:
        avg_wpm = 0
        avg_accuracy = 0
    
    current_time = time.time()
    start_time = other.get('startcomptime', 0)
    end_time = other.get('endcomptime', 0)
    
    competition_type = other.get('competition_type', 'team')
    teams = other.get('teams', [other.get('team', '')]) if competition_type == 'cross' else [other.get('team', '')]
    
    # Get primary team info for display
    primary_team = teams[0] if teams else ''
    team_info = other.get('team_info', {}).get(primary_team, {})
    
    return {
        'comp_id': data.get('compid'),
        'competition_type': competition_type,
        'teams': teams,
        'team_tag': other.get('team'),
        'team_name': team_info.get('name', primary_team),
        'team_tag_color': team_info.get('tagColor', 'ff9900'),
        'league_tier': team_info.get('leagueTier'),
        'description': other.get('compdesc'),
        'total_members': len(players),
        'active_members': len(active_players),
        'total_races': total_races,
        'total_points': round(total_points, 2),
        'avg_wpm': round(avg_wpm, 2),
        'avg_accuracy': round(avg_accuracy, 2),
        'is_active': start_time <= current_time <= end_time and not other.get('ended', False),
        'is_scheduled': start_time > current_time,
        'is_completed': end_time < current_time or other.get('ended', False),
        'start_time': start_time,
        'end_time': end_time,
        'duration_hours': int((end_time - start_time) / 3600) if end_time and start_time else 0
    }


def get_competition(comp_id: str) -> Optional[Dict]:
    """Wrapper for backward compatibility"""
    return get_cached_comp_data(comp_id)


def get_active_competitions(team_tag: str = None, limit: int = 20) -> List[Dict]:
    """Get active competitions - OPTIMIZED"""
    all_comps = get_all_comps(limit=limit * 2)  # Get extra to filter
    current_time = time.time()
    
    active = []
    for comp in all_comps:
        if len(active) >= limit:
            break
        other = comp.get('other', {})
        start_time = other.get('startcomptime', 0)
        end_time = other.get('endcomptime', 0)
        
        # FIX: Only include if between start and end, and not ended
        if start_time <= current_time <= end_time and not other.get('ended', False):
            if team_tag is None or team_tag.upper() in [t.upper() for t in other.get('teams', [other.get('team', '')])]:
                active.append(comp)
    
    return active


# ==================== TIME UTILITIES ====================

def format_duration(seconds: float) -> str:
    """Format seconds into human-readable duration"""
    seconds = int(seconds)
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    minutes = (seconds % 3600) // 60
    
    if days > 0:
        return f"{days}d {hours}h"
    elif hours > 0:
        return f"{hours}h {minutes}m"
    else:
        return f"{minutes}m"


def get_time_remaining(timestamp: float) -> str:
    """Get formatted time remaining"""
    remaining = timestamp - time.time()
    if remaining <= 0:
        return "Ended"
    return format_duration(remaining)


# ==================== COMPETITION MANAGEMENT ====================

def delete_competition(comp_id: str, session_data: Dict = None) -> bool:
    """Delete a competition"""
    data, _ = get_comp_data(comp_id)
    if not data:
        return False
    
    if session_data:
        creator = str(data.get('other', {}).get('author', ''))
        session_user = str(session_data.get('username', ''))
        session_id = str(session_data.get('userid', ''))
        
        if creator != session_user and creator != session_id:
            return False
    
    result = dbclient.db.team_comps.delete_one({'compid': str(comp_id)})
    invalidate_comp_cache(comp_id)
    return result.deleted_count > 0


# ==================== BACKGROUND TASK ====================

def background_updater():
    """Background task to update active competitions - runs every 5 minutes"""
    while True:
        try:
            logger.info("Running competition background update...")
            # Get only competitions that are not explicitly ended
            comps = get_all_comps({'other.ended': {'$ne': True}})
            
            comp_count = 0
            for comp in comps:
                current_time = time.time()
                end_time = comp.get('other', {}).get('endcomptime', 0)
                start_time = comp.get('other', {}).get('startcomptime', 0)
                competition_type = comp.get('other', {}).get('competition_type', 'team')
                
                # Only update if competition is active (started and not ended)
                # Add 60 second buffer to prevent race conditions
                if start_time <= current_time < end_time:
                    comp_count += 1
                    update_competition(comp, dbclient)
                    if competition_type == 'season':
                        logger.info(f"[SEASON] Updated season competition: {comp.get('compid')}")
                # Mark as ended only when current time passes end time by at least 60 seconds
                # This prevents premature ending due to timing issues
                elif current_time >= (end_time + 60) and not comp.get('other', {}).get('ended', False):
                    logger.info(f"Marking competition {comp.get('compid')} as ended (ended at {datetime.fromtimestamp(end_time)}, now {datetime.fromtimestamp(current_time)})")
                    comp['other']['ended'] = True
                    collection = dbclient.db.team_comps
                    dbclient.update_array(collection, {'compid': comp['compid']}, comp)
                    invalidate_comp_cache(comp.get('compid'))
                # Log scheduled competitions
                elif start_time > current_time:
                    logger.debug(f"Competition {comp.get('compid')} is scheduled for {datetime.fromtimestamp(start_time)}")
            
            logger.info(f"Competition update complete: updated {comp_count} active competitions")
        except Exception as e:
            logger.error(f"Error in background updater: {e}")
        
        time.sleep(300)  # 5 minutes

# ==================== SEASON FUNCTIONS ====================

def fetch_current_season_info() -> Dict[str, Any]:
    """Fetch current season info from NitroType bootstrap"""
    try:
        import requests
        import re
        
        url = "https://www.nitrotype.com/index/nitrotype/bootstrap.js"
        response = requests.get(url, timeout=10, headers={
            'User-Agent': 'Mozilla/5.0 (compatible; SeasonTracker/1.0)'
        })
        
        if response.status_code != 200:
            return {"name": "The Elite", "start": None, "end": None, "id": None}
        
        content = response.text
        
        # Extract NTBOOTSTRAP data
        start_match = re.search(r'function NTBOOTSTRAP\(\)\{\s*var data = (\[)', content)
        if not start_match:
            return {"name": "The Elite", "start": None, "end": None, "id": None}
        
        start_pos = start_match.start(1)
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
                        data_str = content[start_pos:i+1]
                        try:
                            data_array = json.loads(data_str)
                            for item in data_array:
                                if item[0] == 'ACTIVE_SEASONS':
                                    active_seasons = item[1] if len(item) > 1 else []
                                    if active_seasons and len(active_seasons) > 0:
                                        season = active_seasons[0]
                                        return {
                                            "name": season.get('name', 'The Elite'),
                                            "start": season.get('startStamp'),
                                            "end": season.get('endStamp'),
                                            "id": season.get('id')
                                        }
                            break
                        except json.JSONDecodeError:
                            break
        return {"name": "The Elite", "start": None, "end": None, "id": None}
    except Exception as e:
        logger.error(f"Error fetching season info: {e}")
        return {"name": "The Elite", "start": None, "end": None, "id": None}


def get_active_season() -> Optional[Dict]:
    """Get or create the current season competition"""
    season_info = fetch_current_season_info()
    
    if not season_info.get('start') or not season_info.get('end'):
        return None
    
    # Check if season competition already exists
    season_comp_id = f"season_{season_info.get('id', 'current')}"
    existing_season = get_cached_comp_data(season_comp_id)
    
    if existing_season:
        return existing_season
    
    return None


def create_season_competition(teams: List[str], banner_image: str = None) -> Tuple[bool, str, str]:
    """Create a season competition with auto-detected start/end times"""
    season_info = fetch_current_season_info()
    
    if not season_info.get('start') or not season_info.get('end'):
        return False, "Could not fetch season info from NitroType", None
    
    comp_id = f"season_{season_info.get('id', int(time.time()))}"
    
    # Check if already exists
    existing = get_cached_comp_data(comp_id)
    if existing:
        return False, f"Season competition already exists! Current season: {season_info.get('name')}", comp_id
    
    start_time = season_info.get('start')
    end_time = season_info.get('end')
    
    # Calculate duration in hours
    duration_hours = (end_time - start_time) / 3600
    
    # Create description with season info
    description = f"🏆 {season_info.get('name')} Season Competition 🏆\n\nTrack your team's progress throughout the {season_info.get('name')} season. Stats are tracked from the moment you join until season end."
    
    if banner_image:
        description += f"\n\n[SEASON_BANNER:{banner_image}]"
    
    # Create the competition
    success, message = create_competition(
        compid=comp_id,
        teams=teams,
        startcomptime=start_time,
        endcomptime=end_time,
        user="system",
        no_data=False,
        public=True,
        description=description,
        competition_type="cross" if len(teams) > 1 else "team"
    )
    
    if success:
        return True, f"Season '{season_info.get('name')}' created successfully!", comp_id
    else:
        return False, message, None


def add_teams_to_season(season_comp_id: str, team_tags: List[str]) -> Tuple[bool, str]:
    """Add teams to an existing season competition"""
    season = get_cached_comp_data(season_comp_id)
    if not season:
        return False, "Season competition not found"
    
    # Check if season has ended
    current_time = time.time()
    end_time = season.get('other', {}).get('endcomptime', 0)
    if current_time >= end_time:
        return False, "Season has already ended"
    
    # Get current teams in season
    other = season.get('other', {})
    existing_teams = set(other.get('teams', []))
    new_teams = [t.upper() for t in team_tags if t.upper() not in existing_teams]
    
    if not new_teams:
        return False, "All teams already in season"
    
    # Fetch data for new teams and add players
    for team_tag in new_teams:
        team_info = fetch_team_data(team_tag)
        if not team_info or 'results' not in team_info:
            return False, f"Team '{team_tag}' does not exist!"
        
        # Add team to the list
        other['teams'].append(team_tag)
        if other.get('competition_type') == 'team' and len(other['teams']) > 1:
            other['competition_type'] = 'cross'
        
        # Add team info
        if 'team_info' not in other:
            other['team_info'] = {}
        info = team_info['results'].get('info', {})
        other['team_info'][team_tag] = {
            "tagColor": info.get('tagColor', ''),
            "name": info.get('name', team_tag),
            "leagueTier": info.get('leagueTier')
        }
        
        # Add players (with starting stats captured NOW)
        members = team_info['results'].get('members', [])
        for member in members:
            # Check if player already exists
            existing_player = next((p for p in season.get('players', []) if p.get('username') == member.get('username')), None)
            if not existing_player:
                new_player = create_new_player_entry(member)
                new_player['team_tag'] = team_tag
                season['players'].append(new_player)
    
    season['other'] = other
    season['other']['last_update'] = time.time()
    
    # Save to database
    dbclient.update_array(dbclient.db.team_comps, {'compid': season_comp_id}, season)
    invalidate_comp_cache(season_comp_id)
    
    return True, f"Added {len(new_teams)} teams to season: {', '.join(new_teams)}"


def get_season_banner(season_comp_id: str) -> Optional[str]:
    """Extract banner image URL from season description"""
    season = get_cached_comp_data(season_comp_id)
    if not season:
        return None
    
    description = season.get('other', {}).get('compdesc', '')
    match = re.search(r'\[SEASON_BANNER:(.*?)\]', description)
    if match:
        return match.group(1)
    return None


def update_season_banner(season_comp_id: str, banner_url: str) -> bool:
    """Update season banner image in description"""
    season = get_cached_comp_data(season_comp_id)
    if not season:
        return False
    
    description = season.get('other', {}).get('compdesc', '')
    # Remove existing banner tag
    description = re.sub(r'\[SEASON_BANNER:.*?\]', '', description)
    # Add new banner tag
    if banner_url:
        description += f"\n\n[SEASON_BANNER:{banner_url}]"
    
    season['other']['compdesc'] = description.strip()
    dbclient.update_array(dbclient.db.team_comps, {'compid': season_comp_id}, season)
    invalidate_comp_cache(season_comp_id)
    return True

def start_live_updater() -> threading.Thread:
    """Start the background updater thread"""
    thread = threading.Thread(target=background_updater, daemon=True)
    thread.start()
    return thread