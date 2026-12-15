import io
from datetime import datetime, timezone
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
    story.append(Paragraph(inv.get("summary") or "No automated investigation run recorded yet.", body_style))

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
