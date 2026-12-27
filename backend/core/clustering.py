from collections import defaultdict
from itertools import combinations
from typing import Any, Dict, List, Set, Tuple

# Only link investigations on concrete shared evidence indicators (never shared hosting/IP alone).
LINKABLE_INDICATOR_TYPES = {"upi_id", "phone", "email", "crypto", "domain", "url"}


def build_infrastructure_clusters(targets: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Cluster complaints/targets based on exact shared evidence indicators.

    Each item in `targets` may include:
      - id: str
      - label: str
      - fraud_type: str (optional)
      - overall_risk: float (optional)
      - status: str (optional)
      - indicators: list[{"type": str, "value": str}] (optional)
    """
    nodes: List[Dict[str, Any]] = []
    node_ids: Set[str] = set()
    indicator_index: Dict[Tuple[str, str], Set[str]] = defaultdict(set)

    for i, t in enumerate(targets):
        node_id = str(t.get("id", f"node-{i}"))
        if node_id in node_ids:
            continue
        node_ids.add(node_id)
        indicators = t.get("indicators", []) or []
        nodes.append({
            "id": node_id,
            "label": t.get("label", node_id),
            "fraud_type": t.get("fraud_type", "unknown"),
            "overall_risk": float(t.get("overall_risk", 0.0) or 0.0),
            "status": t.get("status", "pending"),
            "indicator_count": len(indicators),
        })
        for ind in indicators:
            ind_type = str(ind.get("type", "")).strip().lower()
            ind_val = str(ind.get("value", "")).strip().lower()
            if ind_type in LINKABLE_INDICATOR_TYPES and ind_val:
                indicator_index[(ind_type, ind_val)].add(node_id)

    pair_evidence: Dict[Tuple[str, str], List[Dict[str, str]]] = defaultdict(list)
    for (ind_type, ind_val), linked_nodes in sorted(indicator_index.items()):
        if len(linked_nodes) < 2:
            continue
        for src, dst in combinations(sorted(linked_nodes), 2):
            pair_evidence[(src, dst)].append({
                "indicator_type": ind_type,
                "indicator_value": ind_val,
            })

    edges: List[Dict[str, Any]] = []
    adjacency: Dict[str, Set[str]] = defaultdict(set)
    for (src, dst), shared in sorted(pair_evidence.items()):
        adjacency[src].add(dst)
        adjacency[dst].add(src)
        summary = ", ".join(f"{item['indicator_type']}:{item['indicator_value']}" for item in shared)
        edges.append({
            "source": src,
            "target": dst,
            "weight": len(shared),
            "shared_indicators": shared,
            "reason": f"Shared indicator(s): {summary}",
        })

    # Compute connected components of size >= 2
    visited: Set[str] = set()
    clusters: List[Dict[str, Any]] = []
    cluster_num = 1
    for node in nodes:
        nid = node["id"]
        if nid in visited or nid not in adjacency:
            continue
        stack = [nid]
        component: Set[str] = set()
        while stack:
            curr = stack.pop()
            if curr in visited:
                continue
            visited.add(curr)
            component.add(curr)
            stack.extend(adjacency[curr] - visited)
        if len(component) >= 2:
            comp_members = sorted(component)
            shared_keys = sorted({
                f"{item['indicator_type']}:{item['indicator_value']}"
                for edge in edges
                if edge["source"] in component and edge["target"] in component
                for item in edge["shared_indicators"]
            })
            clusters.append({
                "cluster_id": f"CLUSTER-{cluster_num:03d}",
                "member_ids": comp_members,
                "size": len(comp_members),
                "shared_indicators": shared_keys,
            })
            cluster_num += 1

    return {
        "nodes": nodes,
        "edges": edges,
        "clusters": clusters,
        "summary": {
            "total_nodes": len(nodes),
            "total_edges": len(edges),
            "total_clusters": len(clusters),
        },
    }
