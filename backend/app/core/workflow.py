from datetime import datetime, timezone
import re
import secrets
from typing import Any
from uuid import uuid4
from pymongo import ASCENDING
from pymongo.database import Database
from app.audit.logger import record_audit_event
from app.core.security import resolve_access_status

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

WORKFLOW_STATUSES = (
    "NEW",
    "DELIVERY_AGENT_ASSIGNED",
    "INVESTIGATION_IN_PROGRESS",
    "INVESTIGATION_COMPLETED",
    "FORWARDED_TO_SUPERVISOR",
    "AWAITING_DELIVERY_AGENT_FEEDBACK",
    "READY_FOR_SUPERVISOR_REVIEW",
    "ADDITIONAL_INVESTIGATION_REQUIRED",
    "ACCEPTED",
    "REJECTED",
)

TERMINAL_DECISION_STATUSES = {"ACCEPTED", "REJECTED"}

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "NEW": {"DELIVERY_AGENT_ASSIGNED", "INVESTIGATION_IN_PROGRESS"},
    "DELIVERY_AGENT_ASSIGNED": {"INVESTIGATION_IN_PROGRESS", "INVESTIGATION_COMPLETED", "DELIVERY_AGENT_ASSIGNED"},
    "INVESTIGATION_IN_PROGRESS": {"INVESTIGATION_COMPLETED", "ADDITIONAL_INVESTIGATION_REQUIRED"},
    "INVESTIGATION_COMPLETED": {
        "INVESTIGATION_IN_PROGRESS",
        "FORWARDED_TO_SUPERVISOR",
        "AWAITING_DELIVERY_AGENT_FEEDBACK",
        "READY_FOR_SUPERVISOR_REVIEW",
        "ADDITIONAL_INVESTIGATION_REQUIRED",
    },
    "FORWARDED_TO_SUPERVISOR": {
        "AWAITING_DELIVERY_AGENT_FEEDBACK",
        "READY_FOR_SUPERVISOR_REVIEW",
        "ADDITIONAL_INVESTIGATION_REQUIRED",
        "ACCEPTED",
        "REJECTED",
    },
    "AWAITING_DELIVERY_AGENT_FEEDBACK": {
        "READY_FOR_SUPERVISOR_REVIEW",
        "ADDITIONAL_INVESTIGATION_REQUIRED",
        "INVESTIGATION_IN_PROGRESS",
    },
    "READY_FOR_SUPERVISOR_REVIEW": {
        "ACCEPTED",
        "REJECTED",
        "ADDITIONAL_INVESTIGATION_REQUIRED",
        "AWAITING_DELIVERY_AGENT_FEEDBACK",
    },
    "ADDITIONAL_INVESTIGATION_REQUIRED": {
        "INVESTIGATION_IN_PROGRESS",
        "INVESTIGATION_COMPLETED",
    },
    "ACCEPTED": set(),
    "REJECTED": set(),
}


def validate_status_transition(current_status: str, next_status: str) -> None:
    if next_status not in WORKFLOW_STATUSES:
        raise ValueError(f"Unsupported claim workflow status '{next_status}'.")
    if current_status == next_status:
        return
    allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status)
    if allowed is None:
        # Allow controlled transition from pre-migration legacy status values if encountered
        return
    if next_status not in allowed:
        raise ValueError(f"Invalid workflow state transition from '{current_status}' to '{next_status}'.")


def derive_post_investigation_or_forwarding_status(
    claim: dict[str, Any],
    *,
    forwarded: bool,
    feedback_submitted: bool,
) -> str:
    """Derive canonical workflow status consistently regardless of investigation vs feedback order."""
    cur_status = str(claim.get("status") or "NEW")
    if cur_status in TERMINAL_DECISION_STATUSES:
        return cur_status
    if forwarded:
        if feedback_submitted:
            return "READY_FOR_SUPERVISOR_REVIEW"
        return "AWAITING_DELIVERY_AGENT_FEEDBACK"
    return "INVESTIGATION_COMPLETED"


def record_workflow_status_change(
    db: Database,
    *,
    claim_id: str,
    from_status: str,
    to_status: str,
    actor: dict[str, Any] | None,
    reason: str,
    is_synthetic: bool = False,
) -> None:
    """Append workflow status transition history on claim document and emit CLAIM_STATUS_CHANGED audit event."""
    if not to_status:
        return
    now = datetime.now(timezone.utc)
    entry = {
        "history_id": f"WFL-{uuid4().hex[:8].upper()}",
        "from_status": from_status,
        "to_status": to_status,
        "actor_id": (actor or {}).get("user_code", "SYSTEM"),
        "actor_email": (actor or {}).get("email", "system@returnshield.in"),
        "reason": reason,
        "changed_at": now.isoformat(),
    }
    db["return_claims"].update_one(
        {"claim_id": claim_id},
        {"$push": {"workflow_history": entry}},
    )
    if from_status != to_status:
        record_audit_event(
            db,
            actor_id=(actor or {}).get("user_code", "SYSTEM"),
            actor_email=(actor or {}).get("email", "system@returnshield.in"),
            event_type="CLAIM_STATUS_CHANGED",
            record_ref=claim_id,
            details={"from_status": from_status, "to_status": to_status, "reason": reason},
            is_synthetic=is_synthetic,
        )


def is_delivery_agent_eligible(user_doc: dict[str, Any] | None) -> bool:
    if not user_doc:
        return False
    if user_doc.get("role") != "Delivery Agent":
        return False
    if not bool(user_doc.get("is_active", False)):
        return False
    if resolve_access_status(user_doc) != "allowed":
        return False
    if user_doc.get("email_verified") is not True:
        return False
    email = str(user_doc.get("email") or "").strip()
    if not email or not EMAIL_PATTERN.match(email):
        return False
    return True


def find_eligible_delivery_agents(db: Database) -> list[dict[str, Any]]:
    candidates = list(
        db["users"]
        .find(
            {
                "role": "Delivery Agent",
                "is_active": True,
                "email_verified": True,
            },
            {"password_hash": 0, "token_version": 0},
        )
        .sort("user_code", ASCENDING)
    )
    return [u for u in candidates if is_delivery_agent_eligible(u)]


def select_random_eligible_delivery_agent(db: Database) -> dict[str, Any] | None:
    eligible = find_eligible_delivery_agents(db)
    if not eligible:
        return None
    return secrets.choice(eligible)


def record_assignment_history(
    db: Database,
    *,
    claim_id: str,
    previous_agent_id: str | None,
    new_agent_id: str | None,
    method: str,
    assigned_by_id: str,
    assigned_by_email: str,
    reason: str,
    status_result: str,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    doc = {
        "assignment_id": f"ASN-{uuid4().hex[:8].upper()}",
        "claim_id": claim_id,
        "previous_delivery_agent_id": previous_agent_id,
        "new_delivery_agent_id": new_agent_id,
        "assignment_method": method,
        "status": status_result,
        "assigned_by_id": assigned_by_id,
        "assigned_by_email": assigned_by_email,
        "reason": reason,
        "assigned_at": now,
    }
    db["assignment_history"].insert_one(doc)
    return doc


def assign_delivery_agent_atomically(
    db: Database,
    *,
    claim_id: str,
    agent_doc: dict[str, Any],
    actor: dict[str, Any],
    method: str,
    reason: str,
    require_unassigned: bool = True,
) -> dict[str, Any] | None:
    """Concurrency-safe conditional update preventing double/race assignment."""
    now = datetime.now(timezone.utc)
    target_agent_id = agent_doc["user_code"]
    query: dict[str, Any] = {"claim_id": claim_id}
    if require_unassigned:
        query["$or"] = [
            {"assigned_delivery_agent_id": None},
            {"assigned_delivery_agent_id": {"$exists": False}},
            {"assigned_delivery_agent_id": ""},
        ]

    current_claim = db["return_claims"].find_one({"claim_id": claim_id})
    prev_agent_id = (current_claim or {}).get("assigned_delivery_agent_id")
    cur_status = (current_claim or {}).get("status", "NEW")
    next_epoch = int((current_claim or {}).get("assignment_epoch") or 0) + 1

    update_fields: dict[str, Any] = {
        "assigned_delivery_agent_id": target_agent_id,
        "assignment_status": "assigned",
        "assignment_method": method,
        "assigned_at": now,
        "assignment_epoch": next_epoch,
        "assignment_email_status": "pending",
        "assignment_delivery_state": "QUEUED",
        "assignment_email_error": None,
        "updated_at": now,
    }
    if (current_claim or {}).get("forwarded_to_supervisor"):
        update_fields["report_email_status"] = "pending"
        update_fields["report_delivery_state"] = "QUEUED"
        update_fields["report_email_error"] = None
    if cur_status in ("NEW", "Queued for Agent Scoring"):
        update_fields["status"] = "DELIVERY_AGENT_ASSIGNED"
    if (current_claim or {}).get("delivery_feedback_status") in (None, "not_assigned"):
        update_fields["delivery_feedback_status"] = "pending"

    updated = db["return_claims"].find_one_and_update(
        query,
        {"$set": update_fields},
        return_document=True,
    )
    if updated is None:
        return None

    # Invalidate obsolete email idempotency locks from prior assignments/recipients immediately.
    db["email_deliveries"].update_many(
        {
            "claim_id": claim_id,
            "notification_type": {"$in": ["claim_assignment", "investigation_report", None]},
            "dedup_active": True,
        },
        {"$set": {"dedup_active": False}},
    )

    record_assignment_history(
        db,
        claim_id=claim_id,
        previous_agent_id=prev_agent_id,
        new_agent_id=target_agent_id,
        method=method,
        assigned_by_id=actor["user_code"],
        assigned_by_email=actor["email"],
        reason=reason,
        status_result="assigned",
    )
    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="DELIVERY_AGENT_REASSIGNED" if prev_agent_id else "DELIVERY_AGENT_ASSIGNED",
        record_ref=claim_id,
        details={
            "previous_delivery_agent_id": prev_agent_id,
            "assigned_delivery_agent_id": target_agent_id,
            "assignment_method": method,
            "reason": reason,
        },
        is_synthetic=bool(updated.get("is_synthetic", False)),
    )
    return updated


def migrate_delivery_feedback_uniqueness(db: Database) -> dict[str, Any]:
    """
    Safely consolidate any duplicate active delivery_feedback records per claim_id WITHOUT deleting
    historical records or evidence, preserving version history prior to enforcing the partial unique index.
    """
    now = datetime.now(timezone.utc)
    claims_deduplicated = 0
    historical_marked = 0
    normalized_single = 0

    all_fb = list(db["delivery_feedback"].find().sort([("submitted_at", 1), ("_id", 1)]))
    by_claim: dict[str, list[dict[str, Any]]] = {}
    for doc in all_fb:
        cid = str(doc.get("claim_id") or "")
        if cid:
            by_claim.setdefault(cid, []).append(doc)

    for cid, docs in by_claim.items():
        if len(docs) == 1:
            only = docs[0]
            if only.get("is_active") is not True or "version" not in only:
                db["delivery_feedback"].update_one(
                    {"_id": only["_id"]},
                    {"$set": {"is_active": True, "version": int(only.get("version") or 1)}},
                )
                normalized_single += 1
        else:
            # Prefer already-active newest doc, else newest overall doc
            active_docs = [d for d in docs if d.get("is_active") is True]
            if len(active_docs) == 1 and all("is_active" in d for d in docs):
                canonical = active_docs[0]
            else:
                canonical = docs[-1]
                claims_deduplicated += 1
                total_v = len(docs)
                for idx, d in enumerate(docs, start=1):
                    is_canon = d["_id"] == canonical["_id"]
                    upd: dict[str, Any] = {
                        "is_active": is_canon,
                        "version": int(d.get("version") or idx),
                    }
                    if not is_canon:
                        upd.setdefault("superseded_by", canonical.get("feedback_id"))
                        upd.setdefault("superseded_at", now)
                        upd.setdefault("superseded_reason", "Legacy duplicate consolidated safely by migration")
                        historical_marked += 1
                    else:
                        upd["version"] = total_v
                    db["delivery_feedback"].update_one({"_id": d["_id"]}, {"$set": upd})

                claim_doc = db["return_claims"].find_one({"claim_id": cid}) or {}
                if not claim_doc.get("delivery_feedback_reopened"):
                    db["return_claims"].update_one(
                        {"claim_id": cid},
                        {
                            "$set": {
                                "latest_feedback_id": canonical.get("feedback_id"),
                                "delivery_feedback_submitted_at": canonical.get("submitted_at") or now,
                                "delivery_feedback_status": "submitted",
                                "delivery_feedback_locked": True,
                            }
                        },
                    )
                record_audit_event(
                    db,
                    actor_id="SYSTEM",
                    actor_email="system@returnshield.in",
                    event_type="DELIVERY_FEEDBACK_DUPLICATES_MIGRATED",
                    record_ref=cid,
                    details={
                        "canonical_feedback_id": canonical.get("feedback_id"),
                        "total_records_preserved": len(docs),
                    },
                    is_synthetic=bool((claim_doc or {}).get("is_synthetic", False)),
                )

    return {
        "claims_deduplicated": claims_deduplicated,
        "historical_marked": historical_marked,
        "normalized_single": normalized_single,
    }


def migrate_legacy_workflow_data(db: Database) -> dict[str, Any]:
    """Idempotent backward-compatible migration of existing claims without deleting or resetting MongoDB records."""
    now = datetime.now(timezone.utc)
    migrated = 0
    flagged_unassigned = 0
    dedup_report = migrate_delivery_feedback_uniqueness(db)

    legacy_status_map = {
        "Approved Legitimate": ("ACCEPTED", True, "completed", "accepted", "submitted"),
        "Confirmed Fraud": ("REJECTED", True, "completed", "rejected", "submitted"),
        "Escalated to Supervisor": ("AWAITING_DELIVERY_AGENT_FEEDBACK", True, "forwarded", "awaiting_feedback", "pending"),
        "Pending Analyst Review": ("INVESTIGATION_COMPLETED", False, "completed", "pending", "pending"),
        "Awaiting Evidence": ("INVESTIGATION_COMPLETED", False, "completed", "pending", "pending"),
        "Closed Inconclusive": ("INVESTIGATION_COMPLETED", False, "completed", "pending", "pending"),
        "In Investigation": ("INVESTIGATION_IN_PROGRESS", False, "in_progress", "pending", "pending"),
        "Queued for Agent Scoring": ("NEW", False, "pending", "pending", "pending"),
    }

    for claim in db["return_claims"].find():
        updates: dict[str, Any] = {}
        cur_status = str(claim.get("status") or "NEW")
        dlv_id = (claim.get("assigned_delivery_agent_id") or "").strip() or None

        if "investigation_status" not in claim or cur_status in legacy_status_map:
            mapped = legacy_status_map.get(cur_status)
            if mapped:
                new_st, fwd, inv_st, sup_st, fb_st = mapped
                if not claim.get("latest_investigation_id") and new_st == "INVESTIGATION_COMPLETED":
                    new_st = "DELIVERY_AGENT_ASSIGNED" if dlv_id else "NEW"
                    inv_st = "pending"
                if cur_status in legacy_status_map:
                    updates["legacy_status"] = cur_status
                    updates["status"] = new_st
                updates.setdefault("forwarded_to_supervisor", fwd)
                updates.setdefault("investigation_status", inv_st)
                updates.setdefault("supervisor_review_status", sup_st)
                if dlv_id is None and new_st not in TERMINAL_DECISION_STATUSES:
                    updates.setdefault("delivery_feedback_status", "not_assigned")
                else:
                    updates.setdefault("delivery_feedback_status", fb_st)
            else:
                updates.setdefault("forwarded_to_supervisor", False)
                updates.setdefault("investigation_status", "completed" if claim.get("latest_investigation_id") else "pending")
                updates.setdefault("supervisor_review_status", "pending")
                updates.setdefault("delivery_feedback_status", "pending" if dlv_id else "not_assigned")

        if "assignment_status" not in claim:
            if dlv_id:
                updates["assignment_status"] = "assigned"
                updates.setdefault("assignment_method", "seeded_or_migrated")
                updates.setdefault("assigned_at", claim.get("created_at") or now)
            else:
                updates["assignment_status"] = "delivery_assignment_pending"
                updates.setdefault("assignment_method", None)
                if cur_status not in TERMINAL_DECISION_STATUSES:
                    flagged_unassigned += 1

        if "delivery_feedback_locked" not in claim:
            has_active_fb = (
                claim.get("delivery_feedback_status") == "submitted"
                and db["delivery_feedback"].count_documents({"claim_id": claim.get("claim_id"), "is_active": True}) > 0
            )
            if has_active_fb and not claim.get("delivery_feedback_reopened"):
                updates["delivery_feedback_locked"] = True

        if updates:
            db["return_claims"].update_one({"_id": claim["_id"]}, {"$set": updates})
            migrated += 1

    return {
        "migrated_claims": migrated,
        "flagged_unassigned": flagged_unassigned,
        **dedup_report,
    }
