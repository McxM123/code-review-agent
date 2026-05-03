from typing import Dict, List, Any, Optional
import asyncio
from datetime import datetime
import json
import uuid
import logging

from agents.base_agent import BaseAgent, AgentConfig, AgentTask, AgentResult
from agents.analyzer_agent import AnalyzerAgent
from agents.security_agent import SecurityAgent
from agents.performance_agent import PerformanceAgent
from agents.reviewer_agent import ReviewerAgent
from agents.refactor_agent import RefactorAgent

logger = logging.getLogger(__name__)


SYSTEM_PROMPT_COORDINATOR = """You are the Coordinator Agent for an AI Code Review system. Your responsibilities include:

1. Orchestrating multiple specialized agents to work together
2. Aggregating findings from different agents
3. Resolving conflicts between agent recommendations
4. Prioritizing issues based on severity and impact
5. Generating comprehensive review reports

You coordinate:
- Analyzer Agent: Understands code change intent
- Security Agent: Finds security vulnerabilities
- Performance Agent: Identifies performance issues
- Reviewer Agent: Checks code quality and style
- Refactor Agent: Generates code improvement suggestions

For each review request:
1. First, analyze the code with the Analyzer Agent
2. Run Security, Performance, and Reviewer agents in parallel
3. Aggregate all findings
4. Generate refactoring suggestions for critical issues
5. Create a prioritized, actionable report

Maintain high accuracy and consistency in your coordination."""


class CoordinatorAgent:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self._agents: Dict[str, BaseAgent] = {}
        self._initialize_agents()
        logger.info("CoordinatorAgent initialized")

    def _initialize_agents(self):
        self._agents = {
            "analyzer": AnalyzerAgent(),
            "security": SecurityAgent(),
            "performance": PerformanceAgent(),
            "reviewer": ReviewerAgent(),
            "refactor": RefactorAgent()
        }

    async def coordinate_review(self, review_request: Dict[str, Any]) -> Dict[str, Any]:
        task_id = str(uuid.uuid4())
        code = review_request.get("code", "")
        language = review_request.get("language", "unknown")
        file_path = review_request.get("file_path", "unknown")
        repository_url = review_request.get("repository_url", "")
        branch = review_request.get("branch", "")
        commit_sha = review_request.get("commit_sha", "")

        logger.info(f"Starting coordinated review for task {task_id}")

        all_findings = []
        agent_results = {}

        analysis_task = AgentTask(
            task_id=f"{task_id}_analysis",
            task_type="analysis",
            input_data={
                "code": code,
                "language": language,
                "file_path": file_path,
                "context": {
                    "repository_url": repository_url,
                    "branch": branch,
                    "commit_sha": commit_sha
                }
            }
        )
        analysis_result = await self._agents["analyzer"].execute_task(analysis_task)
        agent_results["analyzer"] = analysis_result
        if analysis_result.success:
            all_findings.extend(analysis_result.findings)

        parallel_tasks = [
            ("security", self._agents["security"], {
                "code": code,
                "language": language,
                "file_path": file_path
            }),
            ("performance", self._agents["performance"], {
                "code": code,
                "language": language,
                "file_path": file_path
            }),
            ("reviewer", self._agents["reviewer"], {
                "code": code,
                "language": language,
                "file_path": file_path
            })
        ]

        task_coroutines = []
        for agent_name, agent, input_data in parallel_tasks:
            task = AgentTask(
                task_id=f"{task_id}_{agent_name}",
                task_type=agent_name,
                input_data=input_data
            )
            task_coroutines.append(self._run_agent(agent_name, agent, task))

        results = await asyncio.gather(*task_coroutines, return_exceptions=True)

        for i, (agent_name, _, _) in enumerate(parallel_tasks):
            result = results[i]
            if isinstance(result, Exception):
                logger.error(f"Agent {agent_name} failed: {result}")
                agent_results[agent_name] = AgentResult(
                    task_id=f"{task_id}_{agent_name}",
                    success=False,
                    error_message=str(result)
                )
            else:
                agent_results[agent_name] = result
                if result.success:
                    all_findings.extend(result.findings)

        refactor_findings = await self._generate_refactoring_suggestions(
            task_id, code, language, file_path, all_findings
        )
        agent_results["refactor"] = refactor_findings
        if refactor_findings.success:
            all_findings.extend(refactor_findings.findings)

        prioritized_findings = self._prioritize_findings(all_findings)

        summary = self._generate_review_summary(agent_results, prioritized_findings)

        return {
            "task_id": task_id,
            "status": "completed",
            "repository_url": repository_url,
            "branch": branch,
            "commit_sha": commit_sha,
            "language": language,
            "file_path": file_path,
            "total_findings": len(prioritized_findings),
            "findings_by_severity": self._count_by_severity(prioritized_findings),
            "findings_by_type": self._count_by_type(prioritized_findings),
            "findings": prioritized_findings,
            "agent_results": {
                name: {
                    "success": result.success,
                    "execution_time": result.execution_time_seconds,
                    "findings_count": len(result.findings)
                }
                for name, result in agent_results.items()
            },
            "summary": summary,
            "refactoring_suggestions": refactor_findings.output_data.get("suggestions", []) if refactor_findings.success else [],
            "completed_at": datetime.utcnow().isoformat()
        }

    async def _run_agent(self, name: str, agent: BaseAgent, task: AgentTask) -> AgentResult:
        logger.info(f"Running agent: {name}")
        result = await agent.execute_task(task)
        logger.info(f"Agent {name} completed with {len(result.findings)} findings")
        return result

    async def _generate_refactoring_suggestions(
        self,
        task_id: str,
        code: str,
        language: str,
        file_path: str,
        findings: List[Dict[str, Any]]
    ) -> AgentResult:
        critical_findings = [f for f in findings if f.get("severity") in ["CRITICAL", "HIGH"]]

        if not critical_findings:
            return AgentResult(
                task_id=f"{task_id}_refactor",
                success=True,
                output_data={"suggestions": []}
            )

        refactor_task = AgentTask(
            task_id=f"{task_id}_refactor",
            task_type="refactor",
            input_data={
                "findings": critical_findings[:10],
                "code": code,
                "language": language,
                "file_path": file_path
            }
        )

        return await self._agents["refactor"].execute_task(refactor_task)

    def _prioritize_findings(self, findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}

        def get_priority(finding: Dict[str, Any]) -> tuple:
            severity = finding.get("severity", "MEDIUM")
            confidence = finding.get("confidence", 0.5)
            return (severity_order.get(severity, 3), -confidence)

        sorted_findings = sorted(findings, key=get_priority)

        deduplicated = []
        seen = set()
        for f in sorted_findings:
            key = f.get("rule_id", "") + f.get("title", "") + f.get("file_path", "")
            if key not in seen:
                seen.add(key)
                deduplicated.append(f)

        return deduplicated

    def _count_by_severity(self, findings: List[Dict[str, Any]]) -> Dict[str, int]:
        counts = {}
        for f in findings:
            severity = f.get("severity", "UNKNOWN")
            counts[severity] = counts.get(severity, 0) + 1
        return counts

    def _count_by_type(self, findings: List[Dict[str, Any]]) -> Dict[str, int]:
        counts = {}
        for f in findings:
            issue_type = f.get("issue_type", "unknown")
            counts[issue_type] = counts.get(issue_type, 0) + 1
        return counts

    def _generate_review_summary(self, agent_results: Dict[str, Any], findings: List[Dict[str, Any]]) -> str:
        summary_parts = []

        analyzer_result = agent_results.get("analyzer")
        if analyzer_result and analyzer_result.success:
            intent = analyzer_result.output_data.get("intent_summary", "")
            if intent:
                summary_parts.append(f"Intent: {intent[:100]}")

        by_severity = self._count_by_severity(findings)
        severity_parts = []
        for severity in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
            count = by_severity.get(severity, 0)
            if count > 0:
                severity_parts.append(f"{count} {severity}")
        if severity_parts:
            summary_parts.append(f"Issues: {', '.join(severity_parts)}")

        if not summary_parts:
            return "Code review completed. No significant issues found."

        return " | ".join(summary_parts)

    def get_supported_agents(self) -> List[str]:
        return list(self._agents.keys())

    async def get_agent_status(self) -> Dict[str, Dict[str, Any]]:
        return {
            name: {
                "available": agent is not None,
                "name": agent.config.name if agent else None,
                "model": agent.config.model if agent else None
            }
            for name, agent in self._agents.items()
        }
