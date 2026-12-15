from fastapi import APIRouter, Depends
from pymongo.database import Database
from app.api.deps import get_current_user
from app.database.mongodb import get_database, serialize_doc

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
def list_notifications(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    docs = list(db["notifications"].find().sort("created_at", -1).limit(20))
    unread = db["notifications"].count_documents({"read": False})
    return {"items": [serialize_doc(d) for d in docs], "unread_count": unread}


@router.post("/mark-read")
def mark_all_read(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    db["notifications"].update_many({"read": False}, {"$set": {"read": True}})
    return {"status": "ok"}
