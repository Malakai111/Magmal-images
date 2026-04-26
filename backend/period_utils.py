from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from dateutil.relativedelta import relativedelta
import logging

logger = logging.getLogger(__name__)

def enumerate_daily_periods(snapshots, tz=ZoneInfo("America/Chicago")):
    """Generate list of available daily periods based on snapshot data"""
    if not snapshots:
        return []
    
    timestamps = [datetime.fromtimestamp(s["timestamp"], tz) for s in snapshots]
    min_dt = min(timestamps)
    max_dt = max(timestamps)
    
    periods = []
    cur = min_dt.replace(hour=9, minute=0, second=0, microsecond=0)
    
    if min_dt < cur:
        cur -= timedelta(days=1)
    
    while cur <= max_dt:
        period_end = cur + timedelta(days=1)
        label = cur.strftime("%Y-%m-%d")
        periods.append({
            "label": label,
            "start": int(cur.timestamp()),
            "end": int(period_end.timestamp())
        })
        cur += timedelta(days=1)
    
    return periods[-7:] if len(periods) > 7 else periods

def enumerate_weekly_periods(snapshots, tz=ZoneInfo("America/Chicago")):
    """Generate list of available weekly periods based on snapshot data"""
    if not snapshots:
        return []
    
    timestamps = [datetime.fromtimestamp(s["timestamp"], tz) for s in snapshots]
    min_dt = min(timestamps)
    max_dt = max(timestamps)
    
    cur = min_dt.replace(hour=9, minute=0, second=0, microsecond=0)
    days_since_monday = cur.weekday()
    cur -= timedelta(days=days_since_monday)
    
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
    
    return periods[-7:] if len(periods) > 7 else periods

def enumerate_monthly_periods(snapshots, tz=ZoneInfo("America/Chicago")):
    """Generate list of available monthly periods based on snapshot data"""
    if not snapshots:
        return []
    
    timestamps = [datetime.fromtimestamp(s["timestamp"], tz) for s in snapshots]
    min_dt = min(timestamps)
    max_dt = max(timestamps)
    
    cur = min_dt.replace(day=1, hour=9, minute=0, second=0, microsecond=0)
    
    if min_dt < cur:
        cur -= relativedelta(months=1)
        cur = cur.replace(day=1)
    
    periods = []
    while cur <= max_dt:
        next_month = cur + relativedelta(months=1)
        label = cur.strftime("%B %Y")
        periods.append({
            "label": label,
            "start": int(cur.timestamp()),
            "end": int(next_month.timestamp())
        })
        cur = next_month
    
    return periods[-7:] if len(periods) > 7 else periods

def get_period_duration(period, start_date):
    """Get duration of a period in seconds"""
    if period == "daily":
        return 24 * 60 * 60
    elif period == "weekly":
        return 7 * 24 * 60 * 60
    elif period == "monthly":
        next_month = start_date + relativedelta(months=1)
        return int((next_month - start_date).total_seconds())
    elif period == "season":
        return float('inf')
    else:
        return 0