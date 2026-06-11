# backend/profile_db.py
"""
Profile Database Management
Handles storage and retrieval of user profile data including Nitro Type stats and customizations
"""

from backend.resources.database import DBClient
import logging
import time
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Any

logger = logging.getLogger(__name__)

# Initialize database client
dbclient = DBClient()

# Collection name
PROFILE_COLLECTION = 'user_profiles'

# Cache TTL for Nitro Type data (11 minutes in seconds)
NT_DATA_TTL = 660  # 11 * 60

def get_user_profile(discord_id: str) -> Optional[Dict]:
    """
    Get user profile from database.
    
    Args:
        discord_id: Discord user ID
        
    Returns:
        User profile data or None if not found
    """
    try:
        collection = dbclient.db[PROFILE_COLLECTION]
        profile = dbclient.get_array(collection, {'discord_id': discord_id})
        return profile
    except Exception as e:
        logger.error(f"Error getting user profile for {discord_id}: {e}")
        return None


def create_or_update_profile(discord_id: str, discord_username: str, discord_avatar: str = None) -> Dict:
    """
    Create or update user profile.
    
    Args:
        discord_id: Discord user ID
        discord_username: Discord username
        discord_avatar: Discord avatar hash
        
    Returns:
        Updated profile data
    """
    try:
        collection = dbclient.db[PROFILE_COLLECTION]
        existing = get_user_profile(discord_id)
        
        now = time.time()
        
        if existing:
            # Update existing profile
            existing['discord_username'] = discord_username
            if discord_avatar:
                existing['discord_avatar'] = discord_avatar
            existing['last_accessed'] = now
            
            # Update in database
            dbclient.update_array(collection, {'discord_id': discord_id}, existing)
            return existing
        else:
            # Create new profile
            profile = {
                'discord_id': discord_id,
                'discord_username': discord_username,
                'discord_avatar': discord_avatar,
                'nt_username': None,
                'racer_stats': None,
                'customization': {
                    'accent_color': '#64748b',
                    'title_color': '#f97316',
                    'font': 'Inter'
                },
                'last_nt_fetch': 0,
                'last_accessed': now,
                'created_at': now
            }
            
            dbclient.create_doc(collection, profile)
            return profile
    except Exception as e:
        logger.error(f"Error creating/updating profile for {discord_id}: {e}")
        return None


def update_nt_data(discord_id: str, nt_username: str, racer_stats: Dict) -> bool:
    """
    Update Nitro Type data for a user.
    
    Args:
        discord_id: Discord user ID
        nt_username: Nitro Type username
        racer_stats: Racer statistics from Nitro Type
        
    Returns:
        True if successful, False otherwise
    """
    try:
        collection = dbclient.db[PROFILE_COLLECTION]
        profile = get_user_profile(discord_id)
        
        if not profile:
            return False
        
        profile['nt_username'] = nt_username
        profile['racer_stats'] = racer_stats
        profile['last_nt_fetch'] = time.time()
        
        dbclient.update_array(collection, {'discord_id': discord_id}, profile)
        logger.info(f"Updated NT data for {discord_id} (NT: {nt_username})")
        return True
    except Exception as e:
        logger.error(f"Error updating NT data for {discord_id}: {e}")
        return False


def update_customization(discord_id: str, customization: Dict) -> bool:
    """
    Update user customization settings.
    
    Args:
        discord_id: Discord user ID
        customization: Customization settings dict
        
    Returns:
        True if successful, False otherwise
    """
    try:
        collection = dbclient.db[PROFILE_COLLECTION]
        profile = get_user_profile(discord_id)
        
        if not profile:
            return False
        
        # Merge customization
        if 'customization' not in profile:
            profile['customization'] = {}
        
        profile['customization'].update(customization)
        
        dbclient.update_array(collection, {'discord_id': discord_id}, profile)
        logger.info(f"Updated customization for {discord_id}: {customization}")
        return True
    except Exception as e:
        logger.error(f"Error updating customization for {discord_id}: {e}")
        return False


def get_customization(discord_id: str) -> Dict:
    """
    Get user customization settings.
    
    Args:
        discord_id: Discord user ID
        
    Returns:
        Customization settings dict with defaults
    """
    profile = get_user_profile(discord_id)
    if profile and 'customization' in profile:
        return profile['customization']
    
    # Return defaults
    return {
        'accent_color': '#64748b',
        'title_color': '#f97316', 
        'font': 'Inter' 
    } 

  
def is_nt_data_stale(discord_id: str) -> bool: 
    """ 
    Check if Nitro Type data is stale (older than TTL ).
    
    Args: 
        discord_id: Discord user ID 
         
    Returns:
        True if data is stale or missing
    """   
    profile = get_user_profile(discord_id)
    if not profile or not profile.get('racer_stats'):
        return True 
     
    last_fetch = profile.get('last_nt_fetch', 0)
    return (time.time() - last_fetch) > NT_DATA_TTL 


def get_cached_nt_data(discord_id: str) -> Optional[Dict]:
    """
    Get cached Nitro Type data if not stale.
    
    Args:
        discord_id: Discord user ID
        
    Returns:
        Racer stats or None if stale/missing
    """
    profile = get_user_profile(discord_id)
    if profile and not is_nt_data_stale(discord_id):
        return profile.get('racer_stats')
    return None 
 

def get_all_profiles() -> List[Dict]:
    """ 
    Get all user profiles (for background tasks).
    
    Returns:
        List of all profiles 
    """
    try:
        collection = dbclient.db[PROFILE_COLLECTION]  
        return list(collection.find({}))
    except Exception as e:
        logger.error(f"Error getting all profiles: {e}")
        return [] 