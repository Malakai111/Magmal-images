import time
from datetime import datetime
from typing import Dict, List, Any, Optional
from .competition_backend import (
    get_competition, 
    update_competition_live, 
    load_competitions, 
    save_competitions,
    get_leaderboard
)

def get_competition_view_data(comp_id: str, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
    """
    Prepare competition data for the view template - Database version
    """
    competition = get_competition(comp_id)
    if not competition:
        return None
    
    # Extract nested data
    other = competition.get('other', {})
    players = competition.get('players', [])
    
    now = time.time()
    start_time = other.get('startcomptime', 0)
    end_time = other.get('endcomptime', 0)
    ended = other.get('ended', False)
    
    # Determine status
    if ended or end_time < now:
        status = 'completed'
        is_active = False
    elif start_time > now:
        status = 'scheduled'
        is_active = False
    else:
        status = 'active'
        is_active = True
    
    # Refresh with live data if active and requested
    if force_refresh and is_active:
        competition = update_competition_live(competition)
        # Update local variables
        players = competition.get('players', [])
        other = competition.get('other', {})
        end_time = other.get('endcomptime', 0)
    
    # Process each player to standardize fields
    processed_players = []
    for player in players:
        # Skip players who left the team
        still_in_team = player.get('stillinteam', player.get('still_in_team', True))
        if not still_in_team:
            continue
            
        # Standardize field names - prefer hyphen format for consistency
        total_races = player.get('total-races', player.get('total_races', 0))
        wpm = round(float(player.get('wpm', 0)), 2)
        accuracy = round(float(player.get('accuracy', 100)), 2)
        points = float(player.get('points', 0))
        
        # Recalculate points if they're 0 but races exist
        if points == 0 and total_races > 0:
            points = total_races * (100 + (wpm / 2)) * (accuracy / 100)
        
        processed_player = {
            'username': player.get('username', 'Unknown'),
            'display': player.get('display', player.get('username', 'Unknown')),
            'total_races': total_races,
            'wpm': wpm,
            'accuracy': accuracy,
            'points': points,
            'title': player.get('title', ''),
            'still_in_team': still_in_team,
            'carID': player.get('carID', 0),
            'carHueAngle': player.get('carHueAngle', 0),
            'membership': player.get('membership', 'basic')
        }
        processed_players.append(processed_player)
    
    # Sort by points for main leaderboard
    players_sorted = sorted(processed_players, key=lambda x: x['points'], reverse=True)
    
    # Calculate stats
    total_participants = len(processed_players)
    total_races = sum(p['total_races'] for p in processed_players)
    avg_wpm = round(sum(p['wpm'] for p in processed_players) / total_participants, 1) if total_participants > 0 else 0
    total_points = round(sum(p['points'] for p in processed_players), 0)
    
    # Prepare leaderboard with ranks
    leaderboard = []
    for idx, player in enumerate(players_sorted, 1):
        leaderboard.append({
            'rank': idx,
            'username': player['username'],
            'displayName': player['display'],
            'team_tag': other.get('team', ''),
            'races': player['total_races'],
            'wpm': player['wpm'],
            'accuracy': player['accuracy'],
            'points': round(player['points'], 2),
            'title': player['title'],
            'still_in_team': player['still_in_team'],
            'carID': player['carID'],
            'carHueAngle': player['carHueAngle'],
            'membership': player['membership']
        })
    
    # Prepare sorted leaderboards for different categories
    leaderboards_by_category = {
        'points': sorted(leaderboard.copy(), key=lambda x: x['points'], reverse=True),
        'races': sorted(leaderboard.copy(), key=lambda x: x['races'], reverse=True),
        'speed': sorted(leaderboard.copy(), key=lambda x: x['wpm'], reverse=True),
        'accuracy': sorted(leaderboard.copy(), key=lambda x: x['accuracy'], reverse=True)
    }
    
    # Format times
    start_time_formatted = datetime.fromtimestamp(start_time).strftime('%b %d, %Y at %I:%M %p') if start_time else 'N/A'
    end_time_formatted = datetime.fromtimestamp(end_time).strftime('%b %d, %Y at %I:%M %p') if end_time else 'N/A'
    
    # Calculate duration in hours
    duration_seconds = end_time - start_time
    duration_hours = duration_seconds / 3600 if duration_seconds > 0 else 0
    
    return {
        'comp_id': competition.get('compid'),
        'team_tag': other.get('team'),
        'description': other.get('compdesc', 'No description provided'),
        'author': other.get('author', 'Unknown'),
        'created_at': other.get('created_at'),
        'start_time': start_time,
        'end_time': end_time,
        'start_time_formatted': start_time_formatted,
        'end_time_formatted': end_time_formatted,
        'status': status,
        'active': is_active,
        'public': other.get('public', True),
        'total_participants': total_participants,
        'total_races': total_races,
        'avg_wpm': avg_wpm,
        'total_points': int(total_points),
        'leaderboard': leaderboard,
        'leaderboards_by_category': leaderboards_by_category,
        'time_remaining': int(end_time - now) if status == 'active' and end_time > now else 0,
        'time_until_start': int(start_time - now) if status == 'scheduled' and start_time > now else 0,
        'last_updated': competition.get('last_updated', 0),
        'duration_hours': duration_hours
    }


def get_competitions_list_data(active_only: bool = False, team_tag: Optional[str] = None) -> List[Dict]:
    """Get list of competitions for display - Database version"""
    comps = load_competitions()
    now = time.time()
    
    competitions_list = []
    for comp in comps:
        other = comp.get('other', {})
        players = comp.get('players', [])
        
        comp_team_tag = other.get('team', '')
        
        # Filter by team tag if specified
        if team_tag and comp_team_tag.upper() != team_tag.upper():
            continue
        
        start_time = other.get('startcomptime', 0)
        end_time = other.get('endcomptime', 0)
        ended = other.get('ended', False)
        
        # Determine display status
        if ended or end_time < now:
            display_status = 'completed'
            is_active = False
        elif start_time > now:
            display_status = 'scheduled'
            is_active = False
        else:
            display_status = 'active'
            is_active = True
        
        # Filter by active_only if needed
        if active_only and not is_active:
            continue
        
        total_participants = len(players)
        total_points = sum(float(p.get('points', 0)) for p in players)
        
        competitions_list.append({
            'comp_id': comp.get('compid'),
            'team_tag': comp_team_tag,
            'description': other.get('compdesc', 'No description'),
            'author': other.get('author', 'Unknown'),
            'start_time': start_time,
            'end_time': end_time,
            'start_time_formatted': datetime.fromtimestamp(start_time).strftime('%b %d, %Y') if start_time else 'N/A',
            'end_time_formatted': datetime.fromtimestamp(end_time).strftime('%b %d, %Y') if end_time else 'N/A',
            'status': display_status,
            'active': is_active,
            'public': other.get('public', True),
            'total_participants': total_participants,
            'total_points': int(total_points),
            'duration_hours': other.get('totalduration', 0) / 3600 if other.get('totalduration') else 0
        })
    
    # Sort: active first, then scheduled, then completed
    status_order = {'active': 0, 'scheduled': 1, 'completed': 2}
    competitions_list.sort(key=lambda x: (status_order.get(x['status'], 3), -x.get('start_time', 0)))
    
    return competitions_list


def format_duration(seconds: int) -> str:
    """Format seconds into human-readable duration"""
    if seconds <= 0:
        return "Ended"
    
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    
    if days > 0:
        return f"{days}d {hours:02d}:{minutes:02d}:{secs:02d}"
    elif hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    else:
        return f"{minutes:02d}:{secs:02d}"