import hashlib
from typing import Any
import networkx as nx
from pymongo.database import Database


def build_fraud_graph(
    db: Database,
    focus_customer_id: str | None = None,
    relation_filter: str | None = None,
    search_node: str | None = None,
) -> dict[str, Any]:
    G = nx.Graph()

    customers = list(db["customers"].find())
    claims = list(db["return_claims"].find())
    orders = list(db["orders"].find())
    relationships = list(db["fraud_relationships"].find())

    cust_map = {c["customer_id"]: c for c in customers if "customer_id" in c}
    flagged_customers = {
        clm["customer_id"]
        for clm in claims
        if clm.get("status") in ("Confirmed Fraud", "REJECTED") or (clm.get("risk_score") or 0) >= 75
    }

    for c in customers:
        cid = c["customer_id"]
        is_flagged = cid in flagged_customers
        G.add_node(
            cid,
            label=cid,
            node_type="flagged_customer" if is_flagged else "customer",
            title=c.get("full_name", cid),
            city=c.get("city", ""),
            detail=f"{c.get('full_name', cid)} · {c.get('city', '')} {c.get('pin_code', '')}",
            risk_tag="Prior Fraud / Critical" if is_flagged else "Customer Account",
        )
        for dev in c.get("device_ids", []):
            G.add_node(
                dev,
                label=dev,
                node_type="device",
                title=f"Device {dev}",
                detail=f"Device identifier associated with {cid}",
                risk_tag="Device Fingerprint",
            )
            G.add_edge(cid, dev, relation_type="SHARED_DEVICE")
        for ip in c.get("ip_addresses", []):
            ip_node = f"IP-{ip}" if not str(ip).startswith("IP-") else str(ip)
            G.add_node(
                ip_node,
                label=ip_node,
                node_type="ip",
                title=ip_node,
                detail=f"IP identifier observed in session logs for {cid}",
                risk_tag="IP Identifier",
            )
            G.add_edge(cid, ip_node, relation_type="SHARED_IP")
        norm_addr = " ".join(str(c.get("address_line") or "").strip().lower().split())
        pin = str(c.get("pin_code") or "").strip()
        if norm_addr and pin:
            addr_digest = hashlib.sha1(f"{norm_addr}|{pin}".encode("utf-8")).hexdigest()[:6].upper()
            addr_node = f"ADDR-{pin}-{addr_digest}"
            G.add_node(
                addr_node,
                label=f"{str(c.get('address_line', ''))[:22]} ({pin})",
                node_type="address",
                title=f"{c.get('address_line', '')}, {c.get('city', '')} {pin}",
                detail=f"{c.get('address_line', '')}, {c.get('city', '')} {pin}",
                risk_tag="Shipping Address",
            )
            G.add_edge(cid, addr_node, relation_type="SHARED_ADDRESS")

    for o in orders:
        oid = o["order_id"]
        cid = o["customer_id"]
        G.add_node(
            oid,
            label=oid,
            node_type="order",
            title=oid,
            detail=f"Order {oid} · ₹{o.get('order_value_inr', 0):,.0f} · {o.get('payment_method', 'UPI')}",
            risk_tag="Order Record",
        )
        if cid in G:
            G.add_edge(cid, oid, relation_type="PLACED_ORDER")

    for clm in claims:
        clm_id = clm["claim_id"]
        cid = clm["customer_id"]
        oid = clm.get("order_id")
        G.add_node(
            clm_id,
            label=clm_id,
            node_type="claim",
            title=clm_id,
            detail=f"Claim {clm_id} · ₹{clm.get('refund_amount_inr', 0):,.0f} · {clm.get('status', '')}",
            risk_tag=f"{clm.get('risk_category', 'Unscored')} ({clm.get('risk_score', 0)})",
        )
        if cid in G:
            G.add_edge(cid, clm_id, relation_type="FILED_CLAIM")
        if oid and oid in G:
            G.add_edge(oid, clm_id, relation_type="CLAIM_FOR_ORDER")

    for rel in relationships:
        src = rel["source_id"]
        tgt = rel["target_id"]
        rtype = rel.get("relation_type", "LINKED")
        if src not in G:
            G.add_node(src, label=src, node_type=rel.get("source_type", "entity"), title=src, detail=rel.get("notes", ""), risk_tag=rtype)
        if tgt not in G:
            G.add_node(tgt, label=tgt, node_type=rel.get("target_type", "entity"), title=tgt, detail=rel.get("notes", ""), risk_tag=rtype)
        G.add_edge(src, tgt, relation_type=rtype)

    # Identify clusters using NetworkX connected components
    components = list(nx.connected_components(G))
    node_to_cluster: dict[str, int] = {}
    suspicious_clusters: list[dict[str, Any]] = []

    for idx, comp in enumerate(sorted(components, key=len, reverse=True), start=1):
        for n in comp:
            node_to_cluster[n] = idx
        cust_nodes = sorted([n for n in comp if G.nodes[n].get("node_type") in ("customer", "flagged_customer")])
        flagged_in_comp = sorted([n for n in comp if G.nodes[n].get("node_type") == "flagged_customer"])
        shared_devices = sorted([
            n for n in comp
            if G.nodes[n].get("node_type") == "device" and G.degree(n) >= 2
        ])
        shared_ips = sorted([
            n for n in comp
            if G.nodes[n].get("node_type") == "ip" and G.degree(n) >= 2
        ])
        shared_addresses = sorted([
            n for n in comp
            if G.nodes[n].get("node_type") == "address" and G.degree(n) >= 2
        ])
        if len(cust_nodes) >= 2 or flagged_in_comp:
            reasons: list[str] = []
            if shared_devices:
                reasons.append(f"{len(shared_devices)} shared device(s)")
            if shared_ips:
                reasons.append(f"{len(shared_ips)} shared IP(s)")
            if shared_addresses:
                reasons.append(f"{len(shared_addresses)} shared address(es)")
            if len(cust_nodes) >= 2 and not reasons:
                reasons.append("cross-account relationship linkage")
            if flagged_in_comp:
                reasons.append(f"{len(flagged_in_comp)} flagged account(s)")
            primary_customer = flagged_in_comp[0] if flagged_in_comp else (cust_nodes[0] if cust_nodes else "")
            preview_custs = ", ".join(cust_nodes[:3])
            if len(cust_nodes) > 3:
                preview_custs = f"{preview_custs} +{len(cust_nodes) - 3}"
            suspicious_clusters.append({
                "cluster_id": f"Cluster #{idx}",
                "cluster_num": idx,
                "cluster_label": preview_custs or f"Cluster #{idx}",
                "primary_customer_id": primary_customer,
                "node_count": len(comp),
                "customer_count": len(cust_nodes),
                "entity_count": max(0, len(comp) - len(cust_nodes)),
                "edge_count": G.subgraph(comp).number_of_edges(),
                "customer_ids": cust_nodes,
                "flagged_accounts": flagged_in_comp,
                "shared_devices": shared_devices,
                "shared_ips": shared_ips,
                "shared_addresses": shared_addresses,
                "qualification_reason": "; ".join(reasons) or "Network component under review",
                "note": "Shared identifiers indicate linkage requiring review, not standalone proof of fraud.",
            })

    # Optional focus subgraph
    sub_nodes = set(G.nodes())
    if focus_customer_id:
        if focus_customer_id in G:
            cid_cluster = node_to_cluster.get(focus_customer_id)
            sub_nodes = {n for n, c in node_to_cluster.items() if c == cid_cluster}
        elif focus_customer_id.startswith("Cluster #"):
            try:
                target_num = int(focus_customer_id.replace("Cluster #", "").strip())
                matched_nodes = {n for n, c in node_to_cluster.items() if c == target_num}
                if matched_nodes:
                    sub_nodes = matched_nodes
            except ValueError:
                pass
    elif search_node:
        q = search_node.strip().upper()
        matched = [n for n in G.nodes() if q in n.upper()]
        if matched:
            target_clusters = {node_to_cluster[m] for m in matched}
            sub_nodes = {n for n, c in node_to_cluster.items() if c in target_clusters}

    H = G.subgraph(sub_nodes).copy()
    if relation_filter and relation_filter != "ALL":
        keep_edges = [
            (u, v) for u, v, d in H.edges(data=True)
            if d.get("relation_type") == relation_filter
        ]
        H_filtered = nx.Graph()
        for u, v in keep_edges:
            H_filtered.add_node(u, **H.nodes[u])
            H_filtered.add_node(v, **H.nodes[v])
            H_filtered.add_edge(u, v, **H.edges[u, v])
        H = H_filtered

    nodes_out = []
    for n, attrs in H.nodes(data=True):
        nodes_out.append({
            "data": {
                "id": n,
                "label": attrs.get("label", n),
                "node_type": attrs.get("node_type", "entity"),
                "title": attrs.get("title", n),
                "detail": attrs.get("detail", ""),
                "risk_tag": attrs.get("risk_tag", ""),
                "degree": H.degree(n),
                "cluster_id": f"Cluster #{node_to_cluster.get(n, 0)}",
            }
        })

    edges_out = []
    for u, v, attrs in H.edges(data=True):
        edges_out.append({
            "data": {
                "id": f"{u}__{v}",
                "source": u,
                "target": v,
                "relation_type": attrs.get("relation_type", "LINKED"),
            }
        })

    return {
        "nodes": nodes_out,
        "edges": edges_out,
        "node_count": len(nodes_out),
        "edge_count": len(edges_out),
        "total_clusters": len(suspicious_clusters),
        "total_customers": len(customers),
        "suspicious_clusters": suspicious_clusters,
        "guardrail_note": "Shared IP addresses, exact shipping addresses, or devices are relational indicators only and do not independently prove coordinated fraud.",
    }


def analyze_customer_graph_risk(db: Database, customer_id: str) -> dict[str, Any]:
    graph_data = build_fraud_graph(db, focus_customer_id=customer_id)
    nodes = graph_data["nodes"]
    edges = graph_data["edges"]

    linked_customers = [
        n["data"]["id"]
        for n in nodes
        if n["data"]["node_type"] in ("customer", "flagged_customer") and n["data"]["id"] != customer_id
    ]
    flagged_links = [
        n["data"]["id"]
        for n in nodes
        if n["data"]["node_type"] == "flagged_customer" and n["data"]["id"] != customer_id
    ]
    shared_devices = [
        n["data"]["id"]
        for n in nodes
        if n["data"]["node_type"] == "device" and n["data"]["degree"] >= 2
    ]
    shared_ips = [
        n["data"]["id"]
        for n in nodes
        if n["data"]["node_type"] == "ip" and n["data"]["degree"] >= 2
    ]
    shared_addresses = [
        n["data"]["id"]
        for n in nodes
        if n["data"]["node_type"] == "address" and n["data"]["degree"] >= 2
    ]

    # Carefully score without treating shared IP/device alone as fraud proof
    raw_score = 0.0
    if shared_devices:
        raw_score += min(35.0, 22.0 + 6.0 * len(shared_devices))
    if shared_ips:
        raw_score += min(20.0, 12.0 + 4.0 * len(shared_ips))
    if shared_addresses:
        raw_score += min(20.0, 12.0 + 4.0 * len(shared_addresses))
    if flagged_links:
        raw_score += min(45.0, 32.0 + 10.0 * (len(flagged_links) - 1))
    elif len(linked_customers) >= 2:
        raw_score += 18.0

    raw_score = round(min(100.0, raw_score), 1)
    return {
        "customer_id": customer_id,
        "cluster_node_count": len(nodes),
        "cluster_edge_count": len(edges),
        "linked_customers": linked_customers,
        "flagged_linked_customers": flagged_links,
        "shared_devices": shared_devices,
        "shared_ips": shared_ips,
        "shared_addresses": shared_addresses,
        "graph_risk_raw_score": raw_score,
        "guardrail_note": graph_data["guardrail_note"],
    }
