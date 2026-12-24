from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from app.api.deps import require_investigator_or_admin
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import SimulationRequest
from app.services.simulation_service import SCENARIO_PRESETS, run_simulation

router = APIRouter(prefix="/simulation", tags=["Fraud Simulation Lab"])


@router.get("/scenarios")
def list_simulation_scenarios(current_user: dict = Depends(require_investigator_or_admin)):
    return {
        "scenarios": [
            {
                "scenario_type": key,
                "label": val["label"],
                "reason_category": val["reason_category"],
                "default_amount_inr": val["default_amount"],
                "description": val["reason_text"],
            }
            for key, val in SCENARIO_PRESETS.items()
        ]
    }


@router.post("/run")
def execute_simulation(
    payload: SimulationRequest,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    if payload.persist_claim and current_user.get("role") not in ("Senior Fraud Analyst", "Fraud Analyst"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Analysts are authorized to create or persist return claims.",
        )
    res = run_simulation(
        db,
        req=payload,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
    )
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="SIMULATION_EXECUTED",
        record_ref=res["simulation_id"],
        details={
            "scenario_type": payload.scenario_type,
            "persisted_claim_id": res.get("persisted_claim_id"),
            "composite_score": res["assessment"]["composite_score"],
        },
        is_synthetic=True,
    )
    return serialize_doc(res)
