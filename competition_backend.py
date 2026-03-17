import os
import json
import random
import string
import threading
import time
import logging

COMPETITIONS_FILE = 'competitions.json'
TEAM_DATA_FILE = 'team_data.json'

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Helper to generate unique 10-digit comp ID
def generate_comp_id(existing_ids):
    while True:
        comp_id = ''.join(random.choices(string.digits, k=10))
        if comp_id not in existing_ids:
            return comp_id

# Load competitions from file
def load_competitions():
    if not os.path.exists(COMPETITIONS_FILE):
        return []
    try:
        with open(COMPETITIONS_FILE, 'r') as f:
            return json.load(f)
    except:
        return []

# Save competitions to file
def save_competitions(comps):
    with open(COMPETITIONS_FILE, 'w') as f:
        json.dump(comps, f, indent=2)

# Create a new competition for a tracked team
def create_competition(team_tag, duration_hours):
    comps = load_competitions()
    existing_ids = {c['comp_id'] for c in comps}
    comp_id = generate_comp_id(existing_ids)
    now = time.time()
    end_time = now + duration_hours * 3600
    comp = {
        'comp_id': comp_id,
        'team_tag': team_tag,
        'start_time': now,
        'end_time': end_time,
        'active': True,
        'duration_hours': duration_hours,
        'results': {
            'members': [],
            'snapshot_count': 0,
            'first_snapshot': None,
            'last_snapshot': None,
            'status': 'no_data'
        }
    }
    comps.append(comp) 
    save_competitions(comps)
    logging.info(f"Created competition {comp_id} for team {team_tag} ({duration_hours} hours)")
    return comp

# Update competitions with latest tracker data
def update_competitions():
    comps = load_competitions()
    if not os.path.exists(TEAM_DATA_FILE):
        return 
    
    try:
        with open(TEAM_DATA_FILE, 'r') as f:
            team_data = json.load(f)
    except:
        return
    
    now = time.time()
    updated = False
    
    for comp in comps:
        team_tag = comp['team_tag']
        if team_tag not in team_data.get('teams', {}):
            continue
            
        team_info = team_data['teams'][team_tag]
        snapshots = team_info.get('snapshots', [])
        
        # Filter snapshots for competition period
        start_ts = comp['start_time']
        end_ts = comp['end_time']
        relevant_snapshots = [s for s in snapshots if s['timestamp'] >= start_ts and s['timestamp'] <= end_ts]
        
        # Case 1: No snapshots yet
        if len(relevant_snapshots) == 0:
            comp['results'] = {
                'members': [],
                'snapshot_count': 0,
                'first_snapshot': None,
                'last_snapshot': None,
                'status': 'no_data'
            }
            updated = True
        
        # Case 2: Exactly 1 snapshot - show initial state with zeros
        elif len(relevant_snapshots) == 1:
            current_snapshot = relevant_snapshots[0]
            leaderboard = []
            for member in current_snapshot.get('members', []):
                leaderboard.append({
                    'userID': member.get('userID'),
                    'username': member.get('username'),
                    'displayName': member.get('displayName'),
                    'role': member.get('role'),
                    'carID': member.get('carID'),
                    'carHueAngle': member.get('carHueAngle'),
                    'title': member.get('title'),
                    'membership': member.get('membership'),
                    'races': 0,
                    'wpm': 0.0,
                    'accuracy': 0.0,
                    'points': 0,
                    'lastActivity': member.get('lastActivity', None)
                })
            
            # Sort by display name for consistent ordering
            leaderboard.sort(key=lambda x: x['displayName'] or x['username'])
            for i, row in enumerate(leaderboard):
                row['rank'] = i + 1
            
            comp['results'] = {
                'members': leaderboard,
                'snapshot_count': len(relevant_snapshots),
                'first_snapshot': relevant_snapshots[0]['timestamp'],
                'last_snapshot': relevant_snapshots[-1]['timestamp'],
                'status': 'initial'
            }
            updated = True
        
        # Case 3: 2 or more snapshots - calculate actual stats
        elif len(relevant_snapshots) >= 2:
            first_snapshot = relevant_snapshots[0]
            latest_snapshot = relevant_snapshots[-1]
            first_members = {m['userID']: m for m in first_snapshot.get('members', [])}
            last_members = {m['userID']: m for m in latest_snapshot.get('members', [])}
            
            leaderboard = []
            for user_id, member in last_members.items():
                old = first_members.get(user_id)
                if not old:
                    # Member joined after competition started - treat as new with zero base
                    current_races = int(member.get('racesPlayed', 0))
                    delta_races = current_races  # All races count since they joined
                    
                    def get_raw_stats(member_data):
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
                    
                    current_raw = get_raw_stats(member)
                    delta_typed = current_raw['typed']
                    delta_secs = current_raw['secs']
                    delta_errs = current_raw['errs']
                    
                    if delta_secs > 0 and delta_typed > 0:
                        wpm = round((delta_typed / 5.0) / (delta_secs / 60.0), 2)
                        accuracy = round(100.0 - ((delta_errs / delta_typed) * 100.0), 2)
                        accuracy = max(0.0, min(100.0, accuracy))
                    else:
                        wpm = 0.0
                        accuracy = 0.0
                    
                    points = round(delta_races * (100 + (wpm / 2.0)) * (accuracy / 100.0), 2)
                    
                else:
                    # Member was there from start
                    current_races = int(member.get('racesPlayed', 0))
                    starting_races = int(old.get('racesPlayed', 0))
                    
                    def get_raw_stats(member_data):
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
                    
                    current_raw = get_raw_stats(member)
                    starting_raw = get_raw_stats(old)
                    
                    delta_races = max(0, current_races - starting_races)
                    delta_typed = max(0.0, current_raw['typed'] - starting_raw['typed'])
                    delta_secs = max(0.0, current_raw['secs'] - starting_raw['secs'])
                    delta_errs = max(0.0, current_raw['errs'] - starting_raw['errs'])
                    
                    if delta_secs > 0 and delta_typed > 0:
                        wpm = round((delta_typed / 5.0) / (delta_secs / 60.0), 2)
                        accuracy = round(100.0 - ((delta_errs / delta_typed) * 100.0), 2)
                        accuracy = max(0.0, min(100.0, accuracy))
                    else:
                        wpm = 0.0
                        accuracy = 0.0
                    
                    points = round(delta_races * (100 + (wpm / 2.0)) * (accuracy / 100.0), 2)
                
                leaderboard.append({
                    'userID': user_id,
                    'username': member.get('username'),
                    'displayName': member.get('displayName'),
                    'role': member.get('role'),
                    'carID': member.get('carID'),
                    'carHueAngle': member.get('carHueAngle'),
                    'title': member.get('title'),
                    'membership': member.get('membership'),
                    'races': delta_races if 'delta_races' in locals() else 0,
                    'wpm': wpm if 'wpm' in locals() else 0.0,
                    'accuracy': accuracy if 'accuracy' in locals() else 0.0,
                    'points': points if 'points' in locals() else 0,
                    'lastActivity': member.get('lastActivity', None)
                })
            
            leaderboard.sort(key=lambda x: x['points'], reverse=True)
            for i, row in enumerate(leaderboard):
                row['rank'] = i + 1
            
            # Determine if there's any actual activity
            has_activity = any(m['races'] > 0 or m['wpm'] > 0 or m['points'] > 0 for m in leaderboard)
            
            comp['results'] = {
                'members': leaderboard,
                'snapshot_count': len(relevant_snapshots),
                'first_snapshot': relevant_snapshots[0]['timestamp'],
                'last_snapshot': relevant_snapshots[-1]['timestamp'],
                'status': 'active' if has_activity else 'initial'
            }
            updated = True
        
        # Check if competition has ended
        if comp['active'] and now >= comp['end_time']:
            comp['active'] = False
            if 'results' in comp and comp['results']:
                comp['results']['status'] = 'completed'
            updated = True
    
    if updated:
        save_competitions(comps)
        logging.info("Competitions updated")

# Background thread to update competitions
def start_competition_updater(interval=60):
    def updater():
        logging.info("Competition updater thread started")
        while True:
            try:
                update_competitions()
            except Exception as e:
                logging.error(f"Error in competition updater: {e}")
            time.sleep(interval)
    thread = threading.Thread(target=updater, daemon=True)
    thread.start()
    return thread

# API helpers
def get_active_competitions():
    comps = load_competitions()
    return [c for c in comps if c['active']]

def get_competition(comp_id):
    comps = load_competitions()
    for c in comps:
        if c['comp_id'] == comp_id:
            return c
    return None

def delete_competition(comp_id): 
    comps = load_competitions()
    filtered = [c for c in comps if c['comp_id'] != comp_id]
    if len(filtered) != len(comps):
        save_competitions(filtered)
        return True 
    return False