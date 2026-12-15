from fastapi import APIRouter, Depends, Query
from pymongo.database import Database
from app.api.deps import get_current_user
from app.graph.network import build_fraud_graph
from app.database.mongodb import get_database

router = APIRouter(prefix="/graph", tags=["Fraud Network Graph"])


@router.get("")
def get_fraud_network_graph(
    customer_id: str | None = Query(default=None),
    relation_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return build_fraud_graph(
        db,
        focus_customer_id=customer_id,
        relation_filter=relation_type,
        search_node=search,
    )
