import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from app.schemas.investigation import AgentExecutionResult, AgentFinding


class BaseSpecialistAgent(ABC):
    agent_code: str = "AG-00"
    agent_name: str = "Base Agent"
    tools_used: list[str] = []

    def run(self, context: dict[str, Any]) -> AgentExecutionResult:
        start = time.perf_counter()
        exec_id = f"EXE-{self.agent_code}-{uuid4().hex[:6].upper()}"
        inv_id = context.get("investigation_id", "INV-UNKNOWN")
        claim_id = context.get("claim_id", "CLM-UNKNOWN")

        try:
            res = self.execute(context)
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            findings = [
                AgentFinding(**f) if isinstance(f, dict) else f
                for f in res.get("findings", [])
            ]
            return AgentExecutionResult(
                execution_id=exec_id,
                investigation_id=inv_id,
                claim_id=claim_id,
                agent_code=self.agent_code,
                agent_name=self.agent_name,
                status=res.get("status", "completed"),
                execution_time_ms=elapsed_ms,
                inputs_summary=res.get("inputs_summary", {}),
                tools_used=res.get("tools_used", self.tools_used),
                outputs=res.get("outputs", {}),
                findings=findings,
                evidence_refs=res.get("evidence_refs", []),
                error_message=res.get("error_message"),
                fallback_used=bool(res.get("fallback_used", False)),
                executed_at=datetime.now(timezone.utc),
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return AgentExecutionResult(
                execution_id=exec_id,
                investigation_id=inv_id,
                claim_id=claim_id,
                agent_code=self.agent_code,
                agent_name=self.agent_name,
                status="failed",
                execution_time_ms=elapsed_ms,
                inputs_summary={"claim_id": claim_id},
                tools_used=self.tools_used,
                outputs={"fallback_raw_score": 0.0, "is_missing": True},
                findings=[],
                evidence_refs=[],
                error_message=str(exc),
                fallback_used=True,
                executed_at=datetime.now(timezone.utc),
            )

    @abstractmethod
    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError
