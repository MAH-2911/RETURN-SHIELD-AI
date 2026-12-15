from typing import Any
from app.agents.base import BaseSpecialistAgent
from app.graph.network import analyze_customer_graph_risk


class GraphInvestigationAgent(BaseSpecialistAgent):
    agent_code = "AG-02"
    agent_name = "Graph Investigation Agent"
    tools_used = ["networkx_cluster_query", "shared_identifier_matcher"]

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        db = context["db"]
        claim = context["claim"]
        customer_id = claim["customer_id"]
        ref_id = f"REF-GR-{claim['claim_id'].split('-')[-1]}"

        graph_res = analyze_customer_graph_risk(db, customer_id)
        findings: list[dict[str, Any]] = []

        if graph_res["shared_devices"]:
            findings.append({
                "finding_id": "FND-GR-01",
                "classification": "OBSERVED",
                "description": (
                    f"Device identifier(s) {', '.join(graph_res['shared_devices'])} observed across "
                    f"multiple accounts ({', '.join(graph_res['linked_customers']) or 'cluster'})."
                ),
                "source_ref": ref_id,
                "confidence": 0.92,
            })

        if graph_res["flagged_linked_customers"]:
            findings.append({
                "finding_id": "FND-GR-02",
                "classification": "OBSERVED",
                "description": (
                    f"Linked via shared identifiers to previously flagged account(s): "
                    f"{', '.join(graph_res['flagged_linked_customers'])}. Shared identifiers require context and are not standalone fraud proof."
                ),
                "source_ref": ref_id,
                "confidence": 0.88,
            })
        elif graph_res["shared_ips"] or graph_res["shared_addresses"]:
            findings.append({
                "finding_id": "FND-GR-03",
                "classification": "INFERRED",
                "description": (
                    "Shared IP/PIN cluster detected; could represent household/shared network rather than coordinated abuse."
                ),
                "source_ref": ref_id,
                "confidence": 0.68,
            })

        raw_score = float(graph_res["graph_risk_raw_score"])
        summary = (
            findings[0]["description"]
            if findings
            else "No shared devices, IPs, or suspicious multi-account clusters found."
        )

        return {
            "status": "completed",
            "inputs_summary": {"customer_id": customer_id},
            "outputs": {
                **graph_res,
                "raw_score": raw_score,
                "is_missing": False,
                "summary": summary,
                "evidence_refs": [ref_id],
            },
            "findings": findings,
            "evidence_refs": [ref_id],
        }
