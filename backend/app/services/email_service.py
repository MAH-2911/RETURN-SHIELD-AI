from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr
import hashlib
import html
import inspect
import logging
import os
import re
import secrets
import smtplib
import ssl
import tempfile
import time
from typing import Any
from uuid import uuid4
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.audit.logger import record_audit_event
from app.core.config import get_settings
from app.core.security import resolve_access_status
from app.database.mongodb import mongo_manager, serialize_doc
from app.services.report_service import compute_report_version, generate_delivery_agent_pdf

logger = logging.getLogger("return_shield_ai.email")

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _sanitize_smtp_error(exc: Any, *secrets_to_scrub: str) -> str:
    msg = str(exc or "SMTP delivery error")
    settings = get_settings()
    candidates = [settings.SMTP_PASSWORD, settings.GEMINI_API_KEY, settings.LLM_API_KEY, *secrets_to_scrub]
    for sec in candidates:
        clean = (sec or "").strip()
        if clean and clean in msg:
            msg = msg.replace(clean, "[REDACTED]")
    return msg[:280]


def _build_assignment_email_body(
    *,
    delivery_agent_name: str,
    claim_id: str,
    order_id: str,
    product_name: str,
    product_sku: str,
    hub_city: str,
    hub_pin: str,
) -> str:
    return (
        f"Dear {delivery_agent_name},\n\n"
        "A new customer return claim has been automatically assigned to your Delivery Agent account for physical intake inspection.\n\n"
        f"Claim ID: {claim_id}\n"
        f"Order ID: {order_id}\n"
        f"Product: {product_name} ({product_sku})\n"
        f"Pickup / Hub Location: {hub_city} - {hub_pin}\n\n"
        "Action Required:\n"
        "1. Open the Return Shield AI Delivery Inspection Portal (/delivery-portal).\n"
        "2. Inspect outer parcel seal integrity, packaging condition, and item contents.\n"
        "3. Capture and upload at least one clear inspection photograph and submit your operational feedback.\n\n"
        "Note: An investigation report is not attached yet because the fraud investigation has not been completed.\n\n"
        "Regards,\n"
        "RETURN SHIELD AI\n"
        "Automated Assignment System"
    )


def _build_report_email_body(
    *,
    delivery_agent_name: str,
    claim_id: str,
    order_id: str,
    product_name: str,
    return_status: str,
) -> str:
    return (
        f"Dear {delivery_agent_name},\n\n"
        "An operational return-handling dossier has been generated for a return claim assigned to you following investigation forwarding.\n\n"
        f"Claim ID: {claim_id}\n"
        f"Order ID: {order_id}\n"
        f"Product: {product_name}\n"
        f"Return Status: {return_status}\n\n"
        "Please review the attached delivery-safe PDF document, follow the return-handling requirements, "
        "and submit your operational inspection feedback with at least one inspection photograph in the Delivery Inspection Portal (/delivery-portal).\n\n"
        "Regards,\n"
        "RETURN SHIELD AI\n"
        "Automated Investigation System"
    )


def _normalize_smtp_password(host: str, raw_password: str) -> str:
    """Strip accidental quotes/whitespace; collapse space-separated Gmail App Password blocks."""
    pw = (raw_password or "").strip()
    if len(pw) >= 2 and ((pw[0] == '"' and pw[-1] == '"') or (pw[0] == "'" and pw[-1] == "'")):
        pw = pw[1:-1].strip()
    if "gmail" in (host or "").lower() and any(ch.isspace() for ch in pw):
        pw = "".join(pw.split())
    return pw


def _authenticate_smtp(server: Any, username: str, password: str) -> None:
    """
    Authenticate cleanly on the SMTP session.
    For real smtplib.SMTP sessions advertising AUTH PLAIN (such as Gmail), send AUTH PLAIN directly
    so a 535 BadCredentials rejection raises SMTPAuthenticationError immediately instead of triggering
    smtplib.login()'s multi-mechanism fallback (which causes Gmail to close the socket with SMTPServerDisconnected).
    """
    auth_caps = str(getattr(server, "esmtp_features", {}).get("auth", "")).upper().split()
    if isinstance(server, smtplib.SMTP) and "PLAIN" in auth_caps and hasattr(server, "auth"):
        code, resp = server.auth(
            "PLAIN",
            lambda _challenge=None: f"\0{username}\0{password}",
            initial_response_ok=True,
        )
        if code not in (235, 503):
            raise smtplib.SMTPAuthenticationError(code, resp)
        return
    server.login(username, password)


def _send_via_smtp_with_retries(
    *,
    msg: EmailMessage,
    host: str,
    port: int,
    username: str,
    password: str,
    use_tls: bool,
    timeout_sec: float,
    max_retries: int,
) -> tuple[bool, int, str | None]:
    attempts = 0
    total_allowed = max(1, max_retries + 1)
    clean_password = _normalize_smtp_password(host, password)
    tls_ctx = ssl.create_default_context()

    while attempts < total_allowed:
        attempts += 1
        try:
            if int(port) == 465:
                ssl_kwargs: dict[str, Any] = {"timeout": timeout_sec}
                if "context" in inspect.signature(smtplib.SMTP_SSL.__init__).parameters:
                    ssl_kwargs["context"] = tls_ctx
                with smtplib.SMTP_SSL(host, int(port), **ssl_kwargs) as server:
                    server.ehlo()
                    if username:
                        _authenticate_smtp(server, username, clean_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(host, int(port), timeout=timeout_sec) as server:
                    server.ehlo()
                    if use_tls:
                        if "context" in inspect.signature(server.starttls).parameters:
                            server.starttls(context=tls_ctx)
                        else:
                            server.starttls()
                        server.ehlo()
                    if username:
                        _authenticate_smtp(server, username, clean_password)
                    server.send_message(msg)
            return True, attempts, None
        except smtplib.SMTPAuthenticationError:
            if "gmail" in (host or "").lower() and len(clean_password) != 16:
                return (
                    False,
                    attempts,
                    f"SMTP authentication failed (535 5.7.8): Verify SMTP_USERNAME and ensure SMTP_PASSWORD in .env is a complete 16-character Gmail App Password (detected {len(clean_password)} chars).",
                )
            return False, attempts, "SMTP authentication failed. Verify SMTP_USERNAME and SMTP_PASSWORD/App Password."
        except (TimeoutError, smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, OSError) as exc:
            err_name = type(exc).__name__
            if attempts >= total_allowed:
                if isinstance(exc, TimeoutError):
                    return False, attempts, f"SMTP connection timed out after {attempts} attempt(s)."
                return False, attempts, _sanitize_smtp_error(f"Temporary SMTP delivery failure ({err_name}): {exc}", password, clean_password)
            time.sleep(min(0.35 * attempts, 1.0))
        except smtplib.SMTPResponseException as exc:
            if 400 <= getattr(exc, "smtp_code", 0) < 500 and attempts < total_allowed:
                time.sleep(min(0.35 * attempts, 1.0))
                continue
            return False, attempts, _sanitize_smtp_error(
                f"SMTP server error ({getattr(exc, 'smtp_code', 'err')}): {exc}", password, clean_password
            )
        except smtplib.SMTPException as exc:
            return False, attempts, _sanitize_smtp_error(f"SMTP protocol error ({type(exc).__name__}): {exc}", password, clean_password)
        except Exception as exc:
            return False, attempts, _sanitize_smtp_error(f"Unexpected mail transport failure ({type(exc).__name__}).", password, clean_password)

    return False, attempts, "SMTP delivery did not complete."


def _record_delivery_attempt(
    db: Database,
    *,
    claim_id: str,
    notification_type: str,
    idempotency_key: str | None,
    report_id: str | None,
    report_version: str | None,
    status_value: str,
    recipient_agent_id: str | None,
    recipient_name: str | None,
    recipient_email: str | None,
    trigger_mode: str,
    actor: dict[str, Any],
    attempt_count: int = 0,
    error_message: str | None = None,
    duplicate_prevented: bool = False,
    dedup_active: bool = False,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    delivery_id = f"EML-{uuid4().hex[:8].upper()}"
    doc = {
        "delivery_id": delivery_id,
        "claim_id": claim_id,
        "notification_type": notification_type,
        "idempotency_key": idempotency_key,
        "dedup_active": dedup_active,
        "report_id": report_id,
        "report_version": report_version,
        "status": status_value,
        "recipient_agent_id": recipient_agent_id,
        "recipient_name": recipient_name,
        "recipient_email": recipient_email,
        "trigger_mode": trigger_mode,
        "triggered_by_id": actor.get("user_code"),
        "triggered_by_email": actor.get("email"),
        "attempt_count": attempt_count,
        "error_message": error_message,
        "duplicate_prevented": duplicate_prevented,
        "sent_at": now if status_value == "sent" else None,
        "created_at": now,
    }
    db["email_deliveries"].insert_one(doc)
    return serialize_doc(doc) or {}


def _reserve_idempotent_slot(
    db: Database,
    *,
    claim_id: str,
    notification_type: str,
    idempotency_key: str,
    report_id: str | None,
    report_version: str | None,
    recipient_agent_id: str,
    recipient_name: str,
    recipient_email: str,
    trigger_mode: str,
    actor: dict[str, Any],
    force_resend: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """
    Atomically claim an idempotent dispatch slot using the MongoDB partial unique index
    on `email_deliveries(idempotency_key)` where `dedup_active=True`.
    Returns `(reserved_doc, duplicate_existing_doc)`.
    """
    if force_resend:
        db["email_deliveries"].update_many(
            {"idempotency_key": idempotency_key, "dedup_active": True},
            {"$set": {"dedup_active": False}},
        )

    now = datetime.now(timezone.utc)
    delivery_id = f"EML-{uuid4().hex[:8].upper()}"
    doc = {
        "delivery_id": delivery_id,
        "claim_id": claim_id,
        "notification_type": notification_type,
        "idempotency_key": idempotency_key,
        "dedup_active": True,
        "report_id": report_id,
        "report_version": report_version,
        "status": "in_progress",
        "recipient_agent_id": recipient_agent_id,
        "recipient_name": recipient_name,
        "recipient_email": recipient_email,
        "trigger_mode": trigger_mode,
        "triggered_by_id": actor.get("user_code"),
        "triggered_by_email": actor.get("email"),
        "attempt_count": 0,
        "error_message": None,
        "duplicate_prevented": False,
        "sent_at": None,
        "created_at": now,
    }
    try:
        db["email_deliveries"].insert_one(doc)
        return doc, None
    except DuplicateKeyError:
        existing = db["email_deliveries"].find_one(
            {"idempotency_key": idempotency_key, "dedup_active": True},
            sort=[("created_at", -1)],
        )
        res = serialize_doc(existing) or {}
        res["duplicate_prevented"] = True
        return None, res


def _validate_recipient_agent(
    db: Database,
    *,
    claim_id: str,
    claim: dict[str, Any],
    notification_type: str,
    report_id: str | None,
    report_version: str | None,
    trigger_mode: str,
    actor: dict[str, Any],
    failure_audit_event: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    assigned_agent_id = str(claim.get("assigned_delivery_agent_id") or "").strip()
    if not assigned_agent_id:
        record = _record_delivery_attempt(
            db,
            claim_id=claim_id,
            notification_type=notification_type,
            idempotency_key=None,
            report_id=report_id,
            report_version=report_version,
            status_value="recipient_not_assigned",
            recipient_agent_id=None,
            recipient_name=None,
            recipient_email=None,
            trigger_mode=trigger_mode,
            actor=actor,
            error_message="No delivery agent is assigned to this claim.",
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type=failure_audit_event,
            record_ref=claim_id,
            details={"reason": "recipient_not_assigned", "notification_type": notification_type},
        )
        return None, record

    agent = db["users"].find_one({"user_code": assigned_agent_id})
    if not agent or agent.get("role") != "Delivery Agent":
        msg = "Assigned delivery agent record was not found or does not hold Delivery Agent role."
        record = _record_delivery_attempt(
            db,
            claim_id=claim_id,
            notification_type=notification_type,
            idempotency_key=None,
            report_id=report_id,
            report_version=report_version,
            status_value="failed",
            recipient_agent_id=assigned_agent_id,
            recipient_name=agent.get("full_name") if agent else None,
            recipient_email=None,
            trigger_mode=trigger_mode,
            actor=actor,
            error_message=msg,
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type=failure_audit_event,
            record_ref=claim_id,
            details={"delivery_id": record["delivery_id"], "recipient_agent_id": assigned_agent_id, "reason": "invalid_delivery_agent"},
        )
        return None, record

    agent_name = str(agent.get("full_name") or "Assigned Delivery Agent")
    recipient_email = str(agent.get("email") or "").strip()

    if not agent.get("is_active", False) or resolve_access_status(agent) != "allowed":
        msg = "Assigned delivery agent account is inactive or access-denied."
        record = _record_delivery_attempt(
            db,
            claim_id=claim_id,
            notification_type=notification_type,
            idempotency_key=None,
            report_id=report_id,
            report_version=report_version,
            status_value="failed",
            recipient_agent_id=assigned_agent_id,
            recipient_name=agent_name,
            recipient_email=recipient_email or None,
            trigger_mode=trigger_mode,
            actor=actor,
            error_message=msg,
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type=failure_audit_event,
            record_ref=claim_id,
            details={"delivery_id": record["delivery_id"], "recipient_agent_id": assigned_agent_id, "reason": "recipient_inactive"},
        )
        return None, record

    if not recipient_email or not EMAIL_PATTERN.match(recipient_email) or agent.get("email_verified") is not True:
        msg = "Assigned delivery agent email address is missing or unverified."
        record = _record_delivery_attempt(
            db,
            claim_id=claim_id,
            notification_type=notification_type,
            idempotency_key=None,
            report_id=report_id,
            report_version=report_version,
            status_value="failed",
            recipient_agent_id=assigned_agent_id,
            recipient_name=agent_name,
            recipient_email=recipient_email or None,
            trigger_mode=trigger_mode,
            actor=actor,
            error_message=msg,
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type=failure_audit_event,
            record_ref=claim_id,
            details={"delivery_id": record["delivery_id"], "recipient_agent_id": assigned_agent_id, "reason": "unverified_or_missing_email"},
        )
        return None, record

    return agent, None


def _publish_email_sync(claim_id: str, assigned_agent_id: str | None, notification_type: str, status_value: str) -> None:
    try:
        from app.api.routes.events import publish_workflow_event
        publish_workflow_event(
            "email_status_updated",
            claim_id,
            assigned_delivery_agent_id=assigned_agent_id,
            extra={"notification_type": notification_type, "email_status": status_value},
        )
    except Exception:
        pass


def dispatch_assignment_notification(
    db: Database,
    *,
    claim_id: str,
    actor: dict[str, Any],
    trigger_mode: str = "automatic_claim_creation",
    force_resend: bool = False,
) -> dict[str, Any]:
    """
    Send initial claim-assignment notification email to the assigned Delivery Agent.
    Never attaches an investigation report PDF (investigation has not yet run).
    Enforces atomic MongoDB idempotency per `(claim_id, assigned_agent_id)` unless `force_resend=True`.
    """
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        return {"status": "failed", "error_message": "Claim not found."}

    agent, fail_record = _validate_recipient_agent(
        db,
        claim_id=claim_id,
        claim=claim,
        notification_type="claim_assignment",
        report_id=None,
        report_version=None,
        trigger_mode=trigger_mode,
        actor=actor,
        failure_audit_event="ASSIGNMENT_NOTIFICATION_FAILED",
    )
    if fail_record is not None or agent is None:
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "assignment_email_status": (fail_record or {}).get("status", "failed"),
                    "assignment_email_error": (fail_record or {}).get("error_message"),
                }
            },
        )
        _publish_email_sync(claim_id, claim.get("assigned_delivery_agent_id"), "claim_assignment", (fail_record or {}).get("status", "failed"))
        return fail_record or {}

    assigned_agent_id = agent["user_code"]
    agent_name = str(agent.get("full_name") or "Assigned Delivery Agent")
    recipient_email = str(agent.get("email") or "").strip()
    idempotency_key = f"assignment:{claim_id}:{assigned_agent_id}"

    reserved, dup = _reserve_idempotent_slot(
        db,
        claim_id=claim_id,
        notification_type="claim_assignment",
        idempotency_key=idempotency_key,
        report_id=None,
        report_version=None,
        recipient_agent_id=assigned_agent_id,
        recipient_name=agent_name,
        recipient_email=recipient_email,
        trigger_mode=trigger_mode,
        actor=actor,
        force_resend=force_resend,
    )
    if dup is not None:
        return dup

    settings = get_settings()
    smtp_host = (settings.SMTP_HOST or "").strip()
    smtp_username = (settings.SMTP_USERNAME or "").strip()
    smtp_password = (settings.SMTP_PASSWORD or "").strip()
    smtp_from_email = (settings.SMTP_FROM_EMAIL or smtp_username).strip()
    smtp_from_name = (settings.SMTP_FROM_NAME or "RETURN SHIELD AI").strip()

    now = datetime.now(timezone.utc)
    if not smtp_host or not smtp_from_email:
        msg = "SMTP service is not configured (SMTP_HOST and SMTP_FROM_EMAIL required in .env)."
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {"$set": {"status": "failed", "dedup_active": False, "error_message": msg}},
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {"$set": {"assignment_email_status": "failed", "assignment_email_error": msg}},
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="ASSIGNMENT_NOTIFICATION_FAILED",
            record_ref=claim_id,
            details={"delivery_id": reserved["delivery_id"], "reason": "smtp_not_configured"},
        )
        _publish_email_sync(claim_id, assigned_agent_id, "claim_assignment", "failed")
        return serialize_doc(db["email_deliveries"].find_one({"delivery_id": reserved["delivery_id"]})) or {}

    order = db["orders"].find_one({"order_id": claim.get("order_id")}) or {}
    customer = db["customers"].find_one({"customer_id": claim.get("customer_id")}) or {}
    order_id = str(order.get("order_id") or claim.get("order_id") or "N/A")
    product_name = str(claim.get("product_name") or "Product")
    product_sku = str(claim.get("product_sku") or order.get("sku") or "N/A")
    hub_city = str(order.get("shipping_city") or customer.get("city") or "N/A")
    hub_pin = str(order.get("shipping_pin") or customer.get("pin_code") or "N/A")

    email_msg = EmailMessage()
    email_msg["Subject"] = f"RETURN SHIELD AI - New Return Inspection Assignment - {claim_id}"
    email_msg["From"] = formataddr((smtp_from_name, smtp_from_email))
    email_msg["To"] = formataddr((agent_name, recipient_email))
    email_msg.set_content(
        _build_assignment_email_body(
            delivery_agent_name=agent_name,
            claim_id=claim_id,
            order_id=order_id,
            product_name=product_name,
            product_sku=product_sku,
            hub_city=hub_city,
            hub_pin=hub_pin,
        )
    )

    sent_ok, attempts, err_msg = _send_via_smtp_with_retries(
        msg=email_msg,
        host=smtp_host,
        port=int(settings.SMTP_PORT),
        username=smtp_username,
        password=smtp_password,
        use_tls=bool(settings.SMTP_USE_TLS),
        timeout_sec=float(settings.SMTP_TIMEOUT_SECONDS),
        max_retries=int(settings.SMTP_MAX_RETRIES),
    )
    done_at = datetime.now(timezone.utc)
    if sent_ok:
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {
                "$set": {
                    "status": "sent",
                    "dedup_active": True,
                    "attempt_count": attempts,
                    "sent_at": done_at,
                    "error_message": None,
                }
            },
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "assignment_email_status": "sent",
                    "assignment_email_sent_at": done_at,
                    "assignment_email_error": None,
                }
            },
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="ASSIGNMENT_NOTIFICATION_SENT",
            record_ref=claim_id,
            details={
                "delivery_id": reserved["delivery_id"],
                "recipient_agent_id": assigned_agent_id,
                "attempts": attempts,
            },
        )
        _publish_email_sync(claim_id, assigned_agent_id, "claim_assignment", "sent")
    else:
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {
                "$set": {
                    "status": "failed",
                    "dedup_active": False,
                    "attempt_count": attempts,
                    "error_message": err_msg,
                }
            },
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "assignment_email_status": "failed",
                    "assignment_email_error": err_msg,
                }
            },
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="ASSIGNMENT_NOTIFICATION_FAILED",
            record_ref=claim_id,
            details={
                "delivery_id": reserved["delivery_id"],
                "recipient_agent_id": assigned_agent_id,
                "attempts": attempts,
                "reason": err_msg,
            },
        )
        _publish_email_sync(claim_id, assigned_agent_id, "claim_assignment", "failed")

    return serialize_doc(db["email_deliveries"].find_one({"delivery_id": reserved["delivery_id"]})) or {}


def dispatch_delivery_agent_report(
    db: Database,
    *,
    claim_id: str,
    report: dict[str, Any],
    actor: dict[str, Any],
    trigger_mode: str = "automatic_forwarding",
    force_resend: bool = False,
) -> dict[str, Any]:
    """
    Identify the claim's assigned Delivery Agent, generate a privacy-filtered PDF via a secure temporary file,
    enforce atomic duplicate-send prevention per `(claim_id, report_version)` unless `force_resend=True`,
    deliver via SMTP, record status in MongoDB, and emit tamper-evident audit logs.
    """
    claim = report.get("claim") or {}
    order = report.get("order") or {}
    report_id = str(report.get("report_id") or f"RPT-{claim_id.replace('CLM-', '')}")
    report_version = compute_report_version(report)

    agent, fail_record = _validate_recipient_agent(
        db,
        claim_id=claim_id,
        claim=claim,
        notification_type="investigation_report",
        report_id=report_id,
        report_version=report_version,
        trigger_mode=trigger_mode,
        actor=actor,
        failure_audit_event="EMAIL_REPORT_FAILED",
    )
    if fail_record is not None or agent is None:
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "report_email_status": (fail_record or {}).get("status", "failed"),
                    "report_email_error": (fail_record or {}).get("error_message"),
                }
            },
        )
        _publish_email_sync(claim_id, claim.get("assigned_delivery_agent_id"), "investigation_report", (fail_record or {}).get("status", "failed"))
        return fail_record or {}

    assigned_agent_id = agent["user_code"]
    agent_name = str(agent.get("full_name") or "Assigned Delivery Agent")
    recipient_email = str(agent.get("email") or "").strip()
    idempotency_key = f"report:{claim_id}:{report_version}:{assigned_agent_id}"

    reserved, dup = _reserve_idempotent_slot(
        db,
        claim_id=claim_id,
        notification_type="investigation_report",
        idempotency_key=idempotency_key,
        report_id=report_id,
        report_version=report_version,
        recipient_agent_id=assigned_agent_id,
        recipient_name=agent_name,
        recipient_email=recipient_email,
        trigger_mode=trigger_mode,
        actor=actor,
        force_resend=force_resend,
    )
    if dup is not None:
        return dup

    # Generate & validate delivery-agent-specific privacy-filtered PDF before opening SMTP
    try:
        pdf_bytes = generate_delivery_agent_pdf(report, agent)
        if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
            raise ValueError("Generated output did not produce a valid PDF document.")
    except Exception as exc:
        msg = _sanitize_smtp_error(f"Delivery-agent PDF generation failed: {type(exc).__name__}")
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {"$set": {"status": "failed", "dedup_active": False, "error_message": msg}},
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {"$set": {"report_email_status": "failed", "report_email_error": msg}},
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="EMAIL_REPORT_FAILED",
            record_ref=claim_id,
            details={"delivery_id": reserved["delivery_id"], "reason": "pdf_generation_failed"},
        )
        _publish_email_sync(claim_id, assigned_agent_id, "investigation_report", "failed")
        return serialize_doc(db["email_deliveries"].find_one({"delivery_id": reserved["delivery_id"]})) or {}

    settings = get_settings()
    smtp_host = (settings.SMTP_HOST or "").strip()
    smtp_username = (settings.SMTP_USERNAME or "").strip()
    smtp_password = (settings.SMTP_PASSWORD or "").strip()
    smtp_from_email = (settings.SMTP_FROM_EMAIL or smtp_username).strip()
    smtp_from_name = (settings.SMTP_FROM_NAME or "RETURN SHIELD AI").strip()

    if not smtp_host or not smtp_from_email:
        msg = "SMTP service is not configured (SMTP_HOST and SMTP_FROM_EMAIL required in .env)."
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {"$set": {"status": "failed", "dedup_active": False, "error_message": msg}},
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {"$set": {"report_email_status": "failed", "report_email_error": msg}},
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="EMAIL_REPORT_FAILED",
            record_ref=claim_id,
            details={"delivery_id": reserved["delivery_id"], "reason": "smtp_not_configured"},
        )
        _publish_email_sync(claim_id, assigned_agent_id, "investigation_report", "failed")
        return serialize_doc(db["email_deliveries"].find_one({"delivery_id": reserved["delivery_id"]})) or {}

    order_id = str(order.get("order_id") or claim.get("order_id") or "N/A")
    product_name = str(claim.get("product_name") or "Product")
    return_status = str(claim.get("status") or "AWAITING_DELIVERY_AGENT_FEEDBACK")

    email_msg = EmailMessage()
    email_msg["Subject"] = f"RETURN SHIELD AI - Return Investigation Report - {claim_id}"
    email_msg["From"] = formataddr((smtp_from_name, smtp_from_email))
    email_msg["To"] = formataddr((agent_name, recipient_email))
    email_msg.set_content(
        _build_report_email_body(
            delivery_agent_name=agent_name,
            claim_id=claim_id,
            order_id=order_id,
            product_name=product_name,
            return_status=return_status,
        )
    )

    temp_pdf_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            suffix=".pdf",
            prefix=f"rs_dispatch_{claim_id}_",
            delete=False,
        ) as tmp:
            temp_pdf_path = tmp.name
            tmp.write(pdf_bytes)

        with open(temp_pdf_path, "rb") as attached_fh:
            email_msg.add_attachment(
                attached_fh.read(),
                maintype="application",
                subtype="pdf",
                filename=f"Return_Investigation_Report_{claim_id}.pdf",
            )

        sent_ok, attempts, err_msg = _send_via_smtp_with_retries(
            msg=email_msg,
            host=smtp_host,
            port=int(settings.SMTP_PORT),
            username=smtp_username,
            password=smtp_password,
            use_tls=bool(settings.SMTP_USE_TLS),
            timeout_sec=float(settings.SMTP_TIMEOUT_SECONDS),
            max_retries=int(settings.SMTP_MAX_RETRIES),
        )
    finally:
        if temp_pdf_path and os.path.exists(temp_pdf_path):
            try:
                os.unlink(temp_pdf_path)
            except OSError:
                logger.warning("Failed to remove temporary dispatch file for %s", claim_id)

    done_at = datetime.now(timezone.utc)
    if sent_ok:
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {
                "$set": {
                    "status": "sent",
                    "dedup_active": True,
                    "attempt_count": attempts,
                    "sent_at": done_at,
                    "error_message": None,
                }
            },
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "report_email_status": "sent",
                    "report_email_sent_at": done_at,
                    "report_email_error": None,
                }
            },
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="EMAIL_REPORT_RESENT" if trigger_mode == "manual_resend" else "EMAIL_REPORT_SENT",
            record_ref=claim_id,
            details={
                "delivery_id": reserved["delivery_id"],
                "recipient_agent_id": assigned_agent_id,
                "report_version": report_version,
                "attempts": attempts,
            },
        )
        _publish_email_sync(claim_id, assigned_agent_id, "investigation_report", "sent")
    else:
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {
                "$set": {
                    "status": "failed",
                    "dedup_active": False,
                    "attempt_count": attempts,
                    "error_message": err_msg,
                }
            },
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "report_email_status": "failed",
                    "report_email_error": err_msg,
                }
            },
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="EMAIL_REPORT_FAILED",
            record_ref=claim_id,
            details={
                "delivery_id": reserved["delivery_id"],
                "recipient_agent_id": assigned_agent_id,
                "attempts": attempts,
                "reason": err_msg,
            },
        )
        _publish_email_sync(claim_id, assigned_agent_id, "investigation_report", "failed")

    return serialize_doc(db["email_deliveries"].find_one({"delivery_id": reserved["delivery_id"]})) or {}


def dispatch_assignment_notification_bg(claim_id: str, actor: dict[str, Any]) -> None:
    """FastAPI background task entrypoint for automatic claim assignment email."""
    try:
        db = mongo_manager.get_db()
        dispatch_assignment_notification(
            db,
            claim_id=claim_id,
            actor=actor,
            trigger_mode="automatic_claim_creation",
            force_resend=False,
        )
    except Exception as exc:
        logger.warning("Background assignment email task failed for %s: %s", claim_id, _sanitize_smtp_error(exc))


def dispatch_delivery_agent_report_bg(claim_id: str, report: dict[str, Any], actor: dict[str, Any]) -> None:
    """FastAPI background task entrypoint for automatic forwarding report PDF email."""
    try:
        db = mongo_manager.get_db()
        dispatch_delivery_agent_report(
            db,
            claim_id=claim_id,
            report=report,
            actor=actor,
            trigger_mode="automatic_forwarding",
            force_resend=False,
        )
    except Exception as exc:
        logger.warning("Background report email task failed for %s: %s", claim_id, _sanitize_smtp_error(exc))


def get_email_delivery_summary(
    db: Database,
    *,
    claim_id: str,
    report: dict[str, Any],
    include_recipient_email: bool = False,
) -> dict[str, Any]:
    claim = report.get("claim") or {}
    report_version = compute_report_version(report)
    assigned_id = str(claim.get("assigned_delivery_agent_id") or "").strip()
    assigned_agent = db["users"].find_one({"user_code": assigned_id}) if assigned_id else None

    latest_report_delivery = db["email_deliveries"].find_one(
        {"claim_id": claim_id, "notification_type": {"$in": ["investigation_report", None]}},
        sort=[("created_at", -1)],
    )
    latest_assignment_delivery = db["email_deliveries"].find_one(
        {"claim_id": claim_id, "notification_type": "claim_assignment"},
        sort=[("created_at", -1)],
    )
    history = list(db["email_deliveries"].find({"claim_id": claim_id}).sort("created_at", -1).limit(15))
    history_out = [
        {
            "delivery_id": h.get("delivery_id"),
            "notification_type": h.get("notification_type") or "investigation_report",
            "status": h.get("status"),
            "trigger_mode": h.get("trigger_mode"),
            "report_version": h.get("report_version"),
            "sent_at": h.get("sent_at").isoformat() if isinstance(h.get("sent_at"), datetime) else h.get("sent_at"),
            "created_at": h.get("created_at").isoformat() if isinstance(h.get("created_at"), datetime) else h.get("created_at"),
            "error_message": h.get("error_message"),
        }
        for h in history
    ]

    assignment_summary = serialize_doc(latest_assignment_delivery) if latest_assignment_delivery else None
    if assignment_summary and not include_recipient_email:
        assignment_summary["recipient_email"] = None

    latest = latest_report_delivery
    if latest and (
        latest.get("report_version") == report_version
        or (not assigned_id and latest.get("status") == "recipient_not_assigned")
        or (latest.get("status") == "failed" and latest.get("recipient_agent_id") == (assigned_id or None))
    ):
        ser = serialize_doc(latest) or {}
        if not include_recipient_email:
            ser["recipient_email"] = None
        ser["current_report_version"] = report_version
        ser["assignment_notification"] = assignment_summary
        ser["history"] = history_out
        return ser

    if not assigned_id:
        return {
            "delivery_id": None,
            "claim_id": claim_id,
            "report_id": report.get("report_id"),
            "report_version": report_version,
            "current_report_version": report_version,
            "status": "recipient_not_assigned",
            "recipient_agent_id": None,
            "recipient_name": None,
            "recipient_email": None,
            "sent_at": None,
            "error_message": "No delivery agent assigned to this return claim.",
            "assignment_notification": assignment_summary,
            "history": history_out,
        }

    return {
        "delivery_id": None,
        "claim_id": claim_id,
        "report_id": report.get("report_id"),
        "report_version": report_version,
        "current_report_version": report_version,
        "status": "pending",
        "recipient_agent_id": assigned_id,
        "recipient_name": assigned_agent.get("full_name") if assigned_agent else assigned_id,
        "recipient_email": (assigned_agent.get("email") if (assigned_agent and include_recipient_email) else None),
        "sent_at": None,
        "error_message": None,
        "assignment_notification": assignment_summary,
        "history": history_out,
    }


def create_and_send_email_verification(
    db: Database,
    *,
    user_doc: dict[str, Any],
    target_email: str,
    actor: dict[str, Any],
    trigger_mode: str = "admin_email_update",
) -> dict[str, Any]:
    """
    Issue a single-use, 30-minute SHA-256 hashed verification token and send the verification link
    to the updated employee email address via SMTP. Never exposes or logs the raw verification token.
    """
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=30)
    user_code = str(user_doc["user_code"])
    full_name = str(user_doc.get("full_name") or user_code)
    clean_email = target_email.strip().lower()

    # Invalidate any prior unused tokens for this user
    db["email_verification_tokens"].update_many(
        {"user_code": user_code, "used": False},
        {"$set": {"used": True, "superseded_at": now}},
    )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    ver_id = f"VER-{uuid4().hex[:8].upper()}"

    db["email_verification_tokens"].insert_one({
        "verification_id": ver_id,
        "token_hash": token_hash,
        "user_code": user_code,
        "email": clean_email,
        "used": False,
        "expires_at": expires_at,
        "trigger_mode": trigger_mode,
        "created_by_id": actor["user_code"],
        "created_by_email": actor["email"],
        "created_at": now,
    })

    settings = get_settings()
    frontend_base = (settings.FRONTEND_BASE_URL or "http://localhost:5173").rstrip("/")
    verify_url = f"{frontend_base}/verify-email?token={raw_token}"

    smtp_host = (settings.SMTP_HOST or "").strip()
    smtp_username = (settings.SMTP_USERNAME or "").strip()
    smtp_password = (settings.SMTP_PASSWORD or "").strip()
    smtp_from_email = (settings.SMTP_FROM_EMAIL or smtp_username).strip()
    smtp_from_name = (settings.SMTP_FROM_NAME or "RETURN SHIELD AI").strip()

    if not smtp_host or not smtp_from_email:
        err_msg = "SMTP is not configured; verification token created but email was not sent."
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="EMPLOYEE_EMAIL_VERIFICATION_FAILED",
            record_ref=user_code,
            details={"verification_id": ver_id, "target_email": clean_email, "reason": "smtp_not_configured"},
        )
        return {
            "verification_id": ver_id,
            "verification_email_status": "failed",
            "verification_expires_at": expires_at.isoformat(),
            "error_message": err_msg,
        }

    email_msg = EmailMessage()
    email_msg["Subject"] = "RETURN SHIELD AI - Verify Your Updated Email Address"
    email_msg["From"] = formataddr((smtp_from_name, smtp_from_email))
    email_msg["To"] = formataddr((full_name, clean_email))
    email_msg.set_content(
        f"Dear {full_name},\n\n"
        f"An administrator has updated the email address on your Return Shield AI account ({user_code}) to {clean_email}.\n\n"
        "Please verify your new email address within 30 minutes using the single-use verification link below:\n\n"
        f"{verify_url}\n\n"
        "Until your new address is verified, operational notifications and investigation report PDFs will not be dispatched to it.\n\n"
        "Regards,\n"
        "RETURN SHIELD AI\n"
        "Security & Identity Operations"
    )

    sent_ok, attempts, err_msg = _send_via_smtp_with_retries(
        msg=email_msg,
        host=smtp_host,
        port=int(settings.SMTP_PORT),
        username=smtp_username,
        password=smtp_password,
        use_tls=bool(settings.SMTP_USE_TLS),
        timeout_sec=float(settings.SMTP_TIMEOUT_SECONDS),
        max_retries=int(settings.SMTP_MAX_RETRIES),
    )

    if sent_ok:
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="EMPLOYEE_EMAIL_VERIFICATION_SENT",
            record_ref=user_code,
            details={
                "verification_id": ver_id,
                "target_email": clean_email,
                "attempts": attempts,
                "expires_at": expires_at.isoformat(),
            },
        )
        return {
            "verification_id": ver_id,
            "verification_email_status": "sent",
            "verification_expires_at": expires_at.isoformat(),
            "error_message": None,
        }

    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="EMPLOYEE_EMAIL_VERIFICATION_FAILED",
        record_ref=user_code,
        details={
            "verification_id": ver_id,
            "target_email": clean_email,
            "attempts": attempts,
            "reason": err_msg,
        },
    )
    return {
        "verification_id": ver_id,
        "verification_email_status": "failed",
        "verification_expires_at": expires_at.isoformat(),
        "error_message": err_msg,
    }


def send_password_reset_otp_email(
    db: Database,
    *,
    user_doc: dict[str, Any],
    target_email: str,
    otp_code: str,
    reset_id: str,
    expires_minutes: int = 5,
) -> dict[str, Any]:
    """
    Send the 6-digit password-reset OTP using the existing Gmail SMTP delivery pipeline.
    Never logs or stores the plaintext OTP in MongoDB or audit logs.
    """
    settings = get_settings()
    smtp_host = (settings.SMTP_HOST or "").strip()
    smtp_username = (settings.SMTP_USERNAME or "").strip()
    smtp_password = (settings.SMTP_PASSWORD or "").strip()
    smtp_from_email = (settings.SMTP_FROM_EMAIL or smtp_username).strip()
    smtp_from_name = (settings.SMTP_FROM_NAME or "RETURN SHIELD AI").strip()

    user_code = str(user_doc["user_code"])
    full_name = str(user_doc.get("full_name") or user_code)
    clean_email = target_email.strip().lower()
    now = datetime.now(timezone.utc)
    delivery_id = f"EML-OTP-{uuid4().hex[:8].upper()}"

    if not smtp_host or not smtp_from_email:
        err_msg = "SMTP service is not configured."
        db["email_deliveries"].insert_one({
            "delivery_id": delivery_id,
            "claim_id": None,
            "notification_type": "password_reset_otp",
            "recipient_agent_id": user_code,
            "recipient_name": full_name,
            "recipient_email": clean_email,
            "status": "failed",
            "dedup_active": False,
            "attempt_count": 0,
            "error_message": err_msg,
            "created_at": now,
        })
        return {"sent": False, "delivery_id": delivery_id, "error_message": err_msg}

    plain_body = (
        f"Dear {full_name},\n\n"
        "We received a request to reset the password for your RETURN SHIELD AI account.\n\n"
        f"Your 6-digit Password Reset Verification Code: {otp_code}\n\n"
        f"This code expires in {expires_minutes} minutes and allows at most 5 verification attempts.\n\n"
        "Security Warning:\n"
        "- Never share this verification code with anyone, including IT support or colleagues.\n"
        "- If you did not request a password reset, ignore this email and notify your System Administrator immediately.\n\n"
        "Regards,\n"
        "RETURN SHIELD AI\n"
        "Identity & Fraud Operations Security"
    )

    safe_name = html.escape(full_name)
    safe_otp = html.escape(otp_code)
    html_body = f"""<!DOCTYPE html>
<html>
<body style="font-family: Inter, Arial, sans-serif; background:#F7F8FA; color:#202833; margin:0; padding:24px;">
  <div style="max-width:520px; margin:0 auto; background:#FFFFFF; border:1px solid #E1E5EA; border-radius:8px; overflow:hidden;">
    <div style="background:#202833; color:#F7F8FA; padding:16px 24px; font-weight:600; font-size:15px;">
      RETURN SHIELD AI — Security Verification
    </div>
    <div style="padding:24px;">
      <p style="margin:0 0 12px;">Dear {safe_name},</p>
      <p style="margin:0 0 16px;">We received a request to reset the password for your RETURN SHIELD AI account. Use the verification code below to continue:</p>
      <div style="background:#F1F3F5; border:1px solid #C8CFD8; border-radius:6px; padding:16px; text-align:center; margin:16px 0;">
        <span style="font-family:'Spline Sans Mono', monospace; font-size:28px; font-weight:700; letter-spacing:6px; color:#315F91;">{safe_otp}</span>
      </div>
      <p style="margin:0 0 12px; font-size:13px; color:#676F7C;">This code expires in <strong>{expires_minutes} minutes</strong> and will be invalidated after 5 incorrect attempts.</p>
      <div style="background:#FDF0EE; border-left:3px solid #A83E43; padding:10px 12px; font-size:12px; color:#8B2D32;">
        <strong>Security Notice:</strong> Never share this code with anyone. If you did not request a password reset, disregard this message and contact your administrator.
      </div>
    </div>
  </div>
</body>
</html>"""

    email_msg = EmailMessage()
    email_msg["Subject"] = "RETURN SHIELD AI — Password Reset Verification Code"
    email_msg["From"] = formataddr((smtp_from_name, smtp_from_email))
    email_msg["To"] = formataddr((full_name, clean_email))
    email_msg.set_content(plain_body)
    email_msg.add_alternative(html_body, subtype="html")

    sent_ok, attempts, err_msg = _send_via_smtp_with_retries(
        msg=email_msg,
        host=smtp_host,
        port=int(settings.SMTP_PORT),
        username=smtp_username,
        password=smtp_password,
        use_tls=bool(settings.SMTP_USE_TLS),
        timeout_sec=float(settings.SMTP_TIMEOUT_SECONDS),
        max_retries=int(settings.SMTP_MAX_RETRIES),
    )

    done_at = datetime.now(timezone.utc)
    db["email_deliveries"].insert_one({
        "delivery_id": delivery_id,
        "claim_id": None,
        "notification_type": "password_reset_otp",
        "reset_id": reset_id,
        "recipient_agent_id": user_code,
        "recipient_name": full_name,
        "recipient_email": clean_email,
        "status": "sent" if sent_ok else "failed",
        "dedup_active": False,
        "attempt_count": attempts,
        "sent_at": done_at if sent_ok else None,
        "error_message": None if sent_ok else err_msg,
        "created_at": now,
    })

    if not sent_ok:
        logger.warning("Password reset OTP email failed for %s: %s", user_code, _sanitize_smtp_error(err_msg))
    return {
        "sent": sent_ok,
        "delivery_id": delivery_id,
        "error_message": None if sent_ok else err_msg,
    }


def send_password_changed_confirmation_email(
    db: Database,
    *,
    user_doc: dict[str, Any],
    target_email: str,
) -> dict[str, Any]:
    """Send password-change security confirmation email without ever including passwords."""
    settings = get_settings()
    smtp_host = (settings.SMTP_HOST or "").strip()
    smtp_username = (settings.SMTP_USERNAME or "").strip()
    smtp_password = (settings.SMTP_PASSWORD or "").strip()
    smtp_from_email = (settings.SMTP_FROM_EMAIL or smtp_username).strip()
    smtp_from_name = (settings.SMTP_FROM_NAME or "RETURN SHIELD AI").strip()

    user_code = str(user_doc["user_code"])
    full_name = str(user_doc.get("full_name") or user_code)
    clean_email = target_email.strip().lower()
    now = datetime.now(timezone.utc)
    delivery_id = f"EML-PWD-{uuid4().hex[:8].upper()}"

    if not smtp_host or not smtp_from_email:
        err_msg = "SMTP service is not configured."
        db["email_deliveries"].insert_one({
            "delivery_id": delivery_id,
            "claim_id": None,
            "notification_type": "password_changed_confirmation",
            "recipient_agent_id": user_code,
            "recipient_name": full_name,
            "recipient_email": clean_email,
            "status": "failed",
            "dedup_active": False,
            "attempt_count": 0,
            "error_message": err_msg,
            "created_at": now,
        })
        return {"sent": False, "delivery_id": delivery_id, "error_message": err_msg}

    plain_body = (
        f"Dear {full_name},\n\n"
        f"The password for your RETURN SHIELD AI account ({user_code}) was successfully changed.\n\n"
        "Security Actions Taken:\n"
        "- All previously active login sessions have been invalidated.\n"
        "- You must sign in again using your new password.\n\n"
        "If you did NOT authorize this password change, contact your System Administrator immediately.\n\n"
        "Regards,\n"
        "RETURN SHIELD AI\n"
        "Identity & Fraud Operations Security"
    )
    safe_name = html.escape(full_name)
    safe_code = html.escape(user_code)
    html_body = f"""<!DOCTYPE html>
<html>
<body style="font-family: Inter, Arial, sans-serif; background:#F7F8FA; color:#202833; margin:0; padding:24px;">
  <div style="max-width:520px; margin:0 auto; background:#FFFFFF; border:1px solid #E1E5EA; border-radius:8px; overflow:hidden;">
    <div style="background:#202833; color:#F7F8FA; padding:16px 24px; font-weight:600; font-size:15px;">
      RETURN SHIELD AI — Password Changed Successfully
    </div>
    <div style="padding:24px;">
      <p style="margin:0 0 12px;">Dear {safe_name},</p>
      <p style="margin:0 0 12px;">Your password for account <strong>{safe_code}</strong> has been updated successfully.</p>
      <ul style="margin:0 0 16px; padding-left:20px; font-size:13px; color:#202833;">
        <li>All existing authentication sessions and JWT tokens have been invalidated.</li>
        <li>Please log in again with your new password.</li>
      </ul>
      <div style="background:#FDF0EE; border-left:3px solid #A83E43; padding:10px 12px; font-size:12px; color:#8B2D32;">
        If you did not perform this change, contact your Platform Administrator immediately.
      </div>
    </div>
  </div>
</body>
</html>"""

    email_msg = EmailMessage()
    email_msg["Subject"] = "RETURN SHIELD AI — Password Changed Successfully"
    email_msg["From"] = formataddr((smtp_from_name, smtp_from_email))
    email_msg["To"] = formataddr((full_name, clean_email))
    email_msg.set_content(plain_body)
    email_msg.add_alternative(html_body, subtype="html")

    sent_ok, attempts, err_msg = _send_via_smtp_with_retries(
        msg=email_msg,
        host=smtp_host,
        port=int(settings.SMTP_PORT),
        username=smtp_username,
        password=smtp_password,
        use_tls=bool(settings.SMTP_USE_TLS),
        timeout_sec=float(settings.SMTP_TIMEOUT_SECONDS),
        max_retries=int(settings.SMTP_MAX_RETRIES),
    )
    done_at = datetime.now(timezone.utc)
    db["email_deliveries"].insert_one({
        "delivery_id": delivery_id,
        "claim_id": None,
        "notification_type": "password_changed_confirmation",
        "recipient_agent_id": user_code,
        "recipient_name": full_name,
        "recipient_email": clean_email,
        "status": "sent" if sent_ok else "failed",
        "dedup_active": False,
        "attempt_count": attempts,
        "sent_at": done_at if sent_ok else None,
        "error_message": None if sent_ok else err_msg,
        "created_at": now,
    })
    return {
        "sent": sent_ok,
        "delivery_id": delivery_id,
        "error_message": None if sent_ok else err_msg,
    }
