# global_leaderboard_backend.py
import json
import time
import logging
from datetime import datetime, timedelta
from collections import defaultdict
from zoneinfo import ZoneInfo
from dateutil.relativedelta import relativedelta
import os
import random
from flask import jsonify, request

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('global_leaderboard.log'),
        logging.StreamHandler()
    ]
)

TEAMS_DB_FILE = 'team_data.json'

class GlobalLeaderboardManager:
    def __init__(self):
        pass
    
    def load_team_data(self):
        """Load all teams data from team tracker database"""
        try:
            with open(TEAMS_DB_FILE, 'r') as f:
                team_db = json.load(f)
                return team_db.get("teams", {})
        except (FileNotFoundError, json.JSONDecodeError) as e:
            logging.error(f"Failed to load teams data: {e}")
            return {}
    
    def calculate_team_stats(self, team_tag, team_info):
        """Calculate team statistics for all periods from snapshots"""
        snapshots = team_info.get("snapshots", [])
        if not snapshots:
            return None
        
        latest = snapshots[-1]
        members = latest.get("members", [])
        
        # Basic team info
        team_info_data = latest.get("info", {})
        team_name = team_info_data.get("name", team_tag)
        tag_color = team_info_data.get("tagColor", "ff9900")
        enrollment = team_info_data.get("enrollment", "unknown")
        captain = team_info_data.get("captainUsername", "")
        
        # Calculate all-time stats
        total_members = len(members)
        total_wpm = 0
        total_races = 0
        peak_wpm = 0
        membership_dist = defaultdict(int)
        
        for member in members:
            wpm = member.get("avgSpeed", 0)
            races = member.get("racesPlayed", 0)
            total_wpm += wpm
            total_races += races
            peak_wpm = max(peak_wpm, member.get("highestSpeed", 0))
            
            membership = member.get("membership", "basic").lower()
            membership_dist[membership] += 1
        
        avg_wpm = round(total_wpm / total_members if total_members > 0 else 0, 2)
        
        # Calculate period-specific stats
        period_stats = self.calculate_team_period_stats(team_tag, snapshots)
        
        # Calculate trend (based on last two periods)
        trend = self.calculate_team_trend(period_stats)
        
        return {
            "tag": team_tag,
            "name": team_name,
            "tagColor": tag_color,
            "enrollment": enrollment,
            "captain": captain,
            "member_count": total_members,
            "avg_wpm": avg_wpm,
            "peak_wpm": peak_wpm,
            "total_races": total_races,
            "points": self.calculate_team_points(total_races, avg_wpm),
            "membership_dist": dict(membership_dist),
            "period_stats": period_stats,
            "trend": trend["value"],
            "trendUp": trend["up"],
            "logo": self.get_team_logo(team_name),
            "last_updated": int(time.time())
        }
    
    def calculate_team_period_stats(self, team_tag, snapshots):
        """Calculate team performance for different periods"""
        if len(snapshots) < 2:
            return {
                "daily": {"races": 0, "points": 0, "avg_wpm": 0},
                "weekly": {"races": 0, "points": 0, "avg_wpm": 0},
                "season": {"races": 0, "points": 0, "avg_wpm": 0}
            }
        
        now = datetime.now(ZoneInfo("America/Chicago"))
        
        # Define period starts
        # Daily: today at 9am
        daily_start = now.replace(hour=9, minute=0, second=0, microsecond=0)
        if now < daily_start:
            daily_start -= timedelta(days=1)
        
        # Weekly: Monday at 9am
        days_since_monday = now.weekday()
        weekly_start = (now - timedelta(days=days_since_monday)).replace(hour=9, minute=0, second=0, microsecond=0)
        if now < weekly_start:
            weekly_start -= timedelta(days=7)
        
        # Season: 90 days ago (approximate)
        season_start = now - timedelta(days=90)
        
        period_stats = {}
        
        for period_name, start_time in [
            ("daily", daily_start),
            ("weekly", weekly_start),
            ("season", season_start)
        ]:
            start_ts = start_time.timestamp()
            
            # Find relevant snapshots
            relevant = [s for s in snapshots if s["timestamp"] >= start_ts]
            if len(relevant) < 2:
                period_stats[period_name] = {"races": 0, "points": 0, "avg_wpm": 0}
                continue
            
            first = relevant[0]
            last = relevant[-1]
            
            # Calculate deltas
            first_members = {m["userID"]: m for m in first.get("members", [])}
            last_members = {m["userID"]: m for m in last.get("members", [])}
            
            period_races = 0
            period_wpm_total = 0
            period_wpm_count = 0
            
            for user_id, last_member in last_members.items():
                first_member = first_members.get(user_id)
                if not first_member:
                    continue
                
                races = max(0, last_member.get("racesPlayed", 0) - first_member.get("racesPlayed", 0))
                wpm = last_member.get("avgSpeed", 0)
                
                period_races += races
                if wpm > 0:
                    period_wpm_total += wpm
                    period_wpm_count += 1
            
            avg_wpm = round(period_wpm_total / period_wpm_count if period_wpm_count > 0 else 0, 2)
            points = self.calculate_team_points(period_races, avg_wpm)
            
            period_stats[period_name] = {
                "races": period_races,
                "avg_wpm": avg_wpm,
                "points": points
            }
        
        return period_stats
    
    def calculate_team_points(self, races, avg_wpm):
        """Calculate team points"""
        return int(races * avg_wpm * 0.75)
    
    def calculate_team_trend(self, period_stats):
        """Calculate trend based on daily vs weekly performance"""
        daily_points = period_stats.get("daily", {}).get("points", 0)
        weekly_avg = period_stats.get("weekly", {}).get("points", 0) / 7 if period_stats.get("weekly", {}).get("points", 0) > 0 else 0
        
        if weekly_avg > 0:
            trend_value = int((daily_points / weekly_avg - 1) * 100)
        else:
            trend_value = random.randint(-5, 15)
        
        trend_str = f"{'+' if trend_value > 0 else ''}{trend_value}%"
        
        return {
            "value": trend_str,
            "up": trend_value >= 0
        }
    
    def get_all_racers(self, teams_data):
        """Extract all racers from all teams with their stats"""
        racers = {}
        
        for team_tag, team_info in teams_data.items():
            snapshots = team_info.get("snapshots", [])
            if not snapshots:
                continue
            
            latest = snapshots[-1]
            team_name = latest.get("info", {}).get("name", team_tag)
            team_color = latest.get("info", {}).get("tagColor", "ff9900")
            
            for member in latest.get("members", []):
                user_id = str(member.get("userID"))
                
                if user_id not in racers:
                    # Get member history across all snapshots
                    history = self.get_member_history(user_id, teams_data)
                    
                    # Calculate period stats
                    stats = self.calculate_member_period_stats(user_id, history)
                    
                    # Get current values
                    current_wpm = member.get("avgSpeed", 0)
                    current_races = member.get("racesPlayed", 0)
                    
                    # Generate activity sparkline
                    activity = self.generate_activity_sparkline(history)
                    
                    racers[user_id] = {
                        "userID": user_id,
                        "username": member.get("username"),
                        "displayName": member.get("displayName"),
                        "team_tag": team_tag,
                        "team_name": team_name,
                        "team_color": team_color,
                        "carID": member.get("carID"),
                        "carHueAngle": member.get("carHueAngle"),
                        "title": member.get("title"),
                        "membership": member.get("membership", "basic"),
                        "highest_speed": member.get("highestSpeed", 0),
                        "wpm": current_wpm,
                        "races": current_races,
                        "level": self.calculate_level(current_races),
                        "stats": stats,
                        "activity": activity
                    }
        
        return racers
    
    def get_member_history(self, user_id, teams_data):
        """Get all historical snapshots for a specific member"""
        history = []
        user_id_str = str(user_id)
        
        for team_tag, team_info in teams_data.items():
            for snapshot in team_info.get("snapshots", []):
                for member in snapshot.get("members", []):
                    if str(member.get("userID")) == user_id_str:
                        history.append({
                            "timestamp": snapshot["timestamp"],
                            "datetime": snapshot.get("datetime"),
                            "team_tag": team_tag,
                            "racesPlayed": member.get("racesPlayed", 0),
                            "avgSpeed": member.get("avgSpeed", 0),
                            "highestSpeed": member.get("highestSpeed", 0),
                            "membership": member.get("membership", "basic")
                        })
                        break
        
        # Sort by timestamp
        history.sort(key=lambda x: x["timestamp"])
        return history
    
    def calculate_member_period_stats(self, user_id, history):
        """Calculate member stats for different periods"""
        if len(history) < 2:
            return {
                "all": {"races": 0, "wpm": 0, "accuracy": 97, "points": 0},
                "season": {"races": 0, "wpm": 0, "accuracy": 97, "points": 0},
                "daily": {"races": 0, "wpm": 0, "accuracy": 97, "points": 0},
                "weekly": {"races": 0, "wpm": 0, "accuracy": 97, "points": 0}
            }
        
        now = datetime.now(ZoneInfo("America/Chicago"))
        
        # Define period starts
        daily_start = now.replace(hour=9, minute=0, second=0, microsecond=0).timestamp()
        if now.timestamp() < daily_start:
            daily_start -= 86400
        
        days_since_monday = now.weekday()
        weekly_start = (now - timedelta(days=days_since_monday)).replace(hour=9, minute=0, second=0, microsecond=0).timestamp()
        if now.timestamp() < weekly_start:
            weekly_start -= 604800
        
        season_start = (now - timedelta(days=90)).timestamp()
        
        first = history[0]
        last = history[-1]
        
        stats = {}
        
        # All time
        all_races = last["racesPlayed"] - first["racesPlayed"]
        all_wpm = last.get("avgSpeed", 0)
        stats["all"] = self.calculate_racer_period(all_races, all_wpm)
        
        # Daily
        daily_history = [h for h in history if h["timestamp"] >= daily_start]
        if len(daily_history) >= 2:
            daily_first = daily_history[0]
            daily_last = daily_history[-1]
            daily_races = daily_last["racesPlayed"] - daily_first["racesPlayed"]
            daily_wpm = daily_last.get("avgSpeed", 0)
            stats["daily"] = self.calculate_racer_period(daily_races, daily_wpm)
        else:
            stats["daily"] = {"races": 0, "wpm": 0, "accuracy": 97, "points": 0}
        
        # Weekly
        weekly_history = [h for h in history if h["timestamp"] >= weekly_start]
        if len(weekly_history) >= 2:
            weekly_first = weekly_history[0]
            weekly_last = weekly_history[-1]
            weekly_races = weekly_last["racesPlayed"] - weekly_first["racesPlayed"]
            weekly_wpm = weekly_last.get("avgSpeed", 0)
            stats["weekly"] = self.calculate_racer_period(weekly_races, weekly_wpm)
        else:
            stats["weekly"] = {"races": 0, "wpm": 0, "accuracy": 97, "points": 0}
        
        # Season
        season_history = [h for h in history if h["timestamp"] >= season_start]
        if len(season_history) >= 2:
            season_first = season_history[0]
            season_last = season_history[-1]
            season_races = season_last["racesPlayed"] - season_first["racesPlayed"]
            season_wpm = season_last.get("avgSpeed", 0)
            stats["season"] = self.calculate_racer_period(season_races, season_wpm)
        else:
            stats["season"] = {"races": 0, "wpm": 0, "accuracy": 97, "points": 0}
        
        return stats
    
    def calculate_racer_period(self, races, wpm, accuracy=97):
        """Calculate racer stats for a period"""
        points = int(races * wpm * (1 + (accuracy / 200) - 0.02))
        return {
            "races": races,
            "wpm": round(wpm, 2),
            "accuracy": accuracy,
            "points": points
        }
    
    def calculate_level(self, races):
        """Calculate racer level based on races"""
        return min(99, 1 + int(races / 100))
    
    def generate_activity_sparkline(self, history, points=10):
        """Generate sparkline data from racer history"""
        if len(history) < 2:
            return [3, 4, 5, 4, 6, 5, 4, 3, 5, 4]
        
        # Get last N snapshots
        recent = history[-points:] if len(history) > points else history
        
        # Calculate races between snapshots
        activity = []
        for i in range(1, len(recent)):
            races_diff = recent[i]["racesPlayed"] - recent[i-1]["racesPlayed"]
            activity.append(min(10, max(1, races_diff)))
        
        # Pad if needed
        while len(activity) < points:
            activity.append(3)
        
        return activity[-points:]
    
    def get_team_rankings(self, category="all", page=1, limit=20, sort_by="points", search=None):
        """Get paginated team rankings for a specific category"""
        teams_data = self.load_team_data()
        if not teams_data:
            return [], False
        
        # Calculate stats for all teams
        teams = []
        for team_tag, team_info in teams_data.items():
            team_stats = self.calculate_team_stats(team_tag, team_info)
            if team_stats:
                teams.append(team_stats)
        
        # Filter by category and prepare for ranking
        ranked_teams = []
        for team in teams:
            if category == "all":
                points = team.get("points", 0)
                races = team.get("total_races", 0)
                wpm = team.get("avg_wpm", 0)
            else:
                period_stats = team.get("period_stats", {}).get(category, {})
                points = period_stats.get("points", 0)
                races = period_stats.get("races", 0)
                wpm = period_stats.get("avg_wpm", 0)
            
            ranked_teams.append({
                "tag": team["tag"],
                "name": team["name"],
                "tagColor": team["tagColor"],
                "member_count": team["member_count"],
                "avg_wpm": wpm,
                "peak_wpm": team["peak_wpm"],
                "total_races": races,
                "points": points,
                "enrollment": team["enrollment"],
                "trend": team["trend"],
                "trendUp": team["trendUp"],
                "logo": team["logo"]
            })
        
        # Sort by points
        ranked_teams.sort(key=lambda x: x["points"], reverse=True)
        
        # Add ranks
        for i, team in enumerate(ranked_teams):
            team["rank"] = i + 1
        
        # Apply search filter
        if search:
            search_lower = search.lower()
            ranked_teams = [t for t in ranked_teams if 
                          search_lower in t.get("name", "").lower() or 
                          search_lower in t.get("tag", "").lower()]
        
        # Apply sorting (if different from points)
        if sort_by == "members":
            ranked_teams.sort(key=lambda x: x.get("member_count", 0), reverse=True)
        elif sort_by == "avgWpm":
            ranked_teams.sort(key=lambda x: x.get("avg_wpm", 0), reverse=True)
        elif sort_by == "totalRaces":
            ranked_teams.sort(key=lambda x: x.get("total_races", 0), reverse=True)
        
        # Paginate
        start = (page - 1) * limit
        end = start + limit
        paginated = ranked_teams[start:end]
        has_more = len(ranked_teams) > end
        
        return paginated, has_more
    
    def get_racer_rankings(self, category="all", page=1, limit=20, sort_by="points", 
                          membership=None, team=None, search=None):
        """Get paginated racer rankings for a specific category"""
        teams_data = self.load_team_data()
        if not teams_data:
            return [], False, []
        
        # Get all racers
        racers = self.get_all_racers(teams_data)
        
        # Prepare for ranking
        ranked_racers = []
        for uid, racer in racers.items():
            stats = racer.get("stats", {}).get(category, {})
            
            ranked_racers.append({
                "userID": uid,
                "displayName": racer.get("displayName", racer.get("username")),
                "team_tag": racer.get("team_tag", ""),
                "team_name": racer.get("team_name", ""),
                "team_color": racer.get("team_color", "ffffff"),
                "title": racer.get("title", ""),
                "membership": racer.get("membership", "basic"),
                "level": racer.get("level", 1),
                "wpm": stats.get("wpm", racer.get("wpm", 0)),
                "accuracy": stats.get("accuracy", 97),
                "races": stats.get("races", 0),
                "points": stats.get("points", 0),
                "activity": racer.get("activity", [])
            })
        
        # Sort by points
        ranked_racers.sort(key=lambda x: x["points"], reverse=True)
        
        # Add ranks
        for i, racer in enumerate(ranked_racers):
            racer["rank"] = i + 1
        
        # Apply filters
        filtered = []
        for racer in ranked_racers:
            # Membership filter
            if membership and membership != "all":
                if racer.get("membership", "").lower() != membership.lower():
                    continue
            
            # Team filter
            if team and team != "all":
                if racer.get("team_tag", "").lower() != team.lower():
                    continue
            
            # Search filter
            if search:
                search_lower = search.lower()
                if search_lower not in racer.get("displayName", "").lower():
                    continue
            
            filtered.append(racer)
        
        # Apply sorting
        if sort_by == "wpm":
            filtered.sort(key=lambda x: x.get("wpm", 0), reverse=True)
        elif sort_by == "accuracy":
            filtered.sort(key=lambda x: x.get("accuracy", 0), reverse=True)
        elif sort_by == "races":
            filtered.sort(key=lambda x: x.get("races", 0), reverse=True)
        elif sort_by == "level":
            filtered.sort(key=lambda x: x.get("level", 0), reverse=True)
        
        # Paginate
        start = (page - 1) * limit
        end = start + limit
        paginated = filtered[start:end]
        has_more = len(filtered) > end
        
        # Get unique teams for filter dropdown
        unique_teams = sorted(list(set([r.get("team_tag") for r in ranked_racers if r.get("team_tag")])))
        
        return paginated, has_more, unique_teams
    
    def get_team_logo(self, team_name):
        """Get a logo emoji for a team based on name"""
        logos = {
            'velocity': '🐍', 'viper': '🐍', 'neon': '⚡', 'quantum': '🦘',
            'cyber': '🤖', 'phoenix': '🔥', 'shadow': '🌑', 'thunder': '🐺',
            'dragon': '🐉', 'wolf': '🐺', 'eagle': '🦅', 'tiger': '🐯',
            'lion': '🦁', 'bear': '🐻', 'fox': '🦊', 'hawk': '🦅',
            'falcon': '🦅', 'knight': '⚔️', 'striker': '🎯', 'flame': '🔥',
            'storm': '🌪️', 'lightning': '⚡', 'ice': '❄️', 'frost': '❄️'
        }
        
        name_lower = team_name.lower()
        for key, logo in logos.items():
            if key in name_lower:
                return logo
        
        return '🏁'
    
    def get_global_stats(self):
        """Get global statistics"""
        teams_data = self.load_team_data()
        if not teams_data:
            return {"totalTeams": 0, "totalRacers": 0}
        
        # Count total racers
        racers = set()
        for team_tag, team_info in teams_data.items():
            snapshots = team_info.get("snapshots", [])
            if snapshots:
                latest = snapshots[-1]
                for member in latest.get("members", []):
                    racers.add(str(member.get("userID")))
        
        return {
            "totalTeams": len(teams_data),
            "totalRacers": len(racers)
        }

# Create global instance
global_leaderboard = GlobalLeaderboardManager()

# ==================== API ROUTES FOR FLASK ====================

def register_global_leaderboard_routes(app):
    
    @app.route('/api/global/all_members', methods=['GET'])
    def api_global_all_members():
        """Return all team members with their team tag"""
        teams_data = global_leaderboard.load_team_data()
        all_members = []
        for team_tag, team_info in teams_data.items():
            snapshots = team_info.get('snapshots', [])
            if not snapshots:
                continue
            latest = snapshots[-1]
            for member in latest.get('members', []):
                m = member.copy()
                m['teamTag'] = team_tag
                m['teamName'] = team_info.get('info', {}).get('name', team_tag)
                all_members.append(m)
        return jsonify({
            'status': 'OK',
            'members': all_members,
            'total': len(all_members)
        })
    
    @app.route('/api/global/stats', methods=['GET'])
    def api_global_stats():
        """Get global statistics"""
        stats = global_leaderboard.get_global_stats()
        return jsonify(stats)
    
    @app.route('/api/global/teams', methods=['GET'])
    def api_global_teams():
        """Get team rankings with filtering and pagination"""
        category = request.args.get('category', 'all')
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 20))
        sort_by = request.args.get('sort', 'points')
        search = request.args.get('search', '')
        
        teams, has_more = global_leaderboard.get_team_rankings(
            category=category,
            page=page,
            limit=limit,
            sort_by=sort_by,
            search=search
        )
        
        return jsonify({
            "status": "OK",
            "teams": teams,
            "hasMore": has_more,
            "page": page,
            "total": len(teams)
        })
    
    @app.route('/api/global/racers', methods=['GET'])
    def api_global_racers():
        """Get racer rankings with filtering and pagination"""
        category = request.args.get('category', 'all')
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 20))
        sort_by = request.args.get('sort', 'points')
        membership = request.args.get('membership', 'all')
        team = request.args.get('team', 'all')
        search = request.args.get('search', '')
        
        racers, has_more, unique_teams = global_leaderboard.get_racer_rankings(
            category=category,
            page=page,
            limit=limit,
            sort_by=sort_by,
            membership=membership,
            team=team,
            search=search
        )
        
        return jsonify({
            "status": "OK",
            "racers": racers,
            "hasMore": has_more,
            "page": page,
            "total": len(racers),
            "uniqueTeams": unique_teams
        })
    
    @app.route('/api/global/refresh', methods=['POST'])
    def api_global_refresh():
        """Manually trigger global rankings update"""
        return jsonify({
            "status": "OK",
            "message": "Global rankings refreshed"
        })

# ==================== BACKGROUND UPDATE THREAD ====================

def start_global_updater():
    """Start background thread (not needed anymore since we calculate on-the-fly)"""
    import threading
    
    def update_loop():  
        while True:
            time.sleep(3600)  # Just keep the thread alive
    
    thread = threading.Thread(target=update_loop, daemon=True)
    thread.start()
    return thread