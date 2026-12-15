import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.mongodb import mongo_manager
from app.services.seed_service import seed_database


if __name__ == "__main__":
    db = mongo_manager.connect()
    force = "--force" in sys.argv
    result = seed_database(db, force_reset=force)
    print("Seed result:", result)
