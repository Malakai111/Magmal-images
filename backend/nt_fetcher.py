# backend/nt_fetcher.py
"""
Background task to fetch Nitro Type data for all users every 11 minutes
"""

import asyncio
import time
import logging
import threading
from typing import Dict, Optional

from backend.profile_db import get_all_profiles, update_nt_data, is_nt_data_stale
import fetch_racer_stats

logger = logging.getLogger(__name__)

# Check interval (11 minutes)
FETCH_INTERVAL = 660  # 11 * 60 seconds

def fetch_nt_data_for_user(nt_username: str, discord_id: str) -> Optional[Dict]:
    """
    Fetch Nitro Type data for a single user.
    
    Args:
        nt_username: Nitro Type username
        discord_id: Discord ID for logging
        
    Returns:
        Racer stats or None if failed
    """
    try:
        logger.info(f"Fetching NT data for {nt_username} (Discord: {discord_id})")
        racer_stats = asyncio.run(fetch_racer_stats.fetch_racer_info(nt_username))
        
        if racer_stats and not racer_stats.get('error'):
            # Update database
            update_nt_data(discord_id, nt_username, racer_stats)
            logger.info(f"Successfully fetched NT data for {nt_username}")
            return racer_stats
        else:
            logger.warning(f"Failed to fetch NT data for {nt_username}: {racer_stats.get('error', 'Unknown error')}")
            return None
    except Exception as e:
        logger.error(f"Error fetching NT data for {nt_username}: {e}")
        return None


def refresh_all_nt_data():
    """
    Refresh Nitro Type data for all users who have NT connected.
    Called by background thread every 11 minutes.
    """
    logger.info("Starting periodic Nitro Type data refresh...")
    
    profiles = get_all_profiles()
    refreshed_count = 0
    failed_count = 0
    
    for profile in profiles:
        discord_id = profile.get('discord_id')
        nt_username = profile.get('nt_username')
        
        # Skip if no NT username or data is not stale
        if not nt_username:
            continue
        
        if not is_nt_data_stale(discord_id):
            logger.debug(f"Skipping {nt_username} - data not stale")
            continue
        
        try:
            stats = fetch_nt_data_for_user(nt_username, discord_id)
            if stats:
                refreshed_count += 1
            else:
                failed_count += 1
            
            # Small delay to avoid rate limiting
            time.sleep(1)
        except Exception as e:
            logger.error(f"Failed to refresh {nt_username}: {e}")
            failed_count += 1
    
    logger.info(f"NT data refresh complete: {refreshed_count} updated, {failed_count} failed")


def nt_fetcher_background():
    """
    Background thread function that runs continuously.
    """
    while True:
        try:
            refresh_all_nt_data()
        except Exception as e:
            logger.error(f"Error in NT fetcher background thread: {e}")
        
        # Wait for next interval
        time.sleep(FETCH_INTERVAL)


def start_nt_fetcher():
    """
    Start the background NT fetcher thread.
    """
    thread = threading.Thread(target=nt_fetcher_background, daemon=True)
    thread.start()
    logger.info("Nitro Type data fetcher background thread started")
    return thread