from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo import DESCENDING
from pymongo.database import Database
from app.api.deps import require_investigator_or_admin
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import (
    SimulationCreateRequest,
    SimulationRequest,
    SimulationUpdateRequest,
)
from app.services.simulation_service import (
    SCENARIO_PRESETS,
    SimulationConflictError,
    create_simulation,
    execute_saved_simulation,
    get_simulation_detail,
    list_simulations,
    restore_simulation,
    run_simulation,
    soft_delete_simulation,
    update_simulation,
)

router = APIRouter(prefix="/simulation", tags=["Fraud Simulation Lab"])


def _assert_owner_or_admin(sim: dict, current_user: dict, action: str) -> None:
    is_admin = current_user.get("role") in ("admin", "System Administrator")
    is_owner = sim.get("created_by_id") == current_user.get("user_code")
    if not (is_admin or is_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Permission denied: only the simulation creator or Administrator may {action} this simulation.",
        )


@router.get("/scenarios")
def list_simulation_scenarios(current_user: dict = Depends(require_investigator_or_admin)):
    return {
        "scenarios": [
            {
                "scenario_type": key,
                "label": val["label"],
                "reason_category": val["reason_category"],
                "default_amount_inr": val["default_amount"],
                "default_sku": val.get("default_sku"),
                "default_include_evidence": bool(val.get("default_include_evidence", True)),
                "default_claims_90d": int(val.get("claims_90d", 1)),
                "default_flagged_links": int(val.get("flagged_links", 0)),
                "description": val["reason_text"],
            }
            for key, val in SCENARIO_PRESETS.items()
        ]
    }


@router.post("/run")
def execute_adhoc_simulation(
    payload: SimulationRequest,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    if payload.persist_claim and current_user.get("role") not in ("Senior Fraud Analyst", "Fraud Analyst"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Analysts are authorized to create or persist return claims.",
        )
    try:
        res = run_simulation(
            db,
            req=payload,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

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
            "mode": "ad_hoc",
        },
        is_synthetic=True,
    )
    return serialize_doc(res)


@router.get("")
def get_simulations(
    include_archived: bool = Query(default=False),
    status_filter: str | None = Query(default=None),
    scenario_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    res = list_simulations(
        db,
        include_archived=include_archived,
        status_filter=status_filter,
        scenario_type=scenario_type,
        search=search,
    )
    return {
        "items": [serialize_doc(item) for item in res["items"]],
        "overview": serialize_doc(res["overview"]),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_saved_simulation(
    payload: SimulationCreateRequest,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    try:
        doc = create_simulation(db, req=payload, actor=current_user)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return serialize_doc(doc)


@router.get("/{simulation_id}")
def get_saved_simulation_detail(
    simulation_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    detail = get_simulation_detail(db, simulation_id=simulation_id)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation not found.")
    return {
        "simulation": serialize_doc(detail["simulation"]),
        "execution_history": [serialize_doc(x) for x in detail["execution_history"]],
    }


@router.patch("/{simulation_id}")
def patch_saved_simulation(
    simulation_id: str,
    payload: SimulationUpdateRequest,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    sim = db["simulations"].find_one({"simulation_id": simulation_id})
    if not sim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation not found.")
    _assert_owner_or_admin(sim, current_user, "update")
    try:
        updated = update_simulation(db, simulation_id=simulation_id, req=payload, actor=current_user)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc))
    except SimulationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return serialize_doc(updated)


@router.post("/{simulation_id}/run")
def run_saved_simulation(
    simulation_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    try:
        exec_doc = execute_saved_simulation(db, simulation_id=simulation_id, actor=current_user)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc))
    except SimulationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Simulation execution failed safely without fabricating results: {exc}",
        )
    return serialize_doc(exec_doc)


@router.get("/{simulation_id}/executions")
def list_simulation_executions(
    simulation_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    sim = db["simulations"].find_one({"simulation_id": simulation_id})
    if not sim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation not found.")
    docs = list(
        db["simulation_executions"].find({"simulation_id": simulation_id}).sort("executed_at", DESCENDING).limit(50)
    )
    return {"simulation_id": simulation_id, "items": [serialize_doc(d) for d in docs]}


@router.get("/{simulation_id}/executions/{execution_id}")
def get_simulation_execution(
    simulation_id: str,
    execution_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    doc = db["simulation_executions"].find_one(
        {"simulation_id": simulation_id, "execution_id": execution_id}
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation execution not found.")
    return serialize_doc(doc)


@router.delete("/{simulation_id}")
def delete_saved_simulation(
    simulation_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    sim = db["simulations"].find_one({"simulation_id": simulation_id})
    if not sim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation not found.")
    _assert_owner_or_admin(sim, current_user, "delete")
    try:
        archived = soft_delete_simulation(db, simulation_id=simulation_id, actor=current_user)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc))
    except SimulationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return {"message": "Simulation archived safely.", "simulation": serialize_doc(archived)}


@router.post("/{simulation_id}/restore")
def restore_archived_simulation(
    simulation_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    sim = db["simulations"].find_one({"simulation_id": simulation_id})
    if not sim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation not found.")
    _assert_owner_or_admin(sim, current_user, "restore")
    try:
        restored = restore_simulation(db, simulation_id=simulation_id, actor=current_user)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return serialize_doc(restored)
