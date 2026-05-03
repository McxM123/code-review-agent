import logging
import uuid
from typing import Dict, List, Any, Optional
from datetime import datetime
from enum import Enum
from dataclasses import dataclass, field

from core.exceptions import AgentExecutionError
from core.rule_engine import RuleEngine, RuleMatch
from core.diff_analyzer import DiffParser, DiffAnalysisResult

logger = logging.getLogger(__name__)


class FixStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    APPLIED = "applied"


@dataclass
class FixItem:
    id: str
    finding_id: str
    original_code: str
    fixed_code: str
    explanation: str
    risk_level: str
    auto_fixable: bool
    status: FixStatus = FixStatus.PENDING
    error: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class FixWorkflowResult:
    workflow_id: str
    total_fixes: int
    successful_fixes: int
    failed_fixes: int
    fixes: List[FixItem]
    summary: str
    created_at: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "total_fixes": self.total_fixes,
            "successful_fixes": self.successful_fixes,
            "failed_fixes": self.failed_fixes,
            "fixes": [
                {
                    "id": f.id,
                    "finding_id": f.finding_id,
                    "original_code": f.original_code,
                    "fixed_code": f.fixed_code,
                    "explanation": f.explanation,
                    "risk_level": f.risk_level,
                    "auto_fixable": f.auto_fixable,
                    "status": f.status.value,
                    "error": f.error,
                }
                for f in self.fixes
            ],
            "summary": self.summary,
            "created_at": self.created_at.isoformat(),
        }


class AutoFixWorkflow:
    def __init__(self):
        self._results: Dict[str, FixWorkflowResult] = {}

    async def generate_fixes(
        self,
        findings: List[Dict[str, Any]],
        code: str,
        language: str,
        refactor_agent=None,
    ) -> FixWorkflowResult:
        workflow_id = str(uuid.uuid4())
        fixes: List[FixItem] = []
        successful = 0
        failed = 0

        fixable_findings = [
            f for f in findings
            if f.get("severity") in ("CRITICAL", "HIGH", "MEDIUM")
        ]

        for finding in fixable_findings:
            fix_id = str(uuid.uuid4())
            finding_id = finding.get("rule_id", finding.get("id", "unknown"))

            if refactor_agent is not None:
                try:
                    fixed_code = await refactor_agent.generate_auto_fix(
                        finding, code, language
                    )
                    if fixed_code:
                        fixes.append(FixItem(
                            id=fix_id,
                            finding_id=finding_id,
                            original_code=finding.get("code_snippet", ""),
                            fixed_code=fixed_code,
                            explanation=f"Auto-fix for: {finding.get('title', 'Unknown')}",
                            risk_level="medium",
                            auto_fixable=True,
                            status=FixStatus.COMPLETED,
                        ))
                        successful += 1
                    else:
                        fixes.append(FixItem(
                            id=fix_id,
                            finding_id=finding_id,
                            original_code=finding.get("code_snippet", ""),
                            fixed_code="",
                            explanation="Agent could not generate a fix",
                            risk_level="high",
                            auto_fixable=False,
                            status=FixStatus.FAILED,
                            error="Empty fix returned",
                        ))
                        failed += 1
                except Exception as e:
                    logger.error(f"Auto-fix failed for {finding_id}: {e}")
                    fixes.append(FixItem(
                        id=fix_id,
                        finding_id=finding_id,
                        original_code=finding.get("code_snippet", ""),
                        fixed_code="",
                        explanation=f"Fix generation failed: {str(e)}",
                        risk_level="high",
                        auto_fixable=False,
                        status=FixStatus.FAILED,
                        error=str(e),
                    ))
                    failed += 1
            else:
                suggestion = finding.get("suggestion", "")
                if suggestion:
                    fixes.append(FixItem(
                        id=fix_id,
                        finding_id=finding_id,
                        original_code=finding.get("code_snippet", ""),
                        fixed_code="",
                        explanation=suggestion,
                        risk_level="low",
                        auto_fixable=False,
                        status=FixStatus.PENDING,
                    ))
                else:
                    fixes.append(FixItem(
                        id=fix_id,
                        finding_id=finding_id,
                        original_code=finding.get("code_snippet", ""),
                        fixed_code="",
                        explanation="No suggestion available",
                        risk_level="high",
                        auto_fixable=False,
                        status=FixStatus.FAILED,
                        error="No suggestion provided",
                    ))
                    failed += 1

        summary_parts = [f"{len(fixes)} fixes generated"]
        if successful > 0:
            summary_parts.append(f"{successful} auto-fixable")
        if failed > 0:
            summary_parts.append(f"{failed} failed")
        summary = " | ".join(summary_parts)

        result = FixWorkflowResult(
            workflow_id=workflow_id,
            total_fixes=len(fixes),
            successful_fixes=successful,
            failed_fixes=failed,
            fixes=fixes,
            summary=summary,
        )

        self._results[workflow_id] = result
        return result

    def get_result(self, workflow_id: str) -> Optional[FixWorkflowResult]:
        return self._results.get(workflow_id)

    def list_results(self) -> List[Dict[str, Any]]:
        return [
            {
                "workflow_id": r.workflow_id,
                "total_fixes": r.total_fixes,
                "successful_fixes": r.successful_fixes,
                "failed_fixes": r.failed_fixes,
                "summary": r.summary,
                "created_at": r.created_at.isoformat(),
            }
            for r in self._results.values()
        ]

    def apply_fix(self, workflow_id: str, fix_id: str, original_code: str) -> Optional[str]:
        result = self._results.get(workflow_id)
        if not result:
            return None

        for fix in result.fixes:
            if fix.id == fix_id and fix.status == FixStatus.COMPLETED:
                if fix.fixed_code and fix.original_code in original_code:
                    fix.status = FixStatus.APPLIED
                    return original_code.replace(fix.original_code, fix.fixed_code, 1)
        return None


auto_fix_workflow = AutoFixWorkflow()
