import pymongo

def get_nitrotype_username(discord_id):
    """
    Given a Discord user ID, return the linked Nitro Type username from MongoDB.
    Returns None if not found.
    """
    mongo_client = pymongo.MongoClient("mongodb+srv://magmal:0YdCFlVwzjDDb2Ic@cluster0.ckflbow.mongodb.net/?retryWrites=true&w=majority")
    db = mongo_client["users_registered"]
    collection = db["users"]
    user_data = collection.find_one({"id": int(discord_id)})
    if user_data:
        return user_data.get("username")
    return None
