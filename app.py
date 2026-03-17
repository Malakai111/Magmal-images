from utils import fetch_team_data_from_api
import random
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
import threading
import time
from datetime import datetime, timedelta
import logging
import json
import os
from zoneinfo import ZoneInfo
from collections import defaultdict
from dateutil.relativedelta import relativedelta
# Competition backend integration
from competition_backend import (
    create_competition,
    get_active_competitions,
    get_competition,
    start_competition_updater,
    load_competitions,
    update_competitions,
    delete_competition
)

app = Flask(__name__)
app.secret_key = 'your_secret_key_here'

# Configuration
CHECK_INTERVAL = 600  # 10 minutes in seconds
START_MINUTE_OFFSET = 1  # Start at x:01
DB_FILE = 'team_data.json'

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('team_tracker.log'),
        logging.StreamHandler()
    ]
)

# ==================== PERIOD ENUMERATION FUNCTIONS ====================

def enumerate_daily_periods(snapshots, tz=ZoneInfo("America/Chicago")):
    """Generate list of available daily periods based on snapshot data"""
    if not snapshots:
        return []
    
    # Find the range of days covered by snapshots
    timestamps = [datetime.fromtimestamp(s["timestamp"], tz) for s in snapshots]
    min_dt = min(timestamps)
    max_dt = max(timestamps)
    
    # Daily periods start at 9:00am
    periods = []
    cur = min_dt.replace(hour=9, minute=0, second=0, microsecond=0)
    
    # Adjust if first snapshot is before the first period start
    if min_dt < cur:
        cur -= timedelta(days=1)
    
    # Generate periods until we reach max_dt
    while cur <= max_dt:
        period_end = cur + timedelta(days=1)
        label = cur.strftime("%Y-%m-%d")
        periods.append({
            "label": label,
            "start": int(cur.timestamp()),
            "end": int(period_end.timestamp())
        })
        cur += timedelta(days=1)
    
    # Return only the last 7 periods, or all if less than 7
    return periods[-7:] if len(periods) > 7 else periods

def enumerate_weekly_periods(snapshots, tz=ZoneInfo("America/Chicago")):
    """Generate list of available weekly periods based on snapshot data"""
    if not snapshots:
        return []
    
    timestamps = [datetime.fromtimestamp(s["timestamp"], tz) for s in snapshots]
    min_dt = min(timestamps)
    max_dt = max(timestamps)
    
    # Weekly periods start at Monday 9:00am
    cur = min_dt.replace(hour=9, minute=0, second=0, microsecond=0)
    # Find the most recent Monday
    days_since_monday = cur.weekday()
    cur -= timedelta(days=days_since_monday)
    
    # Adjust if first snapshot is before the first period start
    if min_dt < cur:
        cur -= timedelta(weeks=1)
    
    periods = []
    while cur <= max_dt:
        period_end = cur + timedelta(weeks=1)
        label = f"{cur.strftime('%Y-%m-%d')} to {(period_end - timedelta(days=1)).strftime('%Y-%m-%d')}"
        periods.append({
            "label": label,
            "start": int(cur.timestamp()),
            "end": int(period_end.timestamp())
        })
        cur += timedelta(weeks=1)
    
    # Return only the last 7 periods, or all if less than 7
    return periods[-7:] if len(periods) > 7 else periods

def enumerate_monthly_periods(snapshots, tz=ZoneInfo("America/Chicago")):
    """Generate list of available monthly periods based on snapshot data"""
    if not snapshots:
        return []
    
    timestamps = [datetime.fromtimestamp(s["timestamp"], tz) for s in snapshots]
    min_dt = min(timestamps)
    max_dt = max(timestamps)
    
    # Monthly periods start at 9:00am on the 1st
    cur = min_dt.replace(day=1, hour=9, minute=0, second=0, microsecond=0)
    
    # Adjust if first snapshot is before the first period start
    if min_dt < cur:
        cur -= relativedelta(months=1)
        cur = cur.replace(day=1)
    
    periods = []
    while cur <= max_dt:
        next_month = cur + relativedelta(months=1)
        period_end = next_month
        label = cur.strftime("%B %Y")
        periods.append({
            "label": label,
            "start": int(cur.timestamp()),
            "end": int(next_month.timestamp())
        })
        cur = next_month
    
    # Return only the last 7 periods, or all if less than 7
    return periods[-7:] if len(periods) > 7 else periods

@app.route('/api/team/<tag>/periods/<period_type>', methods=['GET'])
def get_available_periods(tag, period_type):
    """Return available periods (daily, weekly, monthly) for dropdowns"""
    tag = tag.upper()
    db = tracker.load_database()
    if not db or tag not in db["teams"]:
        return jsonify({"error": "No data available", "periods": []}), 404
    
    snapshots = db["teams"][tag].get("snapshots", [])
    if not snapshots:
        return jsonify({"periods": []})
    
    if period_type == "daily":
        periods = enumerate_daily_periods(snapshots)
    elif period_type == "weekly":
        periods = enumerate_weekly_periods(snapshots)
    elif period_type == "monthly":
        periods = enumerate_monthly_periods(snapshots)
    else:
        return jsonify({"error": "Invalid period type"}), 400
    
    return jsonify({"periods": periods})

# ==================== TRACKER CLASS ====================
class TeamTracker:
    def __init__(self, db_file=DB_FILE):
        self.db_file = db_file
        self.initialize_database()
        self.running = False
        self.cache = None
        self.tracked_teams = set()
        self.started_at = time.time()
    
    def initialize_database(self):
        """Create database file if it doesn't exist"""
        if not os.path.exists(self.db_file):
            initial_data = {
                "metadata": {
                    "created_at": int(time.time()),
                    "last_update": None
                },
                "teams": {}  # Store data for multiple teams by tag
            }
            self.save_database(initial_data)
            logging.info(f"Created new database file: {self.db_file}")
    
    def load_database(self):
        # Always reload from disk to avoid stale cache after restart
        self.cache = None
        try:
            with open(self.db_file, 'r') as f:
                self.cache = json.load(f)
                return self.cache
        except (FileNotFoundError, json.JSONDecodeError) as e:
            logging.error(f"Failed to load database: {e}")
            return None
    
    def save_database(self, data):
        temp_file = self.db_file + ".tmp"
        with open(temp_file, 'w') as f:
            json.dump(data, f, indent=2)
        os.replace(temp_file, self.db_file)
        # Clear cache after save to force reload on next read
        self.cache = None
    
    def fetch_team_data(self, tag):
        """Fetch team data from API"""
        return fetch_team_data_from_api(tag)
    
    def process_snapshot(self, tag, data):
        """Process and store a data snapshot for a specific team"""
        if not data:
            return
        
        timestamp = int(time.time())
        snapshot = {
            "timestamp": timestamp,
            "datetime": datetime.fromtimestamp(timestamp).isoformat(),
            "info": data.get("info"),
            "members": data.get("members", []),
            "stats": data.get("stats", []),
            "season": data.get("season", [])
        }
        
        db = self.load_database()
        if not db:
            logging.error("Failed to load database")
            return
        
        # Initialize team data if not exists
        if tag not in db["teams"]:
            db["teams"][tag] = {
                "info": data.get("info"),
                "snapshots": [],
                "member_history": {},
                "stats_history": []
            }
        
        team_data = db["teams"][tag]
        
        # Add snapshot (keep ALL snapshots)
        team_data["snapshots"].append(snapshot)
        
        # Update member history
        self.update_member_history(team_data, data.get("members", []), timestamp)
        
        # Update stats history
        self.update_stats_history(team_data, data.get("stats", []), timestamp)
        
        # Update team info
        team_data["info"] = data.get("info")
        
        db["metadata"]["last_update"] = timestamp
        self.save_database(db)
        
        logging.info(f"[{tag}] Snapshot #{len(team_data['snapshots'])} saved at {snapshot['datetime']}")
        
        # Check for significant changes
        self.check_changes(team_data, snapshot, tag)
        
        return snapshot
    
    def update_member_history(self, team_data, members, timestamp):
        """Track member statistics over time"""
        for member in members:
            user_id = str(member["userID"])
            if user_id not in team_data["member_history"]:
                team_data["member_history"][user_id] = {
                    "username": member["username"],
                    "displayName": member["displayName"],
                    "joinDate": member.get("joinStamp"),
                    "history": []
                }
            
            # Find daily stats if available
            daily_stats = None
            if "stats" in member and member["stats"]:
                daily_stats = next(
                    (s for s in member.get("stats", []) if isinstance(s, dict) and s.get("board") == "daily"),
                    None
                )
            
            history_entry = {
                "timestamp": timestamp,
                "datetime": datetime.fromtimestamp(timestamp).isoformat(),
                "racesPlayed": member.get("racesPlayed"),
                "avgSpeed": member.get("avgSpeed"),
                "lastLogin": member.get("lastLogin"),
                "role": member.get("role"),
                "status": member.get("status"),
                "highestSpeed": member.get("highestSpeed")
            }
            
            # Add daily stats if available
            if daily_stats:
                history_entry.update({
                    "daily_played": daily_stats.get("played"),
                    "daily_typed": daily_stats.get("typed"),
                    "daily_secs": daily_stats.get("secs"),
                    "daily_errs": daily_stats.get("errs")
                })
            
            team_data["member_history"][user_id]["history"].append(history_entry)
    
    def update_stats_history(self, team_data, stats, timestamp):
        """Track team statistics over time"""
        team_stats = {
            "timestamp": timestamp,
            "datetime": datetime.fromtimestamp(timestamp).isoformat(),
            "daily": {},
            "alltime": {}
        }
        
        for stat in stats:
            board = stat.get("board")
            if board in ["daily", "alltime"]:
                team_stats[board] = {
                    "typed": stat.get("typed"),
                    "secs": stat.get("secs"),
                    "played": stat.get("played"),
                    "errs": stat.get("errs")
                }
        
        team_data["stats_history"].append(team_stats)
    
    def check_changes(self, team_data, current_snapshot, tag):
        """Check for significant changes since last snapshot"""
        if len(team_data["snapshots"]) < 2:
            return
        
        previous = team_data["snapshots"][-2]
        current = current_snapshot
        
        # Check for member changes
        prev_members = {m["userID"]: m for m in previous.get("members", [])}
        curr_members = {m["userID"]: m for m in current.get("members", [])}
        
        new_members = set(curr_members.keys()) - set(prev_members.keys())
        left_members = set(prev_members.keys()) - set(curr_members.keys())
        
        if new_members:
            for user_id in new_members:
                member = curr_members[user_id]
                logging.info(f"[{tag}] NEW MEMBER: {member['username']} ({member['displayName']}) joined the team")
        
        if left_members:
            for user_id in left_members:
                member = prev_members[user_id]
                logging.info(f"[{tag}] MEMBER LEFT: {member['username']} ({member['displayName']}) left the team")
    
    def track_team(self, tag):
        """Start tracking a specific team"""
        self.tracked_teams.add(tag.upper())
        logging.info(f"Now tracking team: {tag}")
        
        # Fetch immediately
        data = self.fetch_team_data(tag)
        if data and 'results' in data:
            self.process_snapshot(tag, data['results'])
        elif data:
            self.process_snapshot(tag, data)
    
    def run_tracker(self):
        """Main loop to run the tracker for all tracked teams"""
        self.running = True
        logging.info(f"Starting tracker. Check interval: {CHECK_INTERVAL} seconds")
        
        while self.running:
            try:
                # Calculate next run time (x:01)
                now = datetime.now()
                next_run = now.replace(minute=now.minute, second=1, microsecond=0)
                
                # If current minute is past :01, schedule for next hour
                if now.second > 1:
                    next_run += timedelta(minutes=1)
                
                # Calculate sleep time
                sleep_seconds = (next_run - now).total_seconds()
                
                if sleep_seconds > 0 and self.tracked_teams:
                    logging.info(f"Next check at {next_run.strftime('%H:%M:%S')}")
                    time.sleep(sleep_seconds)
                
                # Fetch and process data for all tracked teams
                if self.tracked_teams:
                    for tag in self.tracked_teams:
                        try:
                            data = self.fetch_team_data(tag)
                            if data and 'results' in data:
                                self.process_snapshot(tag, data['results'])
                            elif data:
                                self.process_snapshot(tag, data)
                            else:
                                logging.warning(f"[{tag}] Failed to fetch team data")
                            time.sleep(2)  # Small delay between API calls
                        except Exception as e:
                            logging.error(f"[{tag}] Error fetching data: {e}")
                
                # Update competitions immediately after tracker runs
                try:
                    update_competitions()
                    logging.debug("Competitions updated after tracker run")
                except Exception as e:
                    logging.error(f"Error updating competitions after tracker: {e}")
                
                # Wait for next cycle
                time.sleep(max(0, CHECK_INTERVAL - 5))
                
            except KeyboardInterrupt:
                logging.info("Tracker stopped by user")
                self.running = False
                break
            except Exception as e:
                logging.error(f"Error in main loop: {e}")
                time.sleep(60)  # Wait a minute before retrying

# Initialize tracker
tracker = TeamTracker()

# ==================== API ROUTES ====================

@app.route("/api/status")
def tracker_status():
    return jsonify({
        "tracked_teams": list(tracker.tracked_teams),
        "running": tracker.running,
        "check_interval": CHECK_INTERVAL
    })

@app.route('/api/team/<tag>/current', methods=['GET'])
def get_current_team(tag):
    """Get current team data"""
    tag = tag.upper()
    db = tracker.load_database()
    if not db or tag not in db["teams"] or not db["teams"][tag]["snapshots"]:
        return jsonify({"error": "No data available"}), 404
    
    return jsonify({
        "status": "OK",
        "data": db["teams"][tag]["snapshots"][-1]
    })

@app.route('/api/team/<tag>/trackers/<period>', methods=['GET'])
def get_tracker_data(tag, period):
    tag = tag.upper()
    
    # Get optional start timestamp from query parameter
    start_ts = request.args.get('start', type=int)
    
    db = tracker.load_database()
    if not db or tag not in db["teams"]:
        return jsonify({"error": "No data available"}), 404

    team_data = db["teams"][tag]
    snapshots = team_data.get("snapshots", [])

    if not snapshots:
        return jsonify({"error": "No snapshots available"}), 404
 
    # Use America/Chicago for NitroType daily reset
    now = datetime.now(ZoneInfo("America/Chicago"))

    # Handle different period types
    if period == "daily":
        if start_ts:
            start = datetime.fromtimestamp(start_ts, ZoneInfo("America/Chicago"))
        else:
            daily_reset = now.replace(hour=9, minute=0, second=0, microsecond=0)
            if now < daily_reset:
                daily_reset -= timedelta(days=1)
            start = daily_reset
    elif period == "weekly":
        if start_ts:
            start = datetime.fromtimestamp(start_ts, ZoneInfo("America/Chicago"))
        else:
            # Weekly starts at the daily reset (9:00am America/Chicago) on Monday
            days_since_monday = now.weekday()  # 0=Monday
            week_start_date = (now - timedelta(days=days_since_monday)).replace(hour=9, minute=0, second=0, microsecond=0)
            if now < week_start_date:
                week_start_date -= timedelta(days=7)
            start = week_start_date
    elif period == "monthly":
        if start_ts:
            start = datetime.fromtimestamp(start_ts, ZoneInfo("America/Chicago"))
        else:
            # Monthly starts at the daily reset (9:00am) on the 1st of the month
            month_start_date = now.replace(day=1, hour=9, minute=0, second=0, microsecond=0)
            if now < month_start_date:
                # If before the 1st 9am, go to previous month
                prev_month = (now.replace(day=1) - timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
                month_start_date = prev_month.replace(day=1)
            start = month_start_date
    elif period == "season":
        if start_ts:
            start = datetime.fromtimestamp(start_ts, ZoneInfo("America/Chicago"))
        else:
            start = datetime.fromtimestamp(snapshots[0]["timestamp"])
    elif period == "60min":  # Last 60 minutes
        start = now - timedelta(minutes=60)
    elif period == "24hrs":  # Last 24 hours
        start = now - timedelta(hours=24)
    else:
        return jsonify({"error": "Invalid period"}), 400
    
    start_ts = start.timestamp()
    end_ts = start_ts + get_period_duration(period, start)

    relevant_snapshots = [
        s for s in snapshots if start_ts <= s["timestamp"] <= end_ts
    ]

    # Handle case with no snapshots in period
    if len(relevant_snapshots) == 0:
        return jsonify({
            "status": "OK",
            "data": [],
            "message": "No snapshots in this period yet",
            "snapshot_count": 0
        })

    # Get the baseline and latest stats
    first_snapshot = relevant_snapshots[0]
    latest_snapshot = relevant_snapshots[-1]

    # If we only have one snapshot, we can't calculate deltas
    if len(relevant_snapshots) == 1:
        leaderboard = []
        for member in latest_snapshot.get("members", []):
            leaderboard.append({
                "userID": member.get("userID"),
                "username": member.get("username"),
                "displayName": member.get("displayName"),
                "role": member.get("role"),
                "carID": member.get("carID"),
                "carHueAngle": member.get("carHueAngle"),
                "title": member.get("title"),
                "membership": member.get("membership"),
                "races": 0,
                "wpm": 0.0,
                "accuracy": 0.0,
                "points": 0,
                "lastActivity": member.get("lastActivity", None)
            })
        
        # Sort by display name for consistent ordering
        leaderboard.sort(key=lambda x: x['displayName'] or x['username'])
        for i, row in enumerate(leaderboard):
            row['rank'] = i + 1
            
        return jsonify({
            "status": "OK", 
            "period": period,
            "snapshot_count": 1,
            "data": leaderboard,
            "message": "Initial snapshot - waiting for next update to show activity"
        })

    # We have at least 2 snapshots - calculate deltas normally
    first_members = {m["userID"]: m for m in first_snapshot.get("members", [])}
    last_members = {m["userID"]: m for m in latest_snapshot.get("members", [])}

    leaderboard = []

    # For each member in the latest snapshot
    for user_id, member in last_members.items():
        old = first_members.get(user_id)
        if not old:
            # Member joined during this period - skip for now
            continue
        
        # Get lifetime stats from both snapshots
        current_races = int(member.get("racesPlayed", 0))
        starting_races = int(old.get("racesPlayed", 0))
        
        def get_raw_stats(member_data):
            if "stats" in member_data and member_data["stats"]:
                for stat in member_data["stats"]:
                    if isinstance(stat, dict) and stat.get("board") == "alltime":
                        return {
                            "typed": float(stat.get("typed", 0)),
                            "secs": float(stat.get("secs", 0)),
                            "errs": float(stat.get("errs", 0))
                        }
            return {
                "typed": float(member_data.get("typed", 0)),
                "secs": float(member_data.get("secs", 0)),
                "errs": float(member_data.get("errs", 0))
            }
        
        current_raw = get_raw_stats(member)
        starting_raw = get_raw_stats(old)
        
        # Calculate deltas for the period
        delta_races = max(0, current_races - starting_races)
        delta_typed = max(0.0, current_raw["typed"] - starting_raw["typed"])
        delta_secs = max(0.0, current_raw["secs"] - starting_raw["secs"])
        delta_errs = max(0.0, current_raw["errs"] - starting_raw["errs"])
        
        if delta_secs > 0 and delta_typed > 0:
            wpm = round((delta_typed / 5.0) / (delta_secs / 60.0), 2)
            accuracy = round(100.0 - ((delta_errs / delta_typed) * 100.0), 2)
            accuracy = max(0.0, min(100.0, accuracy))
        else:
            wpm = 0.0
            accuracy = 0.0
        
        points = round(delta_races * (100 + (wpm / 2.0)) * (accuracy / 100.0), 2)
        
        last_activity_val = member.get("lastActivity", None)

        leaderboard.append({
            "userID": user_id,
            "username": member.get("username"),
            "displayName": member.get("displayName"),
            "role": member.get("role"), 
            "carID": member.get("carID"),
            "carHueAngle": member.get("carHueAngle"),
            "title": member.get("title"),
            "membership": member.get("membership"),
            "races": delta_races,
            "wpm": wpm,
            "accuracy": accuracy,
            "points": points,
            "lastActivity": last_activity_val
        })
  
    # Sort by points descending
    leaderboard.sort(key=lambda x: x["points"], reverse=True)

    # Add ranks
    for i, row in enumerate(leaderboard):
        row["rank"] = i + 1

    return jsonify({
        "status": "OK", 
        "period": period,
        "snapshot_count": len(relevant_snapshots),
        "data": leaderboard
    })

def get_period_duration(period, start_date):
    """Get duration of a period in seconds"""
    if period == "daily":
        return 24 * 60 * 60
    elif period == "weekly":
        return 7 * 24 * 60 * 60
    elif period == "monthly":
        # Get next month start
        next_month = start_date + relativedelta(months=1)
        return int((next_month - start_date).total_seconds())
    elif period == "season":
        return float('inf')  # No end
    else:
        return 0

@app.route('/api/team/<tag>/member/<int:user_id>', methods=['GET'])
def get_member_history(tag, user_id):
    """Get history for a specific member"""
    tag = tag.upper()
    db = tracker.load_database()
    if not db or tag not in db["teams"]:
        return jsonify({"error": "No data available"}), 404
    
    member_data = db["teams"][tag]["member_history"].get(str(user_id))
    if not member_data:
        return jsonify({"error": "Member not found"}), 404
    
    return jsonify({
        "status": "OK",
        "data": member_data
    })

@app.route('/api/team/<tag>/stats/history', methods=['GET'])
def get_stats_history(tag):
    """Get team stats history"""
    tag = tag.upper()
    db = tracker.load_database()
    if not db or tag not in db["teams"]:
        return jsonify({"error": "No data available"}), 404
    
    return jsonify({
        "status": "OK",
        "data": db["teams"][tag]["stats_history"]
    })

@app.route('/api/team/<tag>/info', methods=['GET'])
def get_team_info(tag):
    """Get team info"""
    tag = tag.upper()
    db = tracker.load_database()
    if not db or tag not in db["teams"] or not db["teams"][tag]["snapshots"]:
        return jsonify({"error": "No data available"}), 404
    
    latest = db["teams"][tag]["snapshots"][-1]
    return jsonify({
        "status": "OK",
        "data": {
            "info": latest["info"],
            "metadata": {
                "total_snapshots": len(db["teams"][tag]["snapshots"]),
                "tracking_since": db["teams"][tag]["snapshots"][0]["datetime"]
            }
        }
    })

def process_period_data(snapshots, period):
    """Process snapshot data for a specific period"""
    if not snapshots:
        return [] 

    if period == "daily":
        # Use the latest snapshot for today
        latest_snapshot = max(snapshots, key=lambda s: s["timestamp"])
        leaderboard = []
        for member in latest_snapshot.get("members", []):
            races = 0
            wpm = 0
            accuracy = 0
            typed = 0
            secs = 0
            errs = 0
            for stat in member.get("stats", []):
                if stat.get("board") == "daily":
                    races = stat.get("played", 0)
                    typed = stat.get("typed", 0)
                    secs = stat.get("secs", 0)
                    errs = stat.get("errs", 0)
                    break
            wpm = ((typed * 60) / (5 * secs)) if secs else 0
            accuracy = ((typed - errs) / typed * 100) if typed else 0
            points = calculate_points(races, wpm, accuracy)
            leaderboard.append({
                "userID": member.get("userID"),
                "username": member.get("username"),
                "displayName": member.get("displayName"),
                "role": member.get("role"),
                "carID": member.get("carID"),
                "carHueAngle": member.get("carHueAngle"),
                "membership": member.get("membership"),
                "title": member.get("title"),
                "races": races,
                "wpm": round(wpm, 2),
                "accuracy": round(accuracy, 2),
                "points": points,
                "timestamp": latest_snapshot["timestamp"]
            })
        leaderboard.sort(key=lambda x: x["points"], reverse=True)
        for i, item in enumerate(leaderboard):
            item["rank"] = i + 1
        return leaderboard

    # Default: aggregate over period (weekly, monthly, season)
    member_stats = {}
    for snapshot in snapshots:
        for member in snapshot.get("members", []):
            user_id = member["userID"]
            stats = member_stats.setdefault(user_id, {
                "userID": user_id,
                "username": member.get("username"),
                "displayName": member.get("displayName"),
                "role": member.get("role"),
                "carID": member.get("carID"),
                "carHueAngle": member.get("carHueAngle"),
                "membership": member.get("membership"),
                "title": member.get("title"),
                "first_races": member.get("racesPlayed", 0),
                "last_races": member.get("racesPlayed", 0),
                "typed": 0,
                "secs": 0,
                "errs": 0,
                "peak_speed": 0
            })
            # Update last_races
            stats["last_races"] = member.get("racesPlayed", 0)
            # Sum typed, secs, errs if available (from stats or member)
            if member.get("stats"):
                for s in member["stats"]:
                    stats["typed"] += s.get("typed", 0)
                    stats["secs"] += s.get("secs", 0)
                    stats["errs"] += s.get("errs", 0)
            # Track peak speed
            if member.get("highestSpeed", 0) > stats["peak_speed"]:
                stats["peak_speed"] = member["highestSpeed"]

    leaderboard = []
    for user_id, stats in member_stats.items():
        races = stats["last_races"] - stats["first_races"]
        period_board = {
            "daily": "daily",
            "weekly": "weekly",
            "monthly": "monthly",
            "season": "season"
        }.get(period)
        typed = 0
        secs = 0
        errs = 0
        for stat in stats.get("stats", []):
            if stat.get("board") == period_board:
                typed = stat.get("typed", 0)
                secs = stat.get("secs", 0)
                errs = stat.get("errs", 0)
                break
        wpm = ((typed * 60) / (5 * secs)) if secs else 0
        accuracy = ((typed - errs) / typed * 100) if typed else 0
        points = calculate_points(races, wpm, accuracy)
        period_stats = {
            "userID": user_id,
            "username": stats["username"],
            "displayName": stats["displayName"],
            "role": stats["role"],
            "carID": stats["carID"],
            "carHueAngle": stats["carHueAngle"],
            "membership": stats["membership"],
            "title": stats["title"],
            "races": races,
            "wpm": round(wpm, 2),
            "accuracy": round(accuracy, 2),
            "points": int(points),
            "peak_speed": stats["peak_speed"]
        }
        leaderboard.append(period_stats)

    leaderboard.sort(key=lambda x: x["points"], reverse=True)
    for i, item in enumerate(leaderboard):
        item["rank"] = i + 1
    return leaderboard

def calculate_points(races, wpm, accuracy):
    """Calculate points using accuracy multiplier"""
    accuracy_multiplier = 1 + (accuracy / 200) - 0.02
    return int(races * wpm * accuracy_multiplier)

# ==================== EXISTING ROUTES ====================

@app.route('/')    
def landing_page(): 
    return render_template('index.html')  

@app.route('/competitions/<comp_id>')
def competition_view(comp_id):
    return render_template('competition_view.html', comp_id=comp_id)

# Dynamic leaderboard route for team tag
@app.route('/leaderboards/team/<tag>')
def team_leaderboard(tag):
    tag = tag.upper()
    leaderboard = []
    
    # Fetch team data
    team_data = fetch_team_data_from_api(tag)
    
    # Start tracking this team if not already tracked
    if tag not in tracker.tracked_teams:
        tracker.track_team(tag)
    
    if team_data and 'results' in team_data and 'members' in team_data['results']:
        # Get captain username if present
        captain_username = None
        if 'info' in team_data['results']:
            captain_username = team_data['results']['info'].get('captainUsername')
            
        for i, member in enumerate(team_data['results']['members'], 1):
            username = member.get('username', f'user{i}')
            role = member.get('role', 'member')
            
            # Determine if member is captain or officer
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
        # Fallback for when API fails - create dummy data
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

@app.route('/login', methods=['POST'])    
def login():
    username = request.form.get('username') 
    password = request.form.get('password') 
    
    # Debug print to see what's being received
    print(f"Login attempt - Username: {username}, Password: {password}")
    
    if username == 'username' and password == 'password':
        session['username'] = username
        return jsonify({'success': True, 'message': 'Logged in successfully'})
    else:
        return jsonify({'success': False, 'message': 'Invalid credentials'}), 401

@app.route('/login/', methods=['GET'])
def login_page():
    return render_template('login.html')

@app.route('/logout') 
def logout():
    session.pop('username', None)
    return redirect(url_for('landing_page'))

@app.route("/api/team/<tag>/snapshots/count")
def snapshot_count(tag):
    db = tracker.load_database()
    tag = tag.upper()

    if not db or "teams" not in db or tag not in db["teams"]:
        return {"count": 0}

    snapshots = db["teams"][tag].get("snapshots")
    if not isinstance(snapshots, list):
        return {"count": 0}

    return {
        "count": len(snapshots)
    }

# Debug route to check snapshots
@app.route('/debug/team/<tag>/snapshots')
def debug_snapshots(tag):
    tag = tag.upper()
    db = tracker.load_database()
    if not db or tag not in db.get('teams', {}):
        return jsonify({"error": "Team not found"})
    
    team_data = db['teams'][tag]
    snapshots = team_data.get('snapshots', [])
    
    return jsonify({
        "team": tag,
        "total_snapshots": len(snapshots),
        "snapshot_times": [s['datetime'] for s in snapshots[-10:]],  # Last 10 snapshots
        "tracking": tag in tracker.tracked_teams
    })

# ==================== COMPETITION ROUTES ====================
@app.route('/api/competition/<comp_id>', methods=['DELETE'])
def api_delete_competition(comp_id):
    """Delete a competition"""
    try:
        if delete_competition(comp_id):
            return jsonify({
                "status": "OK",
                "message": "Competition deleted"
            }) 
        else:
            return jsonify({
                "status": "ERROR",
                "error": "Competition not found"
            }), 404
    except Exception as e:
        logging.error(f"Error deleting competition: {e}") 
        return jsonify({
            "status": "ERROR",
            "error": str(e)
        }), 500


@app.route('/api/competitions', methods=['GET']) 
def api_get_competitions():
    """Get all competitions (active and ended)"""
    try:
        competitions = load_competitions()
        return jsonify({
            "status": "OK",
            "competitions": competitions
        })
    except Exception as e:
        logging.error(f"Error fetching competitions: {e}")
        return jsonify({
            "status": "ERROR",
            "error": str(e)
        }), 500

@app.route('/api/competition/create', methods=['POST'])
def api_create_competition():
    """Create a new competition"""
    try:
        data = request.json
        team_tag = data.get('team_tag')
        duration_hours = data.get('duration_hours', 48)
        
        if not team_tag:
            return jsonify({
                "status": "ERROR",
                "error": "Team tag is required"
            }), 400
        
        # Create the competition
        competition = create_competition(team_tag, duration_hours)
        
        if competition:
            return jsonify({
                "status": "OK",
                "message": "Competition created successfully",
                "competition": competition
            })
        else:
            return jsonify({
                "status": "ERROR",
                "error": "Failed to create competition"
            }), 500
            
    except Exception as e:
        logging.error(f"Error creating competition: {e}")
        return jsonify({
            "status": "ERROR",
            "error": str(e)
        }), 500

@app.route('/api/competition/<comp_id>', methods=['GET'])
def api_get_competition(comp_id):
    """Get specific competition details"""
    try:
        competition = get_competition(comp_id)
        if competition:
            return jsonify({
                "status": "OK",
                "competition": competition
            })
        else:
            return jsonify({
                "status": "ERROR",
                "error": "Competition not found"
            }), 404
    except Exception as e:
        logging.error(f"Error fetching competition: {e}")
        return jsonify({
            "status": "ERROR",
            "error": str(e)
        }), 500
 
# ==================== START TRACKER THREAD ====================
def start_tracker_thread():
    """Start the tracker in a background thread"""
    thread = threading.Thread(target=tracker.run_tracker, daemon=True) 
    thread.start()
    return thread
 
if __name__ == '__main__':   
    # Start the tracker in background
    start_tracker_thread()
    
    # Run Flask app
    app.run(host='0.0.0.0', port=8000, debug=True)