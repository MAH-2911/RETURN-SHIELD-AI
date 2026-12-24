import hashlib
import io
from datetime import datetime, timezone
from html import escape
from typing import Any
from pymongo.database import Database
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from app.database.mongodb import serialize_doc


def build_investigation_report(db: Database, claim_id: str) -> dict[str, Any]:
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise ValueError(f"Claim '{claim_id}' not found.")

    customer = db["customers"].find_one({"customer_id": claim["customer_id"]})
    order = db["orders"].find_one({"order_id": claim["order_id"]})
    product = db["products"].find_one({"sku": (order or {}).get("sku")}) if order else None
    investigation = db["investigations"].find_one(
        {"claim_id": claim_id},
        sort=[("completed_at", -1)],
    )
    risk_assessment = db["risk_assessments"].find_one(
        {"claim_id": claim_id},
        sort=[("calculated_at", -1)],
    )
    agent_executions = []
    if investigation:
        agent_executions = list(
            db["agent_executions"].find({"investigation_id": investigation["investigation_id"]})
        )
    evidence_items = list(db["evidence"].find({"claim_id": claim_id}))
    decisions = list(
        db["analyst_decisions"].find({"claim_id": claim_id}).sort("decided_at", -1)
    )
    audit_entries = list(
        db["audit_logs"].find({"record_ref": claim_id}).sort("sequence", -1).limit(15)
    )

    return serialize_doc({
        "report_id": f"RPT-{claim_id.replace('CLM-', '')}",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "claim": claim,
        "customer": customer,
        "order": order,
        "product": product,
        "investigation": investigation,
        "risk_assessment": risk_assessment,
        "agent_executions": agent_executions,
        "evidence": evidence_items,
        "analyst_decisions": decisions,
        "audit_trail": audit_entries,
        "disclaimer": (
            "Return Shield AI investigation reports present observed signals, inferred indicators, and analyst decisions. "
            "Automated risk scores never establish guilt without human analyst adjudication."
        ),
    })


def generate_report_pdf(report: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("RSA_Title", parent=styles["Heading1"], fontSize=16, textColor=colors.HexColor("#202833"))
    h2_style = ParagraphStyle("RSA_H2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#315F91"), spaceBefore=10)
    body_style = ParagraphStyle("RSA_Body", parent=styles["BodyText"], fontSize=9.5, leading=13, textColor=colors.HexColor("#202833"))

    claim = report.get("claim") or {}
    customer = report.get("customer") or {}
    order = report.get("order") or {}
    inv = report.get("investigation") or {}
    risk = report.get("risk_assessment") or {}
    decisions = report.get("analyst_decisions") or []
    latest_dec = decisions[0] if decisions else None

    story = [
        Paragraph(f"Return Shield AI — Investigation Case Report ({report['report_id']})", title_style),
        Paragraph(f"Generated: {report['generated_at']} | Claim ID: {claim.get('claim_id')} | Status: {claim.get('status')}", body_style),
        Spacer(1, 10),
    ]

    summary_rows = [
        ["Customer", f"{customer.get('full_name', 'N/A')} ({customer.get('customer_id', 'N/A')})"],
        ["Order & Product", f"{order.get('order_id', 'N/A')} | {claim.get('product_name', 'N/A')} | INR {claim.get('refund_amount_inr', 0):,.2f}"],
        ["Return Reason", f"{claim.get('return_reason_category', '')}: {claim.get('return_reason_text', '')}"],
        ["Composite Risk Score", f"{risk.get('composite_score', claim.get('risk_score', 'Unscored'))} / 100 ({risk.get('risk_category', claim.get('risk_category', 'N/A'))})"],
        ["Confidence & Completeness", f"Confidence: {risk.get('confidence', 'N/A')} | Completeness: {risk.get('data_completeness', 'N/A')}%"],
        ["Latest Analyst Decision", f"{latest_dec.get('decision')} by {latest_dec.get('analyst_name')} — {latest_dec.get('notes')}" if latest_dec else "Pending Analyst Review"],
    ]
    tbl = Table(summary_rows, colWidths=[150, 360])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F3F5")),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#202833")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E1E5EA")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 10))

    story.append(Paragraph("Investigation Summary", h2_style))
    expl_source = inv.get("explanation_source") or "deterministic_fallback"
    expl_model = inv.get("llm_model") or ""
    source_line = f"<i>Explanation Source: {expl_source}" + (f" ({expl_model})" if expl_model and expl_source != "deterministic_fallback" else "") + "</i>"
    story.append(Paragraph(source_line, body_style))
    story.append(Paragraph(inv.get("summary") or "No automated investigation run recorded yet.", body_style))
    struct_expl = inv.get("structured_explanation") or {}
    if struct_expl.get("risk_explanation"):
        story.append(Paragraph(f"<b>Risk Rationale:</b> {struct_expl['risk_explanation']}", body_style))
    if struct_expl.get("evidence_gaps"):
        story.append(Paragraph(f"<b>Evidence Gaps:</b> {'; '.join(struct_expl['evidence_gaps'][:4])}", body_style))

    if risk.get("factors"):
        story.append(Paragraph("Weighted Risk Factor Breakdown", h2_style))
        factor_rows = [["Factor", "Weight", "Raw Score", "Contribution", "Notes"]]
        for f in risk["factors"]:
            factor_rows.append([
                f["factor_name"],
                f"{f['weight_percent']}%",
                "Missing (0)" if f["is_missing"] else f"{f['raw_factor_score']}/100",
                f"{f['weighted_contribution']}",
                f["evidence_summary"][:90],
            ])
        ftbl = Table(factor_rows, colWidths=[130, 45, 65, 65, 205])
        ftbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#202833")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E1E5EA")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(ftbl)

    if report.get("evidence"):
        story.append(Paragraph("Attached Evidence Summary (Customer vs Delivery Agent)", h2_style))
        for ev in report["evidence"][:12]:
            src_label = (
                "Customer-Submitted Evidence"
                if (
                    ev.get("evidence_category") == "customer_submitted_evidence"
                    or ev.get("evidence_source") == "customer_submitted_bulk_import"
                )
                else (
                    "Delivery Agent Inspection Evidence"
                    if ev.get("uploaded_by_role") == "Delivery Agent"
                    or ev.get("evidence_category") == "delivery_inspection_evidence"
                    else "Analyst Evidence Upload"
                )
            )
            story.append(Paragraph(
                f"<b>{escape(str(ev.get('evidence_id', '')))}</b> [{escape(src_label)}] · "
                f"{escape(str(ev.get('original_filename') or ev.get('filename') or ''))} · "
                f"SHA-256 {escape(str(ev.get('sha256') or '')[:16])}...",
                body_style,
            ))

    if report.get("agent_executions"):
        story.append(Paragraph("Seven Specialist Agent Executions", h2_style))
        for ex in report["agent_executions"]:
            story.append(Paragraph(
                f"<b>{ex['agent_code']} {ex['agent_name']}</b> [{ex['status']} · {ex['execution_time_ms']}ms]: "
                f"{ex.get('outputs', {}).get('summary', '')}",
                body_style,
            ))

    if report.get("audit_trail"):
        story.append(Paragraph("Tamper-Evident Audit References", h2_style))
        for a in report["audit_trail"][:8]:
            story.append(Paragraph(
                f"Seq #{a['sequence']} | {a['timestamp_iso']} | {a['event_type']} | {a['actor_email']} | {a['digest_short']}",
                body_style,
            ))

    story.append(Spacer(1, 12))
    story.append(Paragraph(f"<i>{report['disclaimer']}</i>", body_style))

    doc.build(story)
    return buf.getvalue()


def compute_report_version(report: dict[str, Any]) -> str:
    """Deterministic version token for duplicate-delivery prevention per finalized report snapshot."""
    claim = report.get("claim") or {}
    inv = report.get("investigation") or {}
    decisions = report.get("analyst_decisions") or []
    latest_dec_id = decisions[0].get("decision_id", "none") if decisions else "none"
    fingerprint = "|".join([
        str(claim.get("claim_id", "")),
        str(claim.get("assigned_delivery_agent_id", "")),
        str(inv.get("investigation_id", "none")),
        str(latest_dec_id),
        str(claim.get("product_name", "")),
    ])
    digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:10].upper()
    return f"{report.get('report_id', 'RPT')}-{digest}"


def persist_investigation_report(
    db: Database,
    *,
    claim_id: str,
    report: dict[str, Any],
    pdf_bytes: bytes,
    actor: dict[str, Any],
    forwarded: bool = False,
) -> dict[str, Any]:
    """Validate generated PDF bytes and persist versioned investigation report metadata in MongoDB."""
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
        raise ValueError("Generated investigation report did not produce valid PDF bytes.")

    report_id = str(report.get("report_id") or f"RPT-{claim_id.replace('CLM-', '')}")
    report_version = compute_report_version(report)
    pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    now = datetime.now(timezone.utc)
    inv = report.get("investigation") or {}

    record = {
        "report_id": report_id,
        "report_version": report_version,
        "claim_id": claim_id,
        "investigation_id": inv.get("investigation_id"),
        "pdf_sha256": pdf_sha256,
        "pdf_size_bytes": len(pdf_bytes),
        "forwarded_to_supervisor": forwarded,
        "generated_by_id": actor.get("user_code"),
        "generated_by_email": actor.get("email"),
        "generated_at": now,
        "updated_at": now,
    }
    db["reports"].update_one(
        {"report_version": report_version},
        {
            "$set": {
                "pdf_sha256": pdf_sha256,
                "pdf_size_bytes": len(pdf_bytes),
                "forwarded_to_supervisor": forwarded,
                "updated_at": now,
            },
            "$setOnInsert": {
                "report_id": report_id,
                "report_version": report_version,
                "claim_id": claim_id,
                "investigation_id": inv.get("investigation_id"),
                "generated_by_id": actor.get("user_code"),
                "generated_by_email": actor.get("email"),
                "generated_at": now,
            },
        },
        upsert=True,
    )
    db["return_claims"].update_one(
        {"claim_id": claim_id},
        {
            "$set": {
                "latest_report_id": report_id,
                "latest_report_version": report_version,
                "latest_report_generated_at": now,
            }
        },
    )
    return serialize_doc(record) or record


def _delivery_handling_instructions(status: str, outbound_weight_grams: Any) -> str:
    weight_note = f"{outbound_weight_grams} g" if outbound_weight_grams is not None else "baseline manifest weight"
    if status in ("Approved Legitimate", "ACCEPTED"):
        return (
            "Proceed with finalized reverse-logistics intake and seal verification. "
            "Confirm outer parcel intact and tag SKU before hub dispatch."
        )
    if status in ("Awaiting Evidence", "AWAITING_DELIVERY_AGENT_FEEDBACK"):
        return (
            f"Verify package seal integrity at pickup, capture at least one clear inspection photograph, "
            f"record gross weight ({weight_note}), and submit feedback in the Delivery Inspection Portal."
        )
    if status in ("Escalated to Supervisor", "Confirmed Fraud", "REJECTED", "ADDITIONAL_INVESTIGATION_REQUIRED"):
        return (
            f"Hold return intake at Quarantine Desk. Verify package SKU, gross weight ({weight_note}), "
            "and attach physical inspection photographs before warehouse restocking."
        )
    return (
        f"Inspect package seal integrity at handoff, record gross weight ({weight_note}), verify SKU matches dispatch label, "
        "and upload at least one inspection photo in the Delivery Inspection Portal."
    )


def build_delivery_agent_report_context(report: dict[str, Any], delivery_agent: dict[str, Any]) -> dict[str, Any]:
    """Privacy-filtered operational view for Delivery Agents: excludes scores, AI reasoning, analyst notes, and customer PII."""
    claim = report.get("claim") or {}
    order = report.get("order") or {}
    customer = report.get("customer") or {}
    status = str(claim.get("status") or "Queued for Agent Scoring")
    outbound_weight = order.get("outbound_weight_grams")

    return {
        "report_id": report.get("report_id", ""),
        "report_version": compute_report_version(report),
        "generated_at": report.get("generated_at", datetime.now(timezone.utc).isoformat()),
        "delivery_agent_id": delivery_agent.get("user_code", ""),
        "delivery_agent_name": delivery_agent.get("full_name", "Assigned Delivery Agent"),
        "claim_id": claim.get("claim_id", ""),
        "order_id": order.get("order_id") or claim.get("order_id", ""),
        "product_name": claim.get("product_name", "N/A"),
        "product_sku": claim.get("product_sku") or order.get("sku", "N/A"),
        "return_status": status,
        "return_reason_category": claim.get("return_reason_category", "General Return"),
        "shipping_city": order.get("shipping_city") or customer.get("city") or "N/A",
        "shipping_pin": order.get("shipping_pin") or customer.get("pin_code") or "N/A",
        "outbound_weight_grams": outbound_weight,
        "handling_instructions": _delivery_handling_instructions(status, outbound_weight),
    }


def generate_delivery_agent_pdf(report: dict[str, Any], delivery_agent: dict[str, Any]) -> bytes:
    """Render privacy-filtered PDF containing strictly operational return-handling instructions."""
    ctx = build_delivery_agent_report_context(report, delivery_agent)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("RSA_DLV_Title", parent=styles["Heading1"], fontSize=15, textColor=colors.HexColor("#202833"))
    h2_style = ParagraphStyle("RSA_DLV_H2", parent=styles["Heading2"], fontSize=11, textColor=colors.HexColor("#315F91"), spaceBefore=10)
    body_style = ParagraphStyle("RSA_DLV_Body", parent=styles["BodyText"], fontSize=9.5, leading=13, textColor=colors.HexColor("#202833"))

    story = [
        Paragraph(f"Return Shield AI — Delivery Return Dispatch ({escape(ctx['report_id'])})", title_style),
        Paragraph(
            f"Version: {escape(ctx['report_version'])} | Generated: {escape(str(ctx['generated_at']))}",
            body_style,
        ),
        Spacer(1, 10),
    ]

    rows = [
        ["Assigned Delivery Agent", f"{ctx['delivery_agent_name']} ({ctx['delivery_agent_id']})"],
        ["Claim ID", ctx["claim_id"]],
        ["Order ID", ctx["order_id"]],
        ["Product & SKU", f"{ctx['product_name']} ({ctx['product_sku']})"],
        ["Return Status", ctx["return_status"]],
        ["Return Category", ctx["return_reason_category"]],
        ["Hub City / PIN", f"{ctx['shipping_city']} - {ctx['shipping_pin']}"],
        [
            "Expected Outbound Weight",
            f"{ctx['outbound_weight_grams']} g" if ctx["outbound_weight_grams"] is not None else "Standard SKU weight",
        ],
    ]
    tbl = Table(rows, colWidths=[160, 350])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F3F5")),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#202833")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E1E5EA")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 12))
    story.append(Paragraph("Return-Handling &amp; Inspection Requirements", h2_style))
    story.append(Paragraph(escape(ctx["handling_instructions"]), body_style))
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "Portal Action Required: Log into the Return Shield AI Delivery Inspection Portal, capture and upload at least one "
            "physical parcel/product inspection photograph, and submit your operational feedback.",
            body_style,
        )
    )
    story.append(Spacer(1, 14))
    story.append(
        Paragraph(
            "<i>Confidentiality Notice: Operational dispatch copy for authorized return logistics only. "
            "Internal investigation records and personal customer details are excluded.</i>",
            body_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
