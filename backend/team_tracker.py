import os
import json
import time
import logging
from datetime import datetime, timedelta
import sys

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.utils import fetch_team_data_from_api
from backend import config

logger = logging.getLogger(__name__)

class TeamTracker:
    def __init__(self, db_file=None):
        self.db_file = db_file or config.DB_PATH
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
                "teams": {}
            }
            self.save_database(initial_data)
            logger.info(f"Created new database file: {self.db_file}")
    
    def load_database(self):
        self.cache = None
        try:
            with open(self.db_file, 'r') as f:
                self.cache = json.load(f)
                return self.cache
        except (FileNotFoundError, json.JSONDecodeError) as e:
            logger.error(f"Failed to load database: {e}")
            return None
    
    def save_database(self, data):
        temp_file = self.db_file + ".tmp"
        with open(temp_file, 'w') as f:
            json.dump(data, f, indent=2)
        os.replace(temp_file, self.db_file)
        self.cache = None
    
    def fetch_team_data(self, tag):
        """Fetch team data from API"""
        return fetch_team_data_from_api(tag)
    
    def process_snapshot(self, tag, data):
        """Process and store a data snapshot for a specific team, ensuring carID is saved for team and members."""
        if not data:
            return

        # Ensure carID is present in team info
        info = data.get("info", {})
        if "carID" not in info:
            # Try to get carID from captain/owner if available
            members = data.get("members", [])
            owner = next((m for m in members if m.get("role", "").lower() in ["captain", "owner"]), None)
            if owner and "carID" in owner:
                info["carID"] = owner["carID"]
            else:
                info["carID"] = None

        # Ensure carID is present for each member
        members = data.get("members", [])
        for m in members:
            if "carID" not in m:
                m["carID"] = None

        timestamp = int(time.time())
        snapshot = {
            "timestamp": timestamp,
            "datetime": datetime.fromtimestamp(timestamp).isoformat(),
            "info": info,
            "members": members,
            "stats": data.get("stats", []),
            "season": data.get("season", [])
        }

        db = self.load_database()
        if not db:
            logger.error("Failed to load database")
            return

        if tag not in db["teams"]:
            db["teams"][tag] = {
                "info": info,
                "snapshots": [],
                "member_history": {},
                "stats_history": []
            }

        team_data = db["teams"][tag]
        team_data["snapshots"].append(snapshot)
        self.update_member_history(team_data, members, timestamp)
        self.update_stats_history(team_data, data.get("stats", []), timestamp)
        team_data["info"] = info

        db["metadata"]["last_update"] = timestamp
        self.save_database(db)

        logger.info(f"[{tag}] Snapshot #{len(team_data['snapshots'])} saved at {snapshot['datetime']}")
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
        
        prev_members = {m["userID"]: m for m in previous.get("members", [])}
        curr_members = {m["userID"]: m for m in current.get("members", [])}
        
        new_members = set(curr_members.keys()) - set(prev_members.keys())
        left_members = set(prev_members.keys()) - set(curr_members.keys())
        
        if new_members:
            for user_id in new_members:
                member = curr_members[user_id]
                logger.info(f"[{tag}] NEW MEMBER: {member['username']} ({member['displayName']}) joined the team")
        
        if left_members:
            for user_id in left_members:
                member = prev_members[user_id]
                logger.info(f"[{tag}] MEMBER LEFT: {member['username']} ({member['displayName']}) left the team")
    
    def track_team(self, tag):
        """Start tracking a specific team"""
        self.tracked_teams.add(tag.upper())
        logger.info(f"Now tracking team: {tag}")
        
        data = self.fetch_team_data(tag)
        if data and 'results' in data:
            self.process_snapshot(tag, data['results'])
        elif data:
            self.process_snapshot(tag, data)
    
    def run_tracker(self):
        """Main loop to run the tracker for all tracked teams"""
        self.running = True
        logger.info(f"Starting tracker. Check interval: {config.CHECK_INTERVAL} seconds")
        
        while self.running:
            try:
                now = datetime.now()
                next_run = now.replace(minute=now.minute, second=1, microsecond=0)
                
                if now.second > 1:
                    next_run += timedelta(minutes=1)
                
                sleep_seconds = (next_run - now).total_seconds()
                
                if sleep_seconds > 0 and self.tracked_teams:
                    logger.info(f"Next check at {next_run.strftime('%H:%M:%S')}")
                    time.sleep(sleep_seconds)
                
                if self.tracked_teams:
                    for tag in self.tracked_teams:
                        try:
                            data = self.fetch_team_data(tag)
                            if data and 'results' in data:
                                self.process_snapshot(tag, data['results'])
                            elif data:
                                self.process_snapshot(tag, data)
                            else:
                                logger.warning(f"[{tag}] Failed to fetch team data")
                            time.sleep(2)
                        except Exception as e:
                            logger.error(f"[{tag}] Error fetching data: {e}")
                
                try:
                    from .competition_backend import update_competitions
                    update_competitions()
                    logger.debug("Competitions updated after tracker run")
                except Exception as e:
                    logger.error(f"Error updating competitions after tracker: {e}")
                
                time.sleep(max(0, config.CHECK_INTERVAL - 5))
                
            except KeyboardInterrupt:
                logger.info("Tracker stopped by user")
                self.running = False
                break
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                time.sleep(60)

def start_tracker_thread():
    """Start the tracker in a background thread"""
    import threading
    tracker = TeamTracker()
    thread = threading.Thread(target=tracker.run_tracker, daemon=True)
    thread.start()
    return thread, tracker