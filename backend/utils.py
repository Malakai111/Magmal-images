import requests
import json
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

def fetch_team_data_from_api(tag: str) -> Optional[Dict[str, Any]]:
    """
    Fetch team data from NitroType API
    
    Args:
        tag: Team tag (e.g., 'MAGMAL')
    
    Returns:
        Dictionary containing team data or None if failed
    """
    # Convert to uppercase
    tag = tag.upper()
    
    try:
        # Simple headers to mimic a browser
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json, text/plain, */*',
        }
        
        # Make the request to the API endpoint
        response = requests.get(
            f'https://www.nitrotype.com/api/v2/teams/{tag}',
            headers=headers,
            timeout=30
        )
        
        # Check if request was successful
        if response.status_code == 200:
            data = response.json()
            
            # Format to match expected structure
            if 'results' in data:
                return data
            else:
                return {'results': data}
        else:
            logger.error(f"Failed to fetch team {tag}: HTTP {response.status_code}")
            return None
            
    except requests.exceptions.Timeout:
        logger.error(f"Timeout fetching team {tag}")
        return None
    except requests.exceptions.ConnectionError:
        logger.error(f"Connection error fetching team {tag}")
        return None
    except requests.exceptions.RequestException as e:
        logger.error(f"Request error fetching team {tag}: {e}")
        return None
    except json.JSONDecodeError as e:
        logger.error(f"JSON decode error for team {tag}: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error fetching team {tag}: {e}")
        return None