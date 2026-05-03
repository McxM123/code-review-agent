from typing import Dict, List, Any, Optional
from agents.base_agent import BaseAgent, AgentConfig, AgentTask
import json


SYSTEM_PROMPT_REFACTOR = """You are an expert Refactoring Agent specializing in generating high-quality code refactoring suggestions.

Your responsibilities:
1. Generate actionable refactoring suggestions for identified issues
2. Provide complete, working code fixes
3. Explain the rationale behind refactoring decisions
4. Consider backward compatibility and breaking changes
5. Suggest appropriate tests for refactored code

For each issue requiring refactoring, provide:
- Original problematic code
- Refactored code suggestion
- Explanation of changes
- Potential risks and mitigations
- Test suggestions

Focus on producing clean, maintainable, and correct refactored code."""


class RefactorAgent(BaseAgent):
    def __init__(self, config: Optional[AgentConfig] = None):
        default_config = AgentConfig(
            name="RefactorAgent",
            model="claude-3-5-sonnet-20241022",
            max_tokens=4096,
            temperature=0.2
        )
        super().__init__(config or default_config)

    async def _execute(self, task: AgentTask) -> Dict[str, Any]:
        findings = task.input_data.get("findings", [])
        code = task.input_data.get("code", "")
        language = task.input_data.get("language", "unknown")
        file_path = task.input_data.get("file_path", "unknown")

        refactoring_suggestions = []

        for finding in findings:
            if self._is_refactorable(finding):
                suggestion = await self._generate_refactoring(finding, code, language, file_path)
                if suggestion:
                    refactoring_suggestions.append(suggestion)

        low_risk_suggestions = [s for s in refactoring_suggestions if s.get("risk_level") == "low"]
        medium_risk_suggestions = [s for s in refactoring_suggestions if s.get("risk_level") == "medium"]
        high_risk_suggestions = [s for s in refactoring_suggestions if s.get("risk_level") == "high"]

        self._findings = refactoring_suggestions

        return {
            "total_suggestions": len(refactoring_suggestions),
            "low_risk_count": len(low_risk_suggestions),
            "medium_risk_count": len(medium_risk_suggestions),
            "high_risk_count": len(high_risk_suggestions),
            "auto_fixable_count": len([s for s in refactoring_suggestions if s.get("auto_fixable", False)]),
            "suggestions": refactoring_suggestions,
            "summary": self._generate_summary(refactoring_suggestions)
        }

    def _is_refactorable(self, finding: Dict[str, Any]) -> bool:
        non_refactorable_types = ["architecture", "design_pattern"]
        severity = finding.get("severity", "")

        if severity in ["CRITICAL", "HIGH"]:
            return True

        if finding.get("issue_type") in non_refactorable_types:
            return False

        return True

    async def _generate_refactoring(self, finding: Dict[str, Any], code: str, language: str, file_path: str) -> Optional[Dict[str, Any]]:
        issue_type = finding.get("issue_type", "")
        severity = finding.get("severity", "MEDIUM")
        title = finding.get("title", "")
        description = finding.get("description", "")
        code_snippet = finding.get("code_snippet", "")

        prompt = f"""Generate a refactoring suggestion for the following code issue:

File: {file_path}
Language: {language}
Issue Type: {issue_type}
Severity: {severity}
Title: {title}
Description: {description}

Original Code:
```{language}
{code_snippet if code_snippet else 'N/A'}
```

Current Full Code Context:
```{language}
{code[:2000]}
```

Provide a refactoring suggestion in JSON format:
{{
    "issue_id": "Reference to original finding",
    "original_code": "The problematic code snippet",
    "refactored_code": "The improved code (complete and working)",
    "explanation": "Detailed explanation of the changes made",
    "risk_level": "low|medium|high",
    "auto_fixable": true/false,
    "test_suggestion": "Suggested test to verify the fix",
    "breaking_change": true/false,
    "breaking_change_description": "Description if it's a breaking change"
}}"""

        try:
            response = await self.call_llm_with_json(prompt, SYSTEM_PROMPT_REFACTOR)
            return response
        except Exception as e:
            return {
                "issue_id": finding.get("rule_id", "unknown"),
                "title": title,
                "original_code": code_snippet,
                "refactored_code": "",
                "explanation": f"Could not generate refactoring: {str(e)}",
                "risk_level": "high",
                "auto_fixable": False,
                "error": str(e)
            }

    async def generate_auto_fix(self, issue: Dict[str, Any], code: str, language: str) -> str:
        prompt = f"""Generate an automatic code fix for the following issue:

Language: {language}
Issue: {issue.get('title', 'Unknown issue')}
Description: {issue.get('description', '')}

Current Code:
```{language}
{code}
```

Provide ONLY the fixed code without explanations:
```{language}
[Your fixed code here]
```"""

        try:
            response = await self.call_llm(prompt, SYSTEM_PROMPT_REFACTOR)
            if f"```{language}" in response:
                start = response.find(f"```{language}") + len(f"```{language}")
                end = response.find("```", start)
                return response[start:end].strip()
            return response.strip()
        except Exception as e:
            return ""

    def _generate_summary(self, suggestions: List[Dict[str, Any]]) -> str:
        if not suggestions:
            return "No refactoring suggestions available."

        auto_fixable = len([s for s in suggestions if s.get("auto_fixable", False)])
        by_risk = {}
        for s in suggestions:
            risk = s.get("risk_level", "unknown")
            by_risk[risk] = by_risk.get(risk, 0) + 1

        summary_parts = [f"{len(suggestions)} suggestions generated"]
        if auto_fixable > 0:
            summary_parts.append(f"{auto_fixable} auto-fixable")
        if by_risk:
            risk_summary = ", ".join([f"{count} {risk}" for risk, count in sorted(by_risk.items())])
            summary_parts.append(f"({risk_summary})")

        return " | ".join(summary_parts)
