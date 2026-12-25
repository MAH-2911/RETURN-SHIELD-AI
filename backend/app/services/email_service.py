from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, formatdate, getaddresses, make_msgid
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
_ORIG_STDLIB_SMTP = smtplib.SMTP
_ORIG_STDLIB_SMTP_SSL = smtplib.SMTP_SSL


def _sanitize_smtp_error(exc: Any, *secrets_to_scrub: str) -> str:
    msg = str(exc or "SMTP delivery error")
    settings = get_settings()
    candidates = [settings.SMTP_PASSWORD, settings.GEMINI_API_KEY, settings.LLM_API_KEY, *secrets_to_scrub]
    for sec in candidates:
        clean = (sec or "").strip()
        if clean and clean in msg:
            msg = msg.replace(clean, "[REDACTED]")
    return msg[:280]


def _apply_standard_headers(
    msg: EmailMessage,
    *,
    subject: str,
    from_name: str,
    from_email: str,
    to_name: str,
    to_email: str,
) -> str:
    """Attach canonical RFC 5322 Subject/From/To/Reply-To/Date/Message-ID headers and return Message-ID."""
    clean_from = str(from_email or "").strip()
    sender_domain = clean_from.split("@", 1)[1] if "@" in clean_from else "returnshield.local"
    msg_id = make_msgid(domain=sender_domain)
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, clean_from))
    msg["Reply-To"] = formataddr((from_name, clean_from))
    msg["To"] = formataddr((to_name, str(to_email or "").strip()))
    msg["Date"] = formatdate(usegmt=True)
    msg["Message-ID"] = msg_id
    return msg_id


def _build_assignment_email_html(
    *,
    delivery_agent_name: str,
    claim_id: str,
    order_id: str,
    product_name: str,
    product_sku: str,
    hub_city: str,
    hub_pin: str,
) -> str:
    return f"""<!DOCTYPE html>
<html>
<body style="font-family: Inter, Arial, sans-serif; background:#F7F8FA; color:#202833; margin:0; padding:24px;">
  <div style="max-width:560px; margin:0 auto; background:#FFFFFF; border:1px solid #E1E5EA; border-radius:8px; overflow:hidden;">
    <div style="background:#202833; color:#F7F8FA; padding:16px 24px; font-weight:600; font-size:15px;">
      RETURN SHIELD AI — New Return Inspection Assignment
    </div>
    <div style="padding:24px;">
      <p style="margin:0 0 12px;">Dear {html.escape(delivery_agent_name)},</p>
      <p style="margin:0 0 14px;">A new customer return claim has been assigned to your Delivery Agent account for physical intake inspection.</p>
      <table style="width:100%; border-collapse:collapse; margin:12px 0; font-size:13px;">
        <tr><td style="padding:6px 8px; border:1px solid #E1E5EA; font-weight:600;">Claim ID</td><td style="padding:6px 8px; border:1px solid #E1E5EA;">{html.escape(claim_id)}</td></tr>
        <tr><td style="padding:6px 8px; border:1px solid #E1E5EA; font-weight:600;">Order ID</td><td style="padding:6px 8px; border:1px solid #E1E5EA;">{html.escape(order_id)}</td></tr>
        <tr><td style="padding:6px 8px; border:1px solid #E1E5EA; font-weight:600;">Product</td><td style="padding:6px 8px; border:1px solid #E1E5EA;">{html.escape(product_name)} ({html.escape(product_sku)})</td></tr>
        <tr><td style="padding:6px 8px; border:1px solid #E1E5EA; font-weight:600;">Hub / PIN</td><td style="padding:6px 8px; border:1px solid #E1E5EA;">{html.escape(hub_city)} - {html.escape(hub_pin)}</td></tr>
      </table>
      <p style="margin:12px 0 6px; font-weight:600;">Action Required:</p>
      <ol style="margin:0 0 12px; padding-left:20px; font-size:13px;">
        <li>Open the Return Shield AI Delivery Inspection Portal (<code>/delivery-portal</code>).</li>
        <li>Inspect parcel seal integrity, outer packaging condition, and item contents.</li>
        <li>Upload at least one clear inspection photograph and submit your operational feedback.</li>
      </ol>
    </div>
  </div>
</body>
</html>"""


def _build_report_email_html(
    *,
    delivery_agent_name: str,
    claim_id: str,
    order_id: str,
    product_name: str,
    return_status: str,
) -> str:
    return f"""<!DOCTYPE html>
<html>
<body style="font-family: Inter, Arial, sans-serif; background:#F7F8FA; color:#202833; margin:0; padding:24px;">
  <div style="max-width:560px; margin:0 auto; background:#FFFFFF; border:1px solid #E1E5EA; border-radius:8px; overflow:hidden;">
    <div style="background:#202833; color:#F7F8FA; padding:16px 24px; font-weight:600; font-size:15px;">
      RETURN SHIELD AI — Return Investigation Report ({html.escape(claim_id)})
    </div>
    <div style="padding:24px;">
      <p style="margin:0 0 12px;">Dear {html.escape(delivery_agent_name)},</p>
      <p style="margin:0 0 14px;">An operational return-handling dossier PDF is attached for the assigned claim below.</p>
      <table style="width:100%; border-collapse:collapse; margin:12px 0; font-size:13px;">
        <tr><td style="padding:6px 8px; border:1px solid #E1E5EA; font-weight:600;">Claim ID</td><td style="padding:6px 8px; border:1px solid #E1E5EA;">{html.escape(claim_id)}</td></tr>
        <tr><td style="padding:6px 8px; border:1px solid #E1E5EA; font-weight:600;">Order ID</td><td style="padding:6px 8px; border:1px solid #E1E5EA;">{html.escape(order_id)}</td></tr>
        <tr><td style="padding:6px 8px; border:1px solid #E1E5EA; font-weight:600;">Product</td><td style="padding:6px 8px; border:1px solid #E1E5EA;">{html.escape(product_name)}</td></tr>
        <tr><td style="padding:6px 8px; border:1px solid #E1E5EA; font-weight:600;">Return Status</td><td style="padding:6px 8px; border:1px solid #E1E5EA;">{html.escape(return_status)}</td></tr>
      </table>
      <p style="margin:12px 0 0; font-size:13px;">Please review the attached delivery-safe PDF and submit inspection feedback with a photograph in the Delivery Inspection Portal.</p>
    </div>
  </div>
</body>
</html>"""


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


def _classify_smtp_error_state(smtp_code: int | None, err_text: str) -> str:
    low = (err_text or "").lower()
    if smtp_code is not None and 400 <= smtp_code < 500:
        return "DEFERRED"
    if "temporarily deferred" in low or "try again later" in low or "greylist" in low:
        return "DEFERRED"
    if smtp_code is not None and 500 <= smtp_code < 600:
        if smtp_code == 550 or "5.1." in low or "user unknown" in low or "bounce" in low or "no such user" in low:
            return "BOUNCED"
        return "REJECTED"
    return "FAILED"


def _send_via_smtp_with_telemetry(
    *,
    msg: EmailMessage,
    host: str,
    port: int,
    username: str,
    password: str,
    use_tls: bool,
    timeout_sec: float,
    max_retries: int,
) -> tuple[bool, int, str | None, dict[str, Any]]:
    attempts = 0
    total_allowed = max(1, max_retries + 1)
    clean_password = _normalize_smtp_password(host, password)
    tls_ctx = ssl.create_default_context()
    envelope_addrs = [addr for _, addr in getaddresses([str(msg.get("To") or "")]) if addr]
    msg_id = str(msg.get("Message-ID") or "").strip() or None
    base_meta: dict[str, Any] = {
        "delivery_state": "FAILED",
        "smtp_code": None,
        "smtp_response": None,
        "provider_message_id": msg_id,
        "message_id": msg_id,
        "envelope_recipients": [mask_email_address(a) for a in envelope_addrs],
        "refused_recipients": [],
        "inbox_delivery_verified": False,
    }
    if not envelope_addrs:
        return False, 0, "Missing SMTP envelope recipient.", base_meta

    settings = get_settings()
    is_test_runtime = (settings.APP_ENV or "").strip().lower() == "test" or bool(os.environ.get("PYTEST_CURRENT_TEST"))
    active_transport = smtplib.SMTP_SSL if int(port) == 465 else smtplib.SMTP
    using_real_stdlib_socket = active_transport is _ORIG_STDLIB_SMTP or active_transport is _ORIG_STDLIB_SMTP_SSL
    if is_test_runtime and using_real_stdlib_socket:
        allowlist = {
            a.strip().lower()
            for a in (settings.LIVE_SMTP_TEST_RECIPIENT_ALLOWLIST or "").split(",")
            if a.strip()
        }
        recipients_ok = bool(allowlist) and all(addr.strip().lower() in allowlist for addr in envelope_addrs)
        explicit_opt_in = (
            bool(settings.ALLOW_LIVE_SMTP_IN_TESTS)
            and (settings.LIVE_SMTP_CONFIRMATION or "").strip() == "CONFIRM_LIVE_SMTP_TEST"
            and recipients_ok
        )
        if not explicit_opt_in:
            blocked_msg = (
                "Live SMTP connection blocked during automated tests: configure a mocked SMTP transport or "
                "provide explicit opt-in (ALLOW_LIVE_SMTP_IN_TESTS, LIVE_SMTP_CONFIRMATION, allowlisted recipient)."
            )
            logger.warning("Blocked unmocked SMTP attempt in test mode to %s", base_meta["envelope_recipients"])
            return False, 0, blocked_msg, {**base_meta, "delivery_state": "FAILED", "smtp_response": blocked_msg}

    while attempts < total_allowed:
        attempts += 1
        data_capture: dict[str, Any] = {"code": None, "resp": None}

        def _attach_data_spy(server_obj: Any) -> None:
            if isinstance(server_obj, smtplib.SMTP) and hasattr(server_obj, "data"):
                orig_data = server_obj.data

                def _wrapped_data(msg_bytes: Any) -> tuple[int, bytes]:
                    code, resp = orig_data(msg_bytes)
                    data_capture["code"] = code
                    data_capture["resp"] = resp.decode("utf-8", errors="replace") if isinstance(resp, bytes) else str(resp)
                    return code, resp

                server_obj.data = _wrapped_data  # type: ignore[method-assign]

        try:
            if int(port) == 465:
                ssl_kwargs: dict[str, Any] = {"timeout": timeout_sec}
                if "context" in inspect.signature(smtplib.SMTP_SSL.__init__).parameters:
                    ssl_kwargs["context"] = tls_ctx
                with smtplib.SMTP_SSL(host, int(port), **ssl_kwargs) as server:
                    server.ehlo()
                    if username:
                        _authenticate_smtp(server, username, clean_password)
                    _attach_data_spy(server)
                    refused = server.send_message(msg)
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
                    _attach_data_spy(server)
                    refused = server.send_message(msg)

            if isinstance(refused, dict) and len(refused) > 0:
                first_err = next(iter(refused.values()))
                r_code = int(first_err[0]) if isinstance(first_err, (tuple, list)) and first_err else None
                r_msg = (
                    first_err[1].decode("utf-8", errors="replace")
                    if isinstance(first_err, (tuple, list)) and len(first_err) > 1 and isinstance(first_err[1], bytes)
                    else str(first_err)
                )
                d_state = _classify_smtp_error_state(r_code, r_msg)
                err_txt = _sanitize_smtp_error(f"SMTP refused recipient ({r_code or 'refused'}): {r_msg}", password, clean_password)
                return (
                    False,
                    attempts,
                    err_txt,
                    {
                        **base_meta,
                        "delivery_state": d_state,
                        "smtp_code": r_code,
                        "smtp_response": err_txt,
                        "refused_recipients": [mask_email_address(a) or "invalid" for a in refused.keys()],
                    },
                )

            raw_resp = data_capture.get("resp")
            resp_code = data_capture.get("code") or 250
            prov_id = None
            if isinstance(raw_resp, str) and raw_resp.strip():
                gsmtp_m = re.search(r"2\.0\.0\s+OK\s+\d+\s+([^\s]+)\s+-\s+gsmtp", raw_resp, re.IGNORECASE)
                if gsmtp_m:
                    prov_id = gsmtp_m.group(1)
            safe_resp = _sanitize_smtp_error(
                raw_resp or "250 OK (SMTP relay accepted; inbox placement cannot be confirmed via SMTP)",
                password,
                clean_password,
            )
            logger.info(
                "SMTP_ACCEPTED: recipients=%s code=%s provider_queue_id=%s attempt=%s",
                base_meta["envelope_recipients"],
                resp_code,
                prov_id or msg_id,
                attempts,
            )
            return (
                True,
                attempts,
                None,
                {
                    **base_meta,
                    "delivery_state": "SMTP_ACCEPTED",
                    "smtp_code": resp_code,
                    "smtp_response": safe_resp,
                    "provider_queue_id": prov_id,
                    "provider_message_id": prov_id or msg_id,
                    "message_id": msg_id,
                },
            )
        except smtplib.SMTPAuthenticationError as exc:
            s_code = getattr(exc, "smtp_code", 535)
            if "gmail" in (host or "").lower() and len(clean_password) != 16:
                err_msg = f"SMTP authentication failed (535 5.7.8): Verify SMTP_USERNAME and ensure SMTP_PASSWORD in .env is a complete 16-character Gmail App Password (detected {len(clean_password)} chars)."
            else:
                err_msg = "SMTP authentication failed. Verify SMTP_USERNAME and SMTP_PASSWORD/App Password."
            return False, attempts, err_msg, {**base_meta, "delivery_state": "FAILED", "smtp_code": s_code, "smtp_response": err_msg}
        except smtplib.SMTPResponseException as exc:
            s_code = getattr(exc, "smtp_code", None)
            if s_code is not None and 400 <= s_code < 500 and attempts < total_allowed:
                time.sleep(min(0.35 * attempts, 1.0))
                continue
            err_msg = _sanitize_smtp_error(f"SMTP server error ({s_code or 'err'}): {exc}", password, clean_password)
            d_state = _classify_smtp_error_state(s_code, err_msg)
            return False, attempts, err_msg, {**base_meta, "delivery_state": d_state, "smtp_code": s_code, "smtp_response": err_msg}
        except (TimeoutError, smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError) as exc:
            err_name = type(exc).__name__
            if attempts >= total_allowed:
                err_msg = (
                    f"SMTP connection timed out after {attempts} attempt(s)."
                    if isinstance(exc, TimeoutError)
                    else _sanitize_smtp_error(f"Temporary SMTP delivery failure ({err_name}): {exc}", password, clean_password)
                )
                return False, attempts, err_msg, {**base_meta, "delivery_state": "FAILED", "smtp_response": err_msg}
            time.sleep(min(0.35 * attempts, 1.0))
        except smtplib.SMTPException as exc:
            err_msg = _sanitize_smtp_error(f"SMTP protocol error ({type(exc).__name__}): {exc}", password, clean_password)
            return False, attempts, err_msg, {**base_meta, "delivery_state": "FAILED", "smtp_response": err_msg}
        except OSError as exc:
            err_name = type(exc).__name__
            if attempts >= total_allowed:
                err_msg = _sanitize_smtp_error(f"Temporary SMTP delivery failure ({err_name}): {exc}", password, clean_password)
                return False, attempts, err_msg, {**base_meta, "delivery_state": "FAILED", "smtp_response": err_msg}
            time.sleep(min(0.35 * attempts, 1.0))
        except Exception as exc:
            err_msg = _sanitize_smtp_error(f"Unexpected mail transport failure ({type(exc).__name__}).", password, clean_password)
            return False, attempts, err_msg, {**base_meta, "delivery_state": "FAILED", "smtp_response": err_msg}

    return False, attempts, "SMTP delivery did not complete.", {**base_meta, "delivery_state": "UNKNOWN"}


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
    ok, attempts, err, _ = _send_via_smtp_with_telemetry(
        msg=msg,
        host=host,
        port=port,
        username=username,
        password=password,
        use_tls=use_tls,
        timeout_sec=timeout_sec,
        max_retries=max_retries,
    )
    return ok, attempts, err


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
    delivery_state: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    delivery_id = f"EML-{uuid4().hex[:8].upper()}"
    resolved_state = delivery_state or (
        "SMTP_ACCEPTED" if status_value == "sent" else ("FAILED" if status_value in ("failed", "recipient_not_assigned") else "QUEUED")
    )
    doc = {
        "delivery_id": delivery_id,
        "claim_id": claim_id,
        "email_type": notification_type,
        "notification_type": notification_type,
        "idempotency_key": idempotency_key,
        "dedup_active": dedup_active,
        "report_id": report_id,
        "report_version": report_version,
        "status": status_value,
        "delivery_state": resolved_state,
        "assigned_delivery_agent_id": recipient_agent_id,
        "recipient_agent_id": recipient_agent_id,
        "recipient_name": recipient_name,
        "recipient_email": recipient_email,
        "masked_recipient_email": mask_email_address(recipient_email),
        "trigger_mode": trigger_mode,
        "triggered_by_id": actor.get("user_code"),
        "triggered_by_email": actor.get("email"),
        "attempt_count": attempt_count,
        "smtp_code": None,
        "smtp_response": None,
        "provider_queue_id": None,
        "provider_message_id": None,
        "message_id": None,
        "inbox_delivery_verified": False,
        "error_message": error_message,
        "failure_reason": error_message,
        "duplicate_prevented": duplicate_prevented,
        "dispatched_at": now if status_value == "sent" else None,
        "last_retry_at": now if ("retry" in trigger_mode or "resend" in trigger_mode) else None,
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
    is_retry = bool(force_resend or "retry" in trigger_mode or "resend" in trigger_mode)
    doc = {
        "delivery_id": delivery_id,
        "claim_id": claim_id,
        "email_type": notification_type,
        "notification_type": notification_type,
        "idempotency_key": idempotency_key,
        "dedup_active": True,
        "report_id": report_id,
        "report_version": report_version,
        "status": "in_progress",
        "delivery_state": "DISPATCHING",
        "assigned_delivery_agent_id": recipient_agent_id,
        "recipient_agent_id": recipient_agent_id,
        "recipient_name": recipient_name,
        "recipient_email": recipient_email,
        "masked_recipient_email": mask_email_address(recipient_email),
        "trigger_mode": trigger_mode,
        "triggered_by_id": actor.get("user_code"),
        "triggered_by_email": actor.get("email"),
        "attempt_count": 0,
        "smtp_code": None,
        "smtp_response": None,
        "provider_queue_id": None,
        "provider_message_id": None,
        "message_id": None,
        "inbox_delivery_verified": False,
        "error_message": None,
        "failure_reason": None,
        "duplicate_prevented": False,
        "dispatched_at": now,
        "last_retry_at": now if is_retry else None,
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


def resolve_canonical_user_recipient(
    db: Database,
    *,
    user_code: str | None,
    required_role: str | None = None,
    require_active: bool = True,
    require_verified: bool = True,
    allow_unset_verification: bool = False,
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """
    Canonical DB-backed recipient resolution used by all email and notification pathways.
    Always reads the live user document from MongoDB `users` by `user_code`, never trusting
    claim snapshots, historical delivery logs, previous emails, or hardcoded fallbacks.
    Returns `(normalized_user_doc, error_code, error_message)`.
    """
    clean_code = str(user_code or "").strip()
    if not clean_code:
        return None, "recipient_not_assigned", "No delivery agent is assigned to this claim."

    user = db["users"].find_one({"user_code": clean_code})
    if not user:
        msg = (
            "Assigned delivery agent record was not found or does not hold Delivery Agent role."
            if required_role == "Delivery Agent"
            else f"Recipient user '{clean_code}' was not found in MongoDB."
        )
        return None, "user_not_found", msg

    if required_role and user.get("role") != required_role:
        msg = (
            "Assigned delivery agent record was not found or does not hold Delivery Agent role."
            if required_role == "Delivery Agent"
            else f"Recipient user '{clean_code}' does not hold required role '{required_role}'."
        )
        return None, "invalid_role", msg

    if require_active and (not user.get("is_active", False) or resolve_access_status(user) != "allowed"):
        msg = (
            "Assigned delivery agent account is inactive or access-denied."
            if required_role == "Delivery Agent"
            else f"Recipient account '{clean_code}' is inactive or access-denied."
        )
        return None, "recipient_inactive", msg

    recipient_email = str(user.get("email") or "").strip().lower()
    if not recipient_email or not EMAIL_PATTERN.match(recipient_email):
        msg = (
            "Assigned delivery agent email address is missing or invalid."
            if required_role == "Delivery Agent"
            else "Recipient email address is missing or invalid."
        )
        return None, "invalid_or_missing_email", msg

    verified_flag = user.get("email_verified")
    if require_verified:
        is_verified = (verified_flag is True) or (allow_unset_verification and verified_flag is None)
        if not is_verified:
            return None, "unverified_email", "Assigned delivery agent email address is missing or unverified."

    resolved = dict(user)
    resolved["email"] = recipient_email
    resolved["full_name"] = str(user.get("full_name") or clean_code)
    return resolved, None, None


def mask_email_address(email: str | None) -> str | None:
    clean = str(email or "").strip()
    if not clean or "@" not in clean:
        return None
    local, domain = clean.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "*" * max(1, len(local) - 1)
    else:
        masked_local = local[:2] + "***" + local[-1]
    return f"{masked_local}@{domain}"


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
    agent, err_code, err_msg = resolve_canonical_user_recipient(
        db,
        user_code=assigned_agent_id,
        required_role="Delivery Agent",
        require_active=True,
        require_verified=True,
    )
    if err_code is not None or agent is None:
        if err_code == "recipient_not_assigned":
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
                error_message=err_msg,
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

        raw_user = db["users"].find_one({"user_code": assigned_agent_id}, {"full_name": 1, "email": 1}) if assigned_agent_id else None
        raw_email = str((raw_user or {}).get("email") or "").strip() or None
        record = _record_delivery_attempt(
            db,
            claim_id=claim_id,
            notification_type=notification_type,
            idempotency_key=None,
            report_id=report_id,
            report_version=report_version,
            status_value="failed",
            recipient_agent_id=assigned_agent_id,
            recipient_name=(raw_user or {}).get("full_name") if raw_user else None,
            recipient_email=None if err_code in ("user_not_found", "invalid_role") else raw_email,
            trigger_mode=trigger_mode,
            actor=actor,
            error_message=err_msg,
        )
        reason_map = {
            "user_not_found": "invalid_delivery_agent",
            "invalid_role": "invalid_delivery_agent",
            "recipient_inactive": "recipient_inactive",
            "invalid_or_missing_email": "unverified_or_missing_email",
            "unverified_email": "unverified_or_missing_email",
        }
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type=failure_audit_event,
            record_ref=claim_id,
            details={
                "delivery_id": record["delivery_id"],
                "recipient_agent_id": assigned_agent_id,
                "reason": reason_map.get(err_code, err_code),
            },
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
                    "assignment_delivery_state": (fail_record or {}).get("delivery_state", "FAILED"),
                    "assignment_email_error": (fail_record or {}).get("error_message"),
                }
            },
        )
        _publish_email_sync(claim_id, claim.get("assigned_delivery_agent_id"), "claim_assignment", (fail_record or {}).get("status", "failed"))
        return fail_record or {}

    assigned_agent_id = agent["user_code"]
    agent_name = str(agent.get("full_name") or "Assigned Delivery Agent")
    recipient_email = str(agent.get("email") or "").strip().lower()
    assignment_epoch = int(claim.get("assignment_epoch") or 0)
    idempotency_key = f"assignment:{claim_id}:{assignment_epoch}:{assigned_agent_id}:{recipient_email}"

    # Clear any legacy dedup slot without email suffix or belonging to another email for this claim+agent
    db["email_deliveries"].update_many(
        {
            "claim_id": claim_id,
            "notification_type": "claim_assignment",
            "dedup_active": True,
            "idempotency_key": {"$ne": idempotency_key},
        },
        {"$set": {"dedup_active": False}},
    )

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
            {"$set": {"status": "failed", "delivery_state": "FAILED", "dedup_active": False, "error_message": msg, "failure_reason": msg}},
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {"$set": {"assignment_email_status": "failed", "assignment_delivery_state": "FAILED", "assignment_email_error": msg}},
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
    _apply_standard_headers(
        email_msg,
        subject=f"RETURN SHIELD AI - New Return Inspection Assignment - {claim_id}",
        from_name=smtp_from_name,
        from_email=smtp_from_email,
        to_name=agent_name,
        to_email=recipient_email,
    )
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
    email_msg.add_alternative(
        _build_assignment_email_html(
            delivery_agent_name=agent_name,
            claim_id=claim_id,
            order_id=order_id,
            product_name=product_name,
            product_sku=product_sku,
            hub_city=hub_city,
            hub_pin=hub_pin,
        ),
        subtype="html",
    )

    sent_ok, attempts, err_msg, smtp_meta = _send_via_smtp_with_telemetry(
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
                    "delivery_state": smtp_meta["delivery_state"],
                    "smtp_code": smtp_meta["smtp_code"],
                    "smtp_response": smtp_meta["smtp_response"],
                    "provider_queue_id": smtp_meta.get("provider_queue_id"),
                    "provider_message_id": smtp_meta["provider_message_id"],
                    "message_id": smtp_meta["message_id"],
                    "inbox_delivery_verified": False,
                    "dedup_active": True,
                    "attempt_count": attempts,
                    "sent_at": done_at,
                    **({"last_retry_at": done_at} if attempts > 1 or force_resend or "retry" in trigger_mode else {}),
                    "error_message": None,
                    "failure_reason": None,
                }
            },
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "assignment_email_status": "sent",
                    "assignment_delivery_state": smtp_meta["delivery_state"],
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
                "delivery_state": smtp_meta["delivery_state"],
                "smtp_code": smtp_meta["smtp_code"],
                "provider_queue_id": smtp_meta.get("provider_queue_id"),
                "provider_message_id": smtp_meta["provider_message_id"],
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
                    "delivery_state": smtp_meta["delivery_state"],
                    "smtp_code": smtp_meta["smtp_code"],
                    "smtp_response": smtp_meta["smtp_response"],
                    "provider_queue_id": smtp_meta.get("provider_queue_id"),
                    "provider_message_id": smtp_meta["provider_message_id"],
                    "message_id": smtp_meta["message_id"],
                    "inbox_delivery_verified": False,
                    "dedup_active": False,
                    "attempt_count": attempts,
                    "last_retry_at": done_at,
                    "error_message": err_msg,
                    "failure_reason": err_msg,
                }
            },
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "assignment_email_status": "failed",
                    "assignment_delivery_state": smtp_meta["delivery_state"],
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
    Identify the claim's live assigned Delivery Agent from MongoDB immediately before dispatch,
    generate a privacy-filtered PDF via a secure temporary file, enforce atomic duplicate-send
    prevention per `(claim_id, report_version, agent_id, recipient_email)` unless `force_resend=True`,
    deliver via SMTP, record actual recipient status in MongoDB, and emit tamper-evident audit logs.
    """
    live_claim = db["return_claims"].find_one({"claim_id": claim_id})
    claim = live_claim or (report.get("claim") or {})
    live_report = {**report, "claim": serialize_doc(claim) or claim}
    order = live_report.get("order") or {}
    report_id = str(live_report.get("report_id") or f"RPT-{claim_id.replace('CLM-', '')}")
    report_version = compute_report_version(live_report)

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
                    "report_delivery_state": (fail_record or {}).get("delivery_state", "FAILED"),
                    "report_email_error": (fail_record or {}).get("error_message"),
                }
            },
        )
        _publish_email_sync(claim_id, claim.get("assigned_delivery_agent_id"), "investigation_report", (fail_record or {}).get("status", "failed"))
        return fail_record or {}

    assigned_agent_id = agent["user_code"]
    agent_name = str(agent.get("full_name") or "Assigned Delivery Agent")
    recipient_email = str(agent.get("email") or "").strip().lower()
    assignment_epoch = int(claim.get("assignment_epoch") or 0)
    idempotency_key = f"report:{claim_id}:{assignment_epoch}:{report_version}:{assigned_agent_id}:{recipient_email}"

    db["email_deliveries"].update_many(
        {
            "claim_id": claim_id,
            "notification_type": {"$in": ["investigation_report", None]},
            "dedup_active": True,
            "idempotency_key": {"$ne": idempotency_key},
        },
        {"$set": {"dedup_active": False}},
    )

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
        pdf_bytes = generate_delivery_agent_pdf(live_report, agent)
        if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
            raise ValueError("Generated output did not produce a valid PDF document.")
    except Exception as exc:
        msg = _sanitize_smtp_error(f"Delivery-agent PDF generation failed: {type(exc).__name__}")
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {"$set": {"status": "failed", "delivery_state": "FAILED", "dedup_active": False, "error_message": msg, "failure_reason": msg}},
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {"$set": {"report_email_status": "failed", "report_delivery_state": "FAILED", "report_email_error": msg}},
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
            {"$set": {"status": "failed", "delivery_state": "FAILED", "dedup_active": False, "error_message": msg, "failure_reason": msg}},
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {"$set": {"report_email_status": "failed", "report_delivery_state": "FAILED", "report_email_error": msg}},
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
    _apply_standard_headers(
        email_msg,
        subject=f"RETURN SHIELD AI - Return Investigation Report - {claim_id}",
        from_name=smtp_from_name,
        from_email=smtp_from_email,
        to_name=agent_name,
        to_email=recipient_email,
    )
    email_msg.set_content(
        _build_report_email_body(
            delivery_agent_name=agent_name,
            claim_id=claim_id,
            order_id=order_id,
            product_name=product_name,
            return_status=return_status,
        )
    )
    email_msg.add_alternative(
        _build_report_email_html(
            delivery_agent_name=agent_name,
            claim_id=claim_id,
            order_id=order_id,
            product_name=product_name,
            return_status=return_status,
        ),
        subtype="html",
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

        sent_ok, attempts, err_msg, smtp_meta = _send_via_smtp_with_telemetry(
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
                    "delivery_state": smtp_meta["delivery_state"],
                    "smtp_code": smtp_meta["smtp_code"],
                    "smtp_response": smtp_meta["smtp_response"],
                    "provider_queue_id": smtp_meta.get("provider_queue_id"),
                    "provider_message_id": smtp_meta["provider_message_id"],
                    "message_id": smtp_meta["message_id"],
                    "inbox_delivery_verified": False,
                    "dedup_active": True,
                    "attempt_count": attempts,
                    "sent_at": done_at,
                    **({"last_retry_at": done_at} if attempts > 1 or force_resend or "resend" in trigger_mode or "retry" in trigger_mode else {}),
                    "error_message": None,
                    "failure_reason": None,
                }
            },
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "report_email_status": "sent",
                    "report_delivery_state": smtp_meta["delivery_state"],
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
                "delivery_state": smtp_meta["delivery_state"],
                "smtp_code": smtp_meta["smtp_code"],
                "provider_queue_id": smtp_meta.get("provider_queue_id"),
                "provider_message_id": smtp_meta["provider_message_id"],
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
                    "delivery_state": smtp_meta["delivery_state"],
                    "smtp_code": smtp_meta["smtp_code"],
                    "smtp_response": smtp_meta["smtp_response"],
                    "provider_queue_id": smtp_meta.get("provider_queue_id"),
                    "provider_message_id": smtp_meta["provider_message_id"],
                    "message_id": smtp_meta["message_id"],
                    "inbox_delivery_verified": False,
                    "dedup_active": False,
                    "attempt_count": attempts,
                    "last_retry_at": done_at,
                    "error_message": err_msg,
                    "failure_reason": err_msg,
                }
            },
        )
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "report_email_status": "failed",
                    "report_delivery_state": smtp_meta["delivery_state"],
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
        safe_err = _sanitize_smtp_error(exc)
        logger.warning("Background assignment email task failed for %s: %s", claim_id, safe_err)
        try:
            db = mongo_manager.get_db()
            db["return_claims"].update_one(
                {"claim_id": claim_id},
                {
                    "$set": {
                        "assignment_email_status": "failed",
                        "assignment_delivery_state": "FAILED",
                        "assignment_email_error": safe_err,
                    }
                },
            )
        except Exception:
            pass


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
        safe_err = _sanitize_smtp_error(exc)
        logger.warning("Background report email task failed for %s: %s", claim_id, safe_err)
        try:
            db = mongo_manager.get_db()
            db["return_claims"].update_one(
                {"claim_id": claim_id},
                {
                    "$set": {
                        "report_email_status": "failed",
                        "report_delivery_state": "FAILED",
                        "report_email_error": safe_err,
                    }
                },
            )
        except Exception:
            pass


def dispatch_supervisor_notification(
    db: Database,
    *,
    claim_id: str,
    supervisor_user_code: str,
    subject: str,
    message: str,
    actor: dict[str, Any],
    notification_type: str = "supervisor_notification",
    force_resend: bool = False,
) -> dict[str, Any]:
    """
    Dispatch a Supervisor email notification using canonical live MongoDB user resolution.
    Respects single-recipient idempotency unless `force_resend=True` and logs failures safely.
    """
    supervisor, err_code, err_msg = resolve_canonical_user_recipient(
        db,
        user_code=supervisor_user_code,
        required_role="Investigation Supervisor",
        require_active=True,
        require_verified=True,
        allow_unset_verification=True,
    )
    if err_code is not None or supervisor is None:
        raw_user = db["users"].find_one({"user_code": str(supervisor_user_code or "").strip()}, {"full_name": 1})
        rec = _record_delivery_attempt(
            db,
            claim_id=claim_id,
            notification_type=notification_type,
            idempotency_key=None,
            report_id=None,
            report_version=None,
            status_value="failed",
            recipient_agent_id=supervisor_user_code,
            recipient_name=(raw_user or {}).get("full_name"),
            recipient_email=None,
            trigger_mode="supervisor_notification",
            actor=actor,
            error_message=err_msg,
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="SUPERVISOR_NOTIFICATION_FAILED",
            record_ref=claim_id,
            details={"delivery_id": rec["delivery_id"], "recipient_user_code": supervisor_user_code, "reason": err_code},
        )
        return rec

    sup_name = supervisor["full_name"]
    recipient_email = supervisor["email"]
    idem_key = f"{notification_type}:{claim_id}:{supervisor_user_code}:{recipient_email}"

    db["email_deliveries"].update_many(
        {
            "claim_id": claim_id,
            "notification_type": notification_type,
            "recipient_agent_id": supervisor_user_code,
            "dedup_active": True,
            "idempotency_key": {"$ne": idem_key},
        },
        {"$set": {"dedup_active": False}},
    )

    reserved, dup = _reserve_idempotent_slot(
        db,
        claim_id=claim_id,
        notification_type=notification_type,
        idempotency_key=idem_key,
        report_id=None,
        report_version=None,
        recipient_agent_id=supervisor_user_code,
        recipient_name=sup_name,
        recipient_email=recipient_email,
        trigger_mode="supervisor_notification",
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

    if not smtp_host or not smtp_from_email:
        msg = "SMTP service is not configured (SMTP_HOST and SMTP_FROM_EMAIL required in .env)."
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {"$set": {"status": "failed", "dedup_active": False, "error_message": msg}},
        )
        return serialize_doc(db["email_deliveries"].find_one({"delivery_id": reserved["delivery_id"]})) or {}

    email_msg = EmailMessage()
    _apply_standard_headers(
        email_msg,
        subject=subject,
        from_name=smtp_from_name,
        from_email=smtp_from_email,
        to_name=sup_name,
        to_email=recipient_email,
    )
    email_msg.set_content(message)

    sent_ok, attempts, send_err = _send_via_smtp_with_retries(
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
            {"$set": {"status": "sent", "dedup_active": True, "attempt_count": attempts, "sent_at": done_at, "error_message": None}},
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="SUPERVISOR_NOTIFICATION_SENT",
            record_ref=claim_id,
            details={"delivery_id": reserved["delivery_id"], "recipient_user_code": supervisor_user_code, "attempts": attempts},
        )
    else:
        db["email_deliveries"].update_one(
            {"delivery_id": reserved["delivery_id"]},
            {"$set": {"status": "failed", "dedup_active": False, "attempt_count": attempts, "error_message": send_err}},
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="SUPERVISOR_NOTIFICATION_FAILED",
            record_ref=claim_id,
            details={"delivery_id": reserved["delivery_id"], "recipient_user_code": supervisor_user_code, "reason": send_err},
        )
    return serialize_doc(db["email_deliveries"].find_one({"delivery_id": reserved["delivery_id"]})) or {}


def get_email_delivery_summary(
    db: Database,
    *,
    claim_id: str,
    report: dict[str, Any],
    include_recipient_email: bool = False,
) -> dict[str, Any]:
    live_claim = db["return_claims"].find_one({"claim_id": claim_id})
    claim = live_claim or (report.get("claim") or {})
    report_version = compute_report_version({**report, "claim": serialize_doc(claim) or claim})
    assigned_id = str(claim.get("assigned_delivery_agent_id") or "").strip()

    live_agent, _, _ = (
        resolve_canonical_user_recipient(
            db,
            user_code=assigned_id,
            required_role="Delivery Agent",
            require_active=False,
            require_verified=False,
        )
        if assigned_id
        else (None, "recipient_not_assigned", None)
    )
    raw_agent_doc = db["users"].find_one({"user_code": assigned_id}, {"password_hash": 0, "token_version": 0}) if assigned_id else None
    current_name = (live_agent or raw_agent_doc or {}).get("full_name") if assigned_id else None
    current_email = (live_agent or {}).get("email")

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
            "email_type": h.get("email_type") or h.get("notification_type") or "investigation_report",
            "notification_type": h.get("notification_type") or "investigation_report",
            "assigned_delivery_agent_id": h.get("assigned_delivery_agent_id") or h.get("recipient_agent_id"),
            "status": h.get("status"),
            "delivery_state": h.get("delivery_state") or ("SMTP_ACCEPTED" if h.get("status") == "sent" else ("FAILED" if h.get("status") == "failed" else "QUEUED")),
            "smtp_code": h.get("smtp_code"),
            "smtp_response": h.get("smtp_response"),
            "provider_queue_id": h.get("provider_queue_id"),
            "provider_message_id": h.get("provider_message_id"),
            "message_id": h.get("message_id"),
            "inbox_delivery_verified": bool(h.get("inbox_delivery_verified", False)),
            "recipient_agent_id": h.get("recipient_agent_id"),
            "recipient_email": (h.get("recipient_email") if include_recipient_email else None),
            "masked_recipient_email": h.get("masked_recipient_email") or mask_email_address(h.get("recipient_email")),
            "trigger_mode": h.get("trigger_mode"),
            "report_version": h.get("report_version"),
            "attempt_count": h.get("attempt_count", 0),
            "dispatched_at": h.get("dispatched_at").isoformat() if isinstance(h.get("dispatched_at"), datetime) else h.get("dispatched_at"),
            "last_retry_at": h.get("last_retry_at").isoformat() if isinstance(h.get("last_retry_at"), datetime) else h.get("last_retry_at"),
            "sent_at": h.get("sent_at").isoformat() if isinstance(h.get("sent_at"), datetime) else h.get("sent_at"),
            "created_at": h.get("created_at").isoformat() if isinstance(h.get("created_at"), datetime) else h.get("created_at"),
            "error_message": h.get("error_message"),
            "failure_reason": h.get("failure_reason") or h.get("error_message"),
        }
        for h in history
    ]

    masked_current = mask_email_address(current_email)
    assignment_summary = serialize_doc(latest_assignment_delivery) if latest_assignment_delivery else None
    if assignment_summary:
        hist_assign_email = str(assignment_summary.get("recipient_email") or "").strip().lower()
        if assigned_id and current_email and (
            assignment_summary.get("recipient_agent_id") != assigned_id
            or (hist_assign_email and hist_assign_email != current_email)
        ):
            assignment_summary["stale_recipient_detected"] = True
            assignment_summary["status"] = "pending"
            assignment_summary["delivery_state"] = "QUEUED"
            assignment_summary["smtp_code"] = None
            assignment_summary["smtp_response"] = None
            assignment_summary["provider_queue_id"] = None
            assignment_summary["provider_message_id"] = None
            assignment_summary["message_id"] = None
            assignment_summary["inbox_delivery_verified"] = False
            assignment_summary["retry_available"] = True
            assignment_summary["sent_at"] = None
            assignment_summary["assigned_delivery_agent_id"] = assigned_id
            assignment_summary["recipient_agent_id"] = assigned_id
            assignment_summary["recipient_name"] = current_name or assigned_id
            assignment_summary["recipient_email"] = current_email if include_recipient_email else None
            assignment_summary["masked_recipient_email"] = masked_current
            assignment_summary["error_message"] = (
                "Prior assignment notification targeted an older address/agent; retry to notify the current recipient."
            )
            assignment_summary["failure_reason"] = assignment_summary["error_message"]
        else:
            assignment_summary["email_type"] = "claim_assignment"
            assignment_summary["assigned_delivery_agent_id"] = assigned_id or assignment_summary.get("recipient_agent_id")
            assignment_summary["recipient_name"] = current_name or assignment_summary.get("recipient_name")
            resolved_assign_email = current_email or assignment_summary.get("recipient_email")
            assignment_summary["recipient_email"] = resolved_assign_email if include_recipient_email else None
            assignment_summary["masked_recipient_email"] = mask_email_address(resolved_assign_email)
            assignment_summary["delivery_state"] = assignment_summary.get("delivery_state") or (
                "SMTP_ACCEPTED" if assignment_summary.get("status") == "sent" else ("FAILED" if assignment_summary.get("status") == "failed" else "QUEUED")
            )
            assignment_summary["inbox_delivery_verified"] = bool(assignment_summary.get("inbox_delivery_verified", False))
            assignment_summary["retry_available"] = bool(assigned_id and assignment_summary.get("status") != "in_progress")
            assignment_summary["failure_reason"] = assignment_summary.get("failure_reason") or assignment_summary.get("error_message")
    elif assigned_id:
        assignment_summary = {
            "delivery_id": None,
            "email_type": "claim_assignment",
            "notification_type": "claim_assignment",
            "assigned_delivery_agent_id": assigned_id,
            "recipient_agent_id": assigned_id,
            "recipient_name": current_name or assigned_id,
            "recipient_email": (current_email if include_recipient_email else None),
            "masked_recipient_email": masked_current,
            "status": str(claim.get("assignment_email_status") or "pending"),
            "delivery_state": str(claim.get("assignment_delivery_state") or "QUEUED"),
            "inbox_delivery_verified": False,
            "retry_available": True,
            "attempt_count": 0,
            "sent_at": None,
            "error_message": claim.get("assignment_email_error"),
            "failure_reason": claim.get("assignment_email_error"),
        }

    latest = latest_report_delivery
    latest_email_norm = str((latest or {}).get("recipient_email") or "").strip().lower()
    latest_matches_current_recipient = bool(
        latest
        and assigned_id
        and latest.get("recipient_agent_id") == assigned_id
        and (not current_email or not latest_email_norm or latest_email_norm == current_email)
    )

    if latest and (
        (not assigned_id and latest.get("status") == "recipient_not_assigned")
        or (
            latest_matches_current_recipient
            and (
                latest.get("report_version") == report_version
                or latest.get("status") == "failed"
            )
        )
    ):
        ser = serialize_doc(latest) or {}
        ser["email_type"] = "investigation_report"
        ser["assigned_delivery_agent_id"] = assigned_id or ser.get("recipient_agent_id")
        ser["recipient_name"] = current_name or ser.get("recipient_name")
        resolved_rpt_email = current_email or ser.get("recipient_email")
        ser["recipient_email"] = resolved_rpt_email if include_recipient_email else None
        ser["masked_recipient_email"] = mask_email_address(resolved_rpt_email)
        ser["delivery_state"] = ser.get("delivery_state") or (
            "SMTP_ACCEPTED" if ser.get("status") == "sent" else ("FAILED" if ser.get("status") in ("failed", "recipient_not_assigned") else "QUEUED")
        )
        ser["inbox_delivery_verified"] = bool(ser.get("inbox_delivery_verified", False))
        ser["retry_available"] = bool(assigned_id and ser.get("status") != "in_progress")
        ser["failure_reason"] = ser.get("failure_reason") or ser.get("error_message")
        ser["current_report_version"] = report_version
        ser["assignment_notification"] = assignment_summary
        ser["history"] = history_out
        return ser

    if not assigned_id:
        return {
            "delivery_id": None,
            "claim_id": claim_id,
            "email_type": "investigation_report",
            "report_id": report.get("report_id"),
            "report_version": report_version,
            "current_report_version": report_version,
            "status": "recipient_not_assigned",
            "delivery_state": "FAILED",
            "inbox_delivery_verified": False,
            "retry_available": False,
            "assigned_delivery_agent_id": None,
            "recipient_agent_id": None,
            "recipient_name": None,
            "recipient_email": None,
            "masked_recipient_email": None,
            "sent_at": None,
            "error_message": "No delivery agent assigned to this return claim.",
            "failure_reason": "No delivery agent assigned to this return claim.",
            "assignment_notification": assignment_summary,
            "history": history_out,
        }

    stale_note = None
    if latest and not latest_matches_current_recipient:
        stale_note = (
            "Prior dispatch targeted a superseded email address or previous agent; resend to deliver to the current recipient."
        )

    return {
        "delivery_id": None,
        "claim_id": claim_id,
        "email_type": "investigation_report",
        "report_id": report.get("report_id"),
        "report_version": report_version,
        "current_report_version": report_version,
        "status": "pending",
        "delivery_state": "QUEUED",
        "inbox_delivery_verified": False,
        "retry_available": True,
        "assigned_delivery_agent_id": assigned_id,
        "recipient_agent_id": assigned_id,
        "recipient_name": current_name or assigned_id,
        "recipient_email": (current_email if include_recipient_email else None),
        "masked_recipient_email": masked_current,
        "sent_at": None,
        "error_message": stale_note,
        "failure_reason": stale_note,
        "stale_recipient_detected": bool(stale_note),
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
    to the user's current MongoDB email address via SMTP. Never exposes or logs the raw verification token.
    """
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=30)
    user_code = str(user_doc["user_code"])

    live_user, err_code, err_msg_lookup = resolve_canonical_user_recipient(
        db,
        user_code=user_code,
        require_active=False,
        require_verified=False,
    )
    if err_code is not None or live_user is None:
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="EMPLOYEE_EMAIL_VERIFICATION_FAILED",
            record_ref=user_code,
            details={"reason": err_code or "invalid_or_missing_email"},
        )
        return {
            "verification_id": None,
            "verification_email_status": "failed",
            "verification_expires_at": expires_at.isoformat(),
            "error_message": err_msg_lookup or "Employee email address is missing or invalid.",
        }

    full_name = live_user["full_name"]
    clean_email = live_user["email"]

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
    _apply_standard_headers(
        email_msg,
        subject="RETURN SHIELD AI - Verify Your Updated Email Address",
        from_name=smtp_from_name,
        from_email=smtp_from_email,
        to_name=full_name,
        to_email=clean_email,
    )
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
    now = datetime.now(timezone.utc)
    delivery_id = f"EML-OTP-{uuid4().hex[:8].upper()}"

    live_user, err_code, err_lookup = resolve_canonical_user_recipient(
        db,
        user_code=user_code,
        require_active=True,
        require_verified=False,
    )
    if err_code is not None or live_user is None:
        db["email_deliveries"].insert_one({
            "delivery_id": delivery_id,
            "claim_id": None,
            "notification_type": "password_reset_otp",
            "recipient_agent_id": user_code,
            "recipient_name": user_doc.get("full_name") or user_code,
            "recipient_email": None,
            "status": "failed",
            "dedup_active": False,
            "attempt_count": 0,
            "error_message": err_lookup or "Recipient email is missing or invalid.",
            "created_at": now,
        })
        return {"sent": False, "delivery_id": delivery_id, "error_message": err_lookup}

    full_name = live_user["full_name"]
    clean_email = live_user["email"]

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
    _apply_standard_headers(
        email_msg,
        subject="RETURN SHIELD AI — Password Reset Verification Code",
        from_name=smtp_from_name,
        from_email=smtp_from_email,
        to_name=full_name,
        to_email=clean_email,
    )
    email_msg.set_content(plain_body)
    email_msg.add_alternative(html_body, subtype="html")

    sent_ok, attempts, err_msg, _ = _send_via_smtp_with_telemetry(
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
    now = datetime.now(timezone.utc)
    delivery_id = f"EML-PWD-{uuid4().hex[:8].upper()}"

    live_user, err_code, err_lookup = resolve_canonical_user_recipient(
        db,
        user_code=user_code,
        require_active=False,
        require_verified=False,
    )
    if err_code is not None or live_user is None:
        db["email_deliveries"].insert_one({
            "delivery_id": delivery_id,
            "claim_id": None,
            "notification_type": "password_changed_confirmation",
            "recipient_agent_id": user_code,
            "recipient_name": user_doc.get("full_name") or user_code,
            "recipient_email": None,
            "status": "failed",
            "dedup_active": False,
            "attempt_count": 0,
            "error_message": err_lookup or "Recipient email is missing or invalid.",
            "created_at": now,
        })
        return {"sent": False, "delivery_id": delivery_id, "error_message": err_lookup}

    full_name = live_user["full_name"]
    clean_email = live_user["email"]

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
    _apply_standard_headers(
        email_msg,
        subject="RETURN SHIELD AI — Password Changed Successfully",
        from_name=smtp_from_name,
        from_email=smtp_from_email,
        to_name=full_name,
        to_email=clean_email,
    )
    email_msg.set_content(plain_body)
    email_msg.add_alternative(html_body, subtype="html")

    sent_ok, attempts, err_msg, _ = _send_via_smtp_with_telemetry(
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
