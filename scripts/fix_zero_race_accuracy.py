#!/usr/bin/env python3
""" 
Fix script: Set accuracy to 0 for any player with 0 total races in all competitions.
""" 
  
import sys
import os

# Add project root to path if needed (adjust as necessary)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.resources.database import DBClient
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def fix_zero_race_accuracy():
    """Update all competitions: set accuracy=0 if total_races == 0 for each player."""
    dbclient = DBClient()
    collection = dbclient.db.team_comps

    # Find all competitions
    competitions = list(collection.find({}))
    logger.info(f"Found {len(competitions)} total competitions")

    updated_count = 0
    player_fixes = 0

    for comp in competitions:
        comp_id = comp.get('compid')
        players = comp.get('players', [])
        modified = False

        for player in players:
            # Get total races (supports both hyphen and underscore)
            total_races = player.get('total-races', player.get('total_races', 0))
            
            # If 0 races and accuracy is not already 0, fix it
            if total_races == 0 and player.get('accuracy', 0) != 0:
                old_accuracy = player.get('accuracy')
                player['accuracy'] = 0.0
                # Also ensure 'accuracy' field is consistently float
                if 'accuracy' not in player:
                    player['accuracy'] = 0.0
                
                logger.debug(f"  Player {player.get('username')} in comp {comp_id}: "
                             f"accuracy {old_accuracy} → 0 (0 races)")
                modified = True
                player_fixes += 1

        if modified:
            # Update the whole competition document
            collection.update_one(
                {'compid': comp_id},
                {'$set': {'players': players}}
            )
            updated_count += 1
            logger.info(f"Updated competition {comp_id}")

    logger.info(f"Done. Updated {updated_count} competitions, fixed {player_fixes} players.")
    return updated_count, player_fixes


if __name__ == "__main__":
    confirm = input("This will set accuracy to 0 for all players with 0 races in ALL competitions. Continue? (y/n): ")
    if confirm.lower() == 'y':
        fix_zero_race_accuracy()
    else:
        print("Aborted.")