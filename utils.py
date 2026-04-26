import os  
import json    
import time
from collections import defaultdict
import datetime

def fetch_team_data_from_api(tag):  
    """Fetch team data from Nitrotype API""" 
    url = f"https://www.nitrotype.com/api/v2/teams/{tag}"
    response = os.popen(f'curl -s "{url}"').read()
     
    if not response.strip(): 
        return None  
     
    try:  
        data = json.loads(response)  
    except json.JSONDecodeError:   
        return None 
     
    return data if isinstance(data, dict) and data.get("status") == "OK" else None
    
    
def build_activity_history(member_snapshots, hours=24):
    """
    Given a list of member snapshots (each with 'lastActivity'),
    return an array of counts for each hour in the last `hours` hours.
    """ 
    now = int(time.time())
    hour_bins = [0] * hours
    for snap in member_snapshots:
        if 'lastActivity' in snap and snap['lastActivity']:
            diff = now - int(snap['lastActivity']) 
            bin_idx = hours - 1 - (diff // 3600)
            if 0 <= bin_idx < hours:
                hour_bins[bin_idx] += 1
    return hour_bins

def build_daily_race_history(member_snapshots):
    """
    Given a list of member snapshots (each with 'racesPlayed' and 'timestamp'),
    return an array of daily race counts for the member, one value per day.
    """
    daily_races = defaultdict(int)
    prev_races = None
    for snap in sorted(member_snapshots, key=lambda s: s['timestamp']):
        ts = snap['timestamp']
        day = datetime.datetime.utcfromtimestamp(ts).date()
        races = snap.get('racesPlayed', 0)
        if prev_races is not None:
            daily_races[day] += max(0, races - prev_races)
        prev_races = races
    days = sorted(daily_races.keys())
    return [daily_races[day] for day in days]

# Example usage:
# member.activityHistory = build_activity_history(member_snapshots, hours=24)
# member.raceHistory = build_daily_race_history(member_snapshots)