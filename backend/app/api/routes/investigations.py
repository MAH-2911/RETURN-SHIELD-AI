from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from app.agents.orchestrator import run_full_investigation
from app.api.deps import get_current_user
from app.database.mongodb import get_database, serialize_doc

router = APIRouter(prefix="/investigations", tags=["Investigations & Agents"])


@router.post("/run/{claim_id}")
def initiate_investigation(
    claim_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    try:
        result = run_full_investigation(
            db,
            claim_id=claim_id,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
            persist=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return serialize_doc(result)


@router.get("/{claim_id}")
def get_investigation_for_claim(
    claim_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    inv = db["investigations"].find_one({"claim_id": claim_id}, sort=[("completed_at", -1)])
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No investigation recorded for this claim.")
    executions = list(db["agent_executions"].find({"investigation_id": inv["investigation_id"]}))
    assessment = db["risk_assessments"].find_one({"investigation_id": inv["investigation_id"]})
    return serialize_doc({
        "investigation": inv,
        "agent_executions": executions,
        "risk_assessment": assessment,
    })


@router.get("/executions/{claim_id}")
def get_agent_executions(
    claim_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    docs = list(db["agent_executions"].find({"claim_id": claim_id}).sort("executed_at", -1).limit(21))
    return {"items": [serialize_doc(d) for d in docs]}
