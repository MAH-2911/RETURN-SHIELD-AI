from datetime import datetime
from typing import Any
from bson import ObjectId
from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.database import Database
from pymongo.errors import PyMongoError
from app.core.config import get_settings


COLLECTIONS = [
    "users",
    "customers",
    "orders",
    "products",
    "return_claims",
    "evidence",
    "investigations",
    "agent_executions",
    "risk_assessments",
    "fraud_relationships",
    "policies",
    "analyst_decisions",
    "audit_logs",
    "notifications",
    "model_metadata",
]


class MongoManager:
    client: MongoClient | None = None
    db_name: str | None = None

    def connect(self, uri: str | None = None, db_name: str | None = None) -> Database:
        settings = get_settings()
        target_uri = uri or settings.MONGODB_URI
        target_db = db_name or settings.MONGODB_DB_NAME
        if self.client is None:
            self.client = MongoClient(
                target_uri,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
            )
        self.db_name = target_db
        return self.client[target_db]

    def get_db(self) -> Database:
        if self.client is None or self.db_name is None:
            return self.connect()
        return self.client[self.db_name]

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None
            self.db_name = None

    def ping(self) -> tuple[bool, float, str | None]:
        import time
        start = time.perf_counter()
        try:
            db = self.get_db()
            db.command("ping")
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return True, latency_ms, None
        except PyMongoError as exc:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return False, latency_ms, str(exc)


mongo_manager = MongoManager()


def get_database() -> Database:
    return mongo_manager.get_db()


def ensure_indexes(db: Database) -> None:
    db["users"].create_index([("email", ASCENDING)], unique=True)
    db["users"].create_index([("user_code", ASCENDING)], unique=True)

    db["customers"].create_index([("customer_id", ASCENDING)], unique=True)
    db["customers"].create_index([("email", ASCENDING)])
    db["customers"].create_index([("device_ids", ASCENDING)])
    db["customers"].create_index([("ip_addresses", ASCENDING)])

    db["products"].create_index([("sku", ASCENDING)], unique=True)
    db["products"].create_index([("category", ASCENDING)])

    db["orders"].create_index([("order_id", ASCENDING)], unique=True)
    db["orders"].create_index([("customer_id", ASCENDING), ("ordered_at", DESCENDING)])

    db["return_claims"].create_index([("claim_id", ASCENDING)], unique=True)
    db["return_claims"].create_index([("customer_id", ASCENDING), ("created_at", DESCENDING)])
    db["return_claims"].create_index([("order_id", ASCENDING)])
    db["return_claims"].create_index([("status", ASCENDING), ("risk_category", ASCENDING)])
    db["return_claims"].create_index([("created_at", DESCENDING)])

    db["evidence"].create_index([("evidence_id", ASCENDING)], unique=True)
    db["evidence"].create_index([("claim_id", ASCENDING)])
    db["evidence"].create_index([("sha256", ASCENDING)])

    db["investigations"].create_index([("investigation_id", ASCENDING)], unique=True)
    db["investigations"].create_index([("claim_id", ASCENDING), ("started_at", DESCENDING)])

    db["agent_executions"].create_index([("execution_id", ASCENDING)], unique=True)
    db["agent_executions"].create_index([("investigation_id", ASCENDING)])
    db["agent_executions"].create_index([("claim_id", ASCENDING)])

    db["risk_assessments"].create_index([("assessment_id", ASCENDING)], unique=True)
    db["risk_assessments"].create_index([("claim_id", ASCENDING), ("calculated_at", DESCENDING)])

    db["fraud_relationships"].create_index([("source_id", ASCENDING), ("target_id", ASCENDING), ("relation_type", ASCENDING)], unique=True)
    db["fraud_relationships"].create_index([("cluster_id", ASCENDING)])

    db["policies"].create_index([("version", ASCENDING)], unique=True)
    db["policies"].create_index([("is_active", ASCENDING)])

    db["analyst_decisions"].create_index([("decision_id", ASCENDING)], unique=True)
    db["analyst_decisions"].create_index([("claim_id", ASCENDING), ("decided_at", DESCENDING)])

    db["audit_logs"].create_index([("sequence", ASCENDING)], unique=True)
    db["audit_logs"].create_index([("timestamp", DESCENDING)])
    db["audit_logs"].create_index([("record_ref", ASCENDING)])

    db["notifications"].create_index([("created_at", DESCENDING)])
    db["model_metadata"].create_index([("version", ASCENDING)], unique=True)


def serialize_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if isinstance(v, ObjectId):
            out[k] = str(v)
        elif isinstance(v, datetime):
            out[k] = v.isoformat()
        elif isinstance(v, list):
            out[k] = [
                serialize_doc(item) if isinstance(item, dict)
                else str(item) if isinstance(item, ObjectId)
                else item.isoformat() if isinstance(item, datetime)
                else item
                for item in v
            ]
        elif isinstance(v, dict):
            out[k] = serialize_doc(v)
        else:
            out[k] = v
    return out


def to_object_id(value: str | ObjectId) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return ObjectId(value)
