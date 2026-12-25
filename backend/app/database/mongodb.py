from datetime import datetime
import os
from typing import Any
from bson import ObjectId
from pymongo import MongoClient, ASCENDING, DESCENDING, TEXT
from pymongo.database import Database
from pymongo.errors import PyMongoError
from app.core.claim_identity import migrate_canonical_claim_fingerprints
from app.core.config import get_settings
from app.core.workflow import migrate_delivery_feedback_uniqueness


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
    "email_deliveries",
    "delivery_feedback",
    "supervisor_decisions",
    "assignment_history",
    "reports",
    "email_verification_tokens",
    "chatbot_conversations",
    "chatbot_messages",
    "chatbot_knowledge_documents",
    "chatbot_document_chunks",
    "chatbot_ingestion_jobs",
    "chatbot_feedback",
    "password_reset_otps",
    "claim_imports",
    "claim_import_previews",
]


class MongoManager:
    client: MongoClient | None = None
    db_name: str | None = None

    def connect(self, uri: str | None = None, db_name: str | None = None) -> Database:
        settings = get_settings()
        target_uri = uri or settings.MONGODB_URI
        target_db = db_name or settings.MONGODB_DB_NAME
        if (
            (settings.APP_ENV or "").strip().lower() == "test"
            or bool(os.environ.get("PYTEST_CURRENT_TEST"))
        ) and (target_db or "").strip().lower() == "return_shield_ai":
            raise RuntimeError(
                "Test runtime refused connection to operational database 'return_shield_ai'. "
                "Use isolated 'return_shield_ai_test' instead."
            )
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
            return False, latency_ms, str(exc).split("@")[-1]


mongo_manager = MongoManager()


def get_database() -> Database:
    return mongo_manager.get_db()


def ensure_indexes(db: Database) -> None:
    db["users"].create_index([("email", ASCENDING)], unique=True)
    db["users"].create_index([("user_code", ASCENDING)], unique=True)
    db["users"].create_index(
        [("role", ASCENDING)],
        unique=True,
        partialFilterExpression={"role": "admin"},
        name="unique_single_admin_role",
    )
    db["users"].update_many(
        {"preferences.theme": {"$exists": False}},
        {"$set": {"preferences": {"theme": "dark", "theme_explicit": False}}},
    )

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
    migrate_canonical_claim_fingerprints(db)
    db["return_claims"].create_index(
        [("claim_fingerprint", ASCENDING)],
        unique=True,
        partialFilterExpression={"fingerprint_enforced": True},
        name="unique_canonical_claim_fingerprint",
    )
    db["return_claims"].create_index([("content_fingerprint", ASCENDING)])
    db["claim_duplicate_reports"].create_index([("generated_at", DESCENDING)])
    db["return_claims"].create_index([("status", ASCENDING), ("risk_category", ASCENDING)])
    db["return_claims"].create_index([("assigned_delivery_agent_id", ASCENDING), ("status", ASCENDING)])
    db["return_claims"].create_index([("supervisor_review_status", ASCENDING)])
    db["return_claims"].create_index([("delivery_feedback_status", ASCENDING)])
    db["return_claims"].create_index([("assigned_at", DESCENDING)])
    db["return_claims"].create_index([("created_at", DESCENDING)])
    db["return_claims"].create_index([("updated_at", DESCENDING)])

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
    db["notifications"].create_index(
        [("idempotency_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"idempotency_key": {"$type": "string"}},
        name="unique_notification_idempotency",
    )
    db["model_metadata"].create_index([("version", ASCENDING)], unique=True)

    db["email_deliveries"].create_index([("delivery_id", ASCENDING)], unique=True)
    db["email_deliveries"].create_index([("claim_id", ASCENDING), ("created_at", DESCENDING)])
    db["email_deliveries"].create_index([("claim_id", ASCENDING), ("notification_type", ASCENDING), ("created_at", DESCENDING)])
    db["email_deliveries"].create_index([("claim_id", ASCENDING), ("report_version", ASCENDING), ("status", ASCENDING)])
    db["email_deliveries"].create_index(
        [("idempotency_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"dedup_active": True},
        name="unique_active_email_idempotency",
    )

    migrate_delivery_feedback_uniqueness(db)
    db["delivery_feedback"].create_index([("feedback_id", ASCENDING)], unique=True)
    db["delivery_feedback"].create_index(
        [("claim_id", ASCENDING)],
        unique=True,
        partialFilterExpression={"is_active": True},
        name="unique_active_feedback_per_claim",
    )
    db["delivery_feedback"].create_index([("claim_id", ASCENDING), ("submitted_at", DESCENDING)])
    db["delivery_feedback"].create_index([("delivery_agent_id", ASCENDING), ("submitted_at", DESCENDING)])

    db["reports"].create_index([("report_version", ASCENDING)], unique=True)
    db["reports"].create_index([("claim_id", ASCENDING), ("generated_at", DESCENDING)])

    db["email_verification_tokens"].create_index([("token_hash", ASCENDING)], unique=True)
    db["email_verification_tokens"].create_index([("user_code", ASCENDING), ("created_at", DESCENDING)])
    db["email_verification_tokens"].create_index([("expires_at", ASCENDING)])

    db["supervisor_decisions"].create_index([("decision_id", ASCENDING)], unique=True)
    db["supervisor_decisions"].create_index([("claim_id", ASCENDING), ("decided_at", DESCENDING)])

    db["assignment_history"].create_index([("assignment_id", ASCENDING)], unique=True)
    db["assignment_history"].create_index([("claim_id", ASCENDING), ("assigned_at", DESCENDING)])

    db["chatbot_conversations"].create_index([("conversation_id", ASCENDING)], unique=True)
    db["chatbot_conversations"].create_index([("user_code", ASCENDING), ("updated_at", DESCENDING)])

    db["chatbot_messages"].create_index([("message_id", ASCENDING)], unique=True)
    db["chatbot_messages"].create_index([("conversation_id", ASCENDING), ("created_at", ASCENDING)])
    db["chatbot_messages"].create_index([("user_code", ASCENDING), ("created_at", DESCENDING)])

    db["chatbot_knowledge_documents"].create_index([("document_id", ASCENDING)], unique=True)
    db["chatbot_knowledge_documents"].create_index([("source_type", ASCENDING), ("classification", ASCENDING)])
    db["chatbot_knowledge_documents"].create_index([("status", ASCENDING), ("updated_at", DESCENDING)])

    db["chatbot_document_chunks"].create_index([("chunk_id", ASCENDING)], unique=True)
    db["chatbot_document_chunks"].create_index([("document_id", ASCENDING), ("chunk_index", ASCENDING)])
    db["chatbot_document_chunks"].create_index([("allowed_roles", ASCENDING), ("source_type", ASCENDING)])
    db["chatbot_document_chunks"].create_index(
        [("content", TEXT), ("doc_title", TEXT), ("section", TEXT)],
        name="chatbot_chunks_text_idx",
    )

    db["chatbot_ingestion_jobs"].create_index([("job_id", ASCENDING)], unique=True)
    db["chatbot_ingestion_jobs"].create_index([("started_at", DESCENDING)])
    db["chatbot_ingestion_jobs"].create_index([("document_id", ASCENDING), ("started_at", DESCENDING)])

    db["chatbot_feedback"].create_index([("feedback_id", ASCENDING)], unique=True)
    db["chatbot_feedback"].create_index([("message_id", ASCENDING), ("user_code", ASCENDING)], unique=True)
    db["chatbot_feedback"].create_index([("created_at", DESCENDING)])

    db["password_reset_otps"].create_index([("reset_id", ASCENDING)], unique=True)
    db["password_reset_otps"].create_index([("email_normalized", ASCENDING), ("created_at", DESCENDING)])
    db["password_reset_otps"].create_index([("user_code", ASCENDING), ("created_at", DESCENDING)])
    db["password_reset_otps"].create_index(
        [("reset_token_hash", ASCENDING)],
        unique=True,
        partialFilterExpression={"reset_token_hash": {"$type": "string"}},
        name="unique_reset_token_hash",
    )
    db["password_reset_otps"].create_index(
        [("ttl_cleanup_at", ASCENDING)],
        expireAfterSeconds=0,
        name="password_reset_otps_ttl",
    )

    db["claim_imports"].create_index([("import_id", ASCENDING)], unique=True)
    db["claim_imports"].create_index([("created_at", DESCENDING)])
    db["claim_imports"].create_index([("uploaded_by_user_code", ASCENDING), ("created_at", DESCENDING)])
    db["claim_imports"].create_index(
        [("idempotency_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"idempotency_key": {"$type": "string"}},
        name="unique_claim_import_idempotency",
    )

    db["claim_import_previews"].create_index([("preview_id", ASCENDING)], unique=True)
    db["claim_import_previews"].create_index(
        [("expires_at", ASCENDING)],
        expireAfterSeconds=0,
        name="claim_import_previews_ttl",
    )

    db["simulations"].create_index([("simulation_id", ASCENDING)], unique=True)
    db["simulations"].create_index([("is_deleted", ASCENDING), ("created_at", DESCENDING)])
    db["simulations"].create_index([("created_by_id", ASCENDING), ("created_at", DESCENDING)])
    db["simulations"].create_index([("execution_status", ASCENDING)])

    db["simulation_executions"].create_index([("execution_id", ASCENDING)], unique=True)
    db["simulation_executions"].create_index([("simulation_id", ASCENDING), ("executed_at", DESCENDING)])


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
