import os
import json
import random
import string
import threading
import time
import logging
from datetime import datetime
from typing import Optional, Dict, List, Any, Tuple

# ============= CONFIGURATION =============
COMPETITIONS_FILE = 'competitions.json'
TEAM_DATA_FILE = 'team_data.json'  # Matches your app.py's DB_FILE
DEFAULT_SNAPSHOT_INTERVAL = 60  # seconds
MAX_DESCRIPTION_LENGTH = 256
MIN_DURATION_HOURS = 1
MAX_DURATION_HOURS = 720  # 30 days

# Setup logging (will use same format as app.py)
logger = logging.getLogger(__name__)

# ============= HELPER FUNCTIONS =============

def generate_comp_id(existing_ids: set, custom_id: Optional[str] = None) -> str:
    """
    Generate unique competition ID, optionally using custom ID.
    Supports special types: daily, weekly, monthly
    """
    if custom_id:
        # Allow special competition types to be reused
        special_types = ['daily', 'weekly', 'monthly']
        is_special = any(custom_id.endswith(special) for special in special_types)
        
        if custom_id not in existing_ids or is_special:
            return custom_id
        else:
            logger.warning(f"Custom ID '{custom_id}' already exists, generating random ID")
    
    # Generate random 10-digit ID
    while True:
        comp_id = ''.join(random.choices(string.digits, k=10))
        if comp_id not in existing_ids:
            return comp_id

def validate_team_exists(team_tag: str, team_data: Dict) -> bool:
    """Check if team exists in the tracked data"""
    return team_tag in team_data.get('teams', {})

def get_raw_stats(member_data: Dict) -> Dict[str, float]:
    """Extract raw typing statistics from member data"""
    if 'stats' in member_data and member_data['stats']:
        for stat in member_data['stats']:
            if isinstance(stat, dict) and stat.get('board') == 'alltime':
                return {
                    'typed': float(stat.get('typed', 0)),
                    'secs': float(stat.get('secs', 0)),
                    'errs': float(stat.get('errs', 0))
                }
    return {
        'typed': float(member_data.get('typed', 0)),
        'secs': float(member_data.get('secs', 0)),
        'errs': float(member_data.get('errs', 0))
    }

def calculate_competition_stats(
    start_snapshot: Dict,
    end_snapshot: Dict,
    is_new_member: bool = False
) -> Dict[str, Any]:
    """
    Calculate statistics between two snapshots.
    Matches the calculation logic in app.py for consistency.
    """
    try:
        # Get race counts
        if is_new_member:
            current_races = int(end_snapshot.get('racesPlayed', 0))
            delta_races = current_races
        else:
            start_races = int(start_snapshot.get('racesPlayed', 0))
            current_races = int(end_snapshot.get('racesPlayed', 0))
            delta_races = max(0, current_races - start_races)
        
        # Get raw typing stats
        end_raw = get_raw_stats(end_snapshot)
        
        if is_new_member:
            start_raw = {'typed': 0, 'secs': 0, 'errs': 0}
        else:
            start_raw = get_raw_stats(start_snapshot)
        
        delta_typed = max(0.0, end_raw['typed'] - start_raw['typed'])
        delta_secs = max(0.0, end_raw['secs'] - start_raw['secs'])
        delta_errs = max(0.0, end_raw['errs'] - start_raw['errs'])
        
        # Calculate WPM and Accuracy (matches app.py logic)
        if delta_secs > 0 and delta_typed > 0:
            wpm = round((delta_typed / 5.0) / (delta_secs / 60.0), 2)
            accuracy = round(100.0 - ((delta_errs / delta_typed) * 100.0), 2)
            accuracy = max(0.0, min(100.0, accuracy))
        else:
            wpm = 0.0
            accuracy = 100.0 if delta_races == 0 else 0.0
        
        # Calculate points using same formula as app.py
        # points = races × (100 + WPM/2) × (accuracy/100)
        points = round(delta_races * (100 + (wpm / 2.0)) * (accuracy / 100.0), 2)
        
        return {
            'races': delta_races,
            'wpm': wpm,
            'accuracy': accuracy,
            'points': points
        }
    
    except Exception as e:
        logger.error(f"Error calculating stats: {e}")
        return {
            'races': 0,
            'wpm': 0.0,
            'accuracy': 0.0,
            'points': 0
        }

def format_competition_time(comp: Dict) -> Dict[str, Any]:
    """Format competition times for display"""
    now = time.time()
    start = comp['start_time']
    end = comp['end_time']
    
    return {
        'start_time_formatted': datetime.fromtimestamp(start).strftime('%Y-%m-%d %H:%M:%S'),
        'end_time_formatted': datetime.fromtimestamp(end).strftime('%Y-%m-%d %H:%M:%S'),
        'time_until_start': max(0, int(start - now)) if start > now else 0,
        'time_remaining': max(0, int(end - now)) if end > now else 0,
        'is_active': comp['active'],
        'is_scheduled': start > now,
        'is_completed': end < now
    }

# ============= FILE OPERATIONS =============

def load_competitions() -> List[Dict]:
    """Load competitions from file with error handling"""
    if not os.path.exists(COMPETITIONS_FILE):
        return []
    try:
        with open(COMPETITIONS_FILE, 'r') as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        logger.error(f"Error decoding competitions JSON: {e}")
        return []
    except Exception as e:
        logger.error(f"Error loading competitions: {e}")
        return []

def save_competitions(comps: List[Dict]) -> bool:
    """Save competitions to file with error handling"""
    try:
        with open(COMPETITIONS_FILE, 'w') as f:
            json.dump(comps, f, indent=2)
        return True
    except Exception as e:
        logger.error(f"Error saving competitions: {e}")
        return False

# ============= COMPETITION CRUD OPERATIONS =============

def create_competition(
    team_tag: str,
    duration_hours: int,
    comp_id: Optional[str] = None,
    description: Optional[str] = None,
    public: bool = True,
    start_time: Optional[float] = None,
    author: Optional[str] = None,
    no_data: bool = False
) -> Optional[Dict]:
    """
    Create a new competition with baseline snapshot capture.
    
    Args:
        team_tag: Team tag/name
        duration_hours: Duration in hours (1-720)
        comp_id: Optional custom competition ID
        description: Competition description (max 256 chars)
        public: Whether competition is public
        start_time: Unix timestamp for start time (default: now)
        author: Creator username or ID
        no_data: If True, don't capture baseline (for testing)
    
    Returns:
        Competition data dict or None if failed
    """
    try:
        # Validate duration
        if duration_hours < MIN_DURATION_HOURS:
            logger.error(f"Duration {duration_hours}h is below minimum {MIN_DURATION_HOURS}h")
            return None
        
        if duration_hours > MAX_DURATION_HOURS:
            logger.error(f"Duration {duration_hours}h exceeds maximum {MAX_DURATION_HOURS}h")
            return None
        
        # Load existing competitions
        comps = load_competitions()
        existing_ids = {c['comp_id'] for c in comps}
        
        # Generate competition ID
        final_comp_id = generate_comp_id(existing_ids, comp_id)
        
        # Validate description length
        if description and len(description) > MAX_DESCRIPTION_LENGTH:
            description = description[:MAX_DESCRIPTION_LENGTH]
            logger.warning(f"Description truncated to {MAX_DESCRIPTION_LENGTH} characters")
        
        # Set timestamps
        now = time.time()
        start_timestamp = start_time if start_time else now
        end_timestamp = start_timestamp + (duration_hours * 3600)
        
        # Validate start time is not in the distant past (more than 1 hour ago)
        if start_timestamp < now - 3600:
            logger.error("Start time cannot be more than 1 hour in the past")
            return None
        
        # Create competition structure
        competition = {
            'comp_id': final_comp_id,
            'team_tag': team_tag.upper(),
            'duration_hours': duration_hours,
            'start_time': start_timestamp,
            'end_time': end_timestamp,
            'active': start_timestamp <= now,  # Active if start time is now or in past
            'public': public,
            'description': description or "No description provided",
            'author': author,
            'created_at': now,
            'results': {
                'members': [],
                'snapshot_count': 0,
                'first_snapshot': None,
                'last_snapshot': None,
                'status': 'no_data',
                'baseline_captured': False
            }
        }
        
        # Capture baseline snapshot if not in no_data mode
        if not no_data and os.path.exists(TEAM_DATA_FILE):
            try:
                with open(TEAM_DATA_FILE, 'r') as f:
                    team_data = json.load(f)
                
                if team_tag.upper() in team_data.get('teams', {}):
                    team_info = team_data['teams'][team_tag.upper()]
                    snapshots = team_info.get('snapshots', [])
                    
                    # Find the most recent snapshot before or at start time
                    baseline_snapshot = None
                    for snapshot in reversed(snapshots):
                        if snapshot['timestamp'] <= start_timestamp:
                            baseline_snapshot = snapshot
                            break
                    
                    if baseline_snapshot:
                        # Capture baseline data for all team members
                        members = []
                        for member in baseline_snapshot.get('members', []):
                            member_data = {
                                'userID': member.get('userID'),
                                'username': member.get('username'),
                                'displayName': member.get('displayName'),
                                'role': member.get('role'),
                                'carID': member.get('carID'),
                                'carHueAngle': member.get('carHueAngle'),
                                'title': member.get('title'),
                                'membership': member.get('membership'),
                                'start_races': int(member.get('racesPlayed', 0)),
                                'start_typed': float(member.get('typed', 0)),
                                'start_secs': float(member.get('secs', 0)),
                                'start_errs': float(member.get('errs', 0)),
                                # Current stats (will be updated during competition)
                                'races': 0,
                                'wpm': 0.0,
                                'accuracy': 0.0,
                                'points': 0,
                                'lastActivity': member.get('lastActivity', None),
                                'still_in_team': True
                            }
                            members.append(member_data)
                        
                        competition['results'] = {
                            'members': members,
                            'snapshot_count': 1,
                            'first_snapshot': baseline_snapshot['timestamp'],
                            'last_snapshot': baseline_snapshot['timestamp'],
                            'status': 'active' if competition['active'] else 'scheduled',
                            'baseline_captured': True
                        }
                        logger.info(f"Captured baseline for {len(members)} members from {datetime.fromtimestamp(baseline_snapshot['timestamp'])}")
                    else:
                        logger.warning(f"No baseline snapshot found for team {team_tag} before start time")
                        competition['results']['status'] = 'pending_baseline'
                else:
                    logger.warning(f"Team {team_tag} not found in tracked data")
                    competition['results']['status'] = 'pending_baseline'
            except Exception as e:
                logger.error(f"Error capturing baseline: {e}")
                competition['results']['status'] = 'pending_baseline'
        else:
            if no_data:
                logger.info(f"Creating competition {final_comp_id} without baseline (no_data mode)")
            else:
                logger.warning(f"No team data available for {team_tag}, creating empty competition")
        
        # Add to competitions list
        comps.append(competition)
        
        if save_competitions(comps):
            logger.info(f"Created competition {final_comp_id} for team {team_tag} ({duration_hours} hours)")
            if not competition['active']:
                logger.info(f"Competition scheduled to start at {datetime.fromtimestamp(start_timestamp)}")
            return competition
        else:
            return None
    
    except Exception as e:
        logger.error(f"Error creating competition: {e}")
        return None

def update_competitions() -> bool:
    """Update all active competitions with latest tracker data"""
    comps = load_competitions()
    if not comps:
        return False
    
    if not os.path.exists(TEAM_DATA_FILE):
        return False
    
    try:
        with open(TEAM_DATA_FILE, 'r') as f:
            team_data = json.load(f)
    except Exception as e:
        logger.error(f"Error loading team data: {e}")
        return False
    
    now = time.time()
    updated = False
    
    for comp in comps:
        # Check if scheduled competition should become active
        if not comp['active'] and comp['start_time'] <= now:
            comp['active'] = True
            updated = True
            
            # Update status if baseline was captured
            if comp['results'].get('baseline_captured'):
                comp['results']['status'] = 'active'
                updated = True
                logger.info(f"Scheduled competition {comp['comp_id']} is now active")
        
        # Skip inactive competitions (future or completed)
        if not comp['active']:
            continue
        
        team_tag = comp['team_tag']
        if team_tag not in team_data.get('teams', {}):
            continue
        
        team_info = team_data['teams'][team_tag]
        snapshots = team_info.get('snapshots', [])
        
        # Filter snapshots for competition period
        start_ts = comp['start_time']
        end_ts = comp['end_time']
        relevant_snapshots = [s for s in snapshots if start_ts <= s['timestamp'] <= end_ts]
        
        # Handle competition with baseline capture
        if comp['results'].get('baseline_captured') and comp['results']['members']:
            baseline_members = {m['userID']: m for m in comp['results']['members']}
            
            if relevant_snapshots:
                latest_snapshot = relevant_snapshots[-1]
                latest_members = {m['userID']: m for m in latest_snapshot.get('members', [])}
                
                leaderboard = []
                
                # Process existing members
                for user_id, baseline_member in baseline_members.items():
                    current_member = latest_members.get(user_id)
                    
                    if not current_member:
                        # Member left the team during competition
                        leaderboard.append({
                            'userID': user_id,
                            'username': baseline_member.get('username'),
                            'displayName': baseline_member.get('displayName'),
                            'role': baseline_member.get('role'),
                            'carID': baseline_member.get('carID'),
                            'carHueAngle': baseline_member.get('carHueAngle'),
                            'title': baseline_member.get('title'),
                            'membership': baseline_member.get('membership'),
                            'races': 0,
                            'wpm': 0.0,
                            'accuracy': 0.0,
                            'points': 0,
                            'still_in_team': False,
                            'lastActivity': baseline_member.get('lastActivity', None),
                            'rank': 0
                        })
                        continue
                    
                    # Calculate stats between baseline and current
                    stats = calculate_competition_stats(baseline_member, current_member)
                    
                    leaderboard.append({
                        'userID': user_id,
                        'username': current_member.get('username'),
                        'displayName': current_member.get('displayName'),
                        'role': current_member.get('role'),
                        'carID': current_member.get('carID'),
                        'carHueAngle': current_member.get('carHueAngle'),
                        'title': current_member.get('title'),
                        'membership': current_member.get('membership'),
                        'races': stats['races'],
                        'wpm': stats['wpm'],
                        'accuracy': stats['accuracy'],
                        'points': stats['points'],
                        'still_in_team': True,
                        'lastActivity': current_member.get('lastActivity', None),
                        'rank': 0
                    })
                
                # Add new members who joined after competition started
                for user_id, current_member in latest_members.items():
                    if user_id not in baseline_members:
                        stats = calculate_competition_stats({}, current_member, is_new_member=True)
                        leaderboard.append({
                            'userID': user_id,
                            'username': current_member.get('username'),
                            'displayName': current_member.get('displayName'),
                            'role': current_member.get('role'),
                            'carID': current_member.get('carID'),
                            'carHueAngle': current_member.get('carHueAngle'),
                            'title': current_member.get('title'),
                            'membership': current_member.get('membership'),
                            'races': stats['races'],
                            'wpm': stats['wpm'],
                            'accuracy': stats['accuracy'],
                            'points': stats['points'],
                            'still_in_team': True,
                            'lastActivity': current_member.get('lastActivity', None),
                            'joined_during_comp': True,
                            'rank': 0
                        })
                
                # Sort by points (descending) and assign ranks
                leaderboard.sort(key=lambda x: x['points'], reverse=True)
                for i, row in enumerate(leaderboard):
                    row['rank'] = i + 1
                
                # Determine if there's any activity
                has_activity = any(m['races'] > 0 or m['points'] > 0 for m in leaderboard)
                
                comp['results'].update({
                    'members': leaderboard,
                    'snapshot_count': len(relevant_snapshots),
                    'last_snapshot': latest_snapshot['timestamp'],
                    'status': 'active' if has_activity else 'initial'
                })
                updated = True
        
        # Check if competition has ended
        if comp['active'] and now >= comp['end_time']:
            comp['active'] = False
            if comp['results']:
                comp['results']['status'] = 'completed'
            updated = True
            logger.info(f"Competition {comp['comp_id']} has completed")
    
    if updated:
        save_competitions(comps)
        active_count = sum(1 for c in comps if c['active'])
        logger.info(f"Updated {active_count} active competitions")
        return True
    
    return False

def get_competition(comp_id: str) -> Optional[Dict]:
    """Get competition by ID"""
    comps = load_competitions()
    for comp in comps:
        if comp['comp_id'] == comp_id:
            return comp
    return None

def get_active_competitions(team_tag: Optional[str] = None) -> List[Dict]:
    """Get active competitions, optionally filtered by team"""
    comps = load_competitions()
    active = [c for c in comps if c['active']]
    if team_tag:
        active = [c for c in active if c['team_tag'].upper() == team_tag.upper()]
    return active

def get_scheduled_competitions(team_tag: Optional[str] = None) -> List[Dict]:
    """Get scheduled (future) competitions"""
    comps = load_competitions()
    now = time.time()
    scheduled = [c for c in comps if not c['active'] and c['start_time'] > now]
    if team_tag:
        scheduled = [c for c in scheduled if c['team_tag'].upper() == team_tag.upper()]
    return scheduled

def get_completed_competitions(team_tag: Optional[str] = None, limit: int = 50) -> List[Dict]:
    """Get completed competitions, most recent first"""
    comps = load_competitions()
    now = time.time()
    completed = [c for c in comps if not c['active'] and c['end_time'] < now]
    completed.sort(key=lambda x: x['end_time'], reverse=True)
    if team_tag:
        completed = [c for c in completed if c['team_tag'].upper() == team_tag.upper()]
    return completed[:limit]

def delete_competition(comp_id: str) -> bool:
    """Delete a competition"""
    comps = load_competitions()
    filtered = [c for c in comps if c['comp_id'] != comp_id]
    if len(filtered) != len(comps):
        if save_competitions(filtered):
            logger.info(f"Deleted competition {comp_id}")
            return True
    return False

def update_competition_description(comp_id: str, description: str) -> bool:
    """Update competition description"""
    comps = load_competitions()
    for comp in comps:
        if comp['comp_id'] == comp_id:
            if len(description) > MAX_DESCRIPTION_LENGTH:
                description = description[:MAX_DESCRIPTION_LENGTH]
            comp['description'] = description
            if save_competitions(comps):
                logger.info(f"Updated description for competition {comp_id}")
                return True
    return False

def get_competition_summary(comp_id: str) -> Optional[Dict]:
    """Get a summary of competition results"""
    comp = get_competition(comp_id)
    if not comp:
        return None
    
    members = comp['results'].get('members', [])
    total_races = sum(m.get('races', 0) for m in members)
    total_points = sum(m.get('points', 0) for m in members)
    active_members = sum(1 for m in members if m.get('still_in_team', True))
    
    # Get top 3 performers
    sorted_members = sorted(members, key=lambda x: x.get('points', 0), reverse=True)
    top_three = sorted_members[:3] if sorted_members else []
    
    return {
        'comp_id': comp['comp_id'],
        'team_tag': comp['team_tag'],
        'duration_hours': comp.get('duration_hours'),
        'description': comp.get('description', 'No description'),
        'total_members': len(members),
        'active_members': active_members,
        'total_races': total_races,
        'total_points': round(total_points, 2),
        'top_performers': [
            {
                'rank': i + 1,
                'username': m.get('username'),
                'displayName': m.get('displayName'),
                'races': m.get('races', 0),
                'points': m.get('points', 0)
            }
            for i, m in enumerate(top_three)
        ],
        **format_competition_time(comp)
    }

# ============= BACKGROUND THREAD =============

def start_competition_updater(interval: int = DEFAULT_SNAPSHOT_INTERVAL) -> threading.Thread:
    """Start background thread to update competitions periodically"""
    def updater():
        logger.info("Competition updater thread started")
        while True:
            try:
                update_competitions()
            except Exception as e:
                logger.error(f"Error in competition updater: {e}")
            time.sleep(interval)
    
    thread = threading.Thread(target=updater, daemon=True, name="CompetitionUpdater")
    thread.start()
    return thread

# ============= MIGRATION FUNCTION =============

def migrate_old_competitions():
    """
    Migrate old format competitions to new format with baseline tracking.
    Run this once when upgrading from old version.
    """
    comps = load_competitions()
    migrated = 0
    
    for comp in comps:
        # Add duration_hours if missing (default to 48 for backward compatibility)
        if 'duration_hours' not in comp:
            if 'end_time' in comp and 'start_time' in comp:
                duration_seconds = comp['end_time'] - comp['start_time']
                comp['duration_hours'] = round(duration_seconds / 3600, 1)
            else:
                comp['duration_hours'] = 48
            migrated += 1
        
        # Add baseline_captured flag if missing
        if 'results' in comp and 'baseline_captured' not in comp['results']:
            comp['results']['baseline_captured'] = False
            migrated += 1
    
    if migrated > 0:
        save_competitions(comps)
        logger.info(f"Migrated {migrated} competitions to new format")
    
    return migrated