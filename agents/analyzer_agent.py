from typing import Dict, List, Any, Optional
from agents.base_agent import BaseAgent, AgentConfig, AgentTask, AgentTask
import json


SYSTEM_PROMPT_ANALYZER = """You are an expert Code Analysis Agent specializing in understanding code changes at a deep semantic level.

Your responsibilities:
1. Analyze code changes to understand the developer's intent
2. Assess the impact on system architecture
3. Check compatibility with existing codebase
4. Generate detailed change意图 summaries

For each code change you analyze, provide:
- Change intent summary
- Architectural impact assessment
- Compatibility notes
- File dependency analysis
- Suggested review focus areas

Be thorough and precise in your analysis."""


class AnalyzerAgent(BaseAgent):
    def __init__(self, config: Optional[AgentConfig] = None):
        default_config = AgentConfig(
            name="AnalyzerAgent",
            model="claude-3-5-sonnet-20241022",
            max_tokens=4096,
            temperature=0.3
        )
        super().__init__(config or default_config)

    async def _execute(self, task: AgentTask) -> Dict[str, Any]:
        code = task.input_data.get("code", "")
        language = task.input_data.get("language", "unknown")
        file_path = task.input_data.get("file_path", "unknown")
        context = task.input_data.get("context", {})

        prompt = self._build_analysis_prompt(code, language, file_path, context)
        response = await self.call_llm(prompt, SYSTEM_PROMPT_ANALYZER)
        analysis_result = await self.call_llm_with_json(prompt, SYSTEM_PROMPT_ANALYZER)

        self._findings = self._extract_findings_from_analysis(analysis_result)

        return {
            "intent_summary": analysis_result.get("intent_summary", ""),
            "architectural_impact": analysis_result.get("architectural_impact", ""),
            "compatibility_notes": analysis_result.get("compatibility_notes", ""),
            "dependencies": analysis_result.get("dependencies", []),
            "review_focus_areas": analysis_result.get("review_focus_areas", []),
            "risk_level": analysis_result.get("risk_level", "medium")
        }

    def _build_analysis_prompt(self, code: str, language: str, file_path: str, context: Dict[str, Any]) -> str:
        return f"""Analyze the following code change:

Language: {language}
File: {file_path}

Code:
```{language}
{code}
```

Context:
{json.dumps(context, indent=2)}

Provide a detailed analysis in JSON format with the following structure:
{{
    "intent_summary": "What is the developer trying to achieve with this change?",
    "architectural_impact": "How does this change affect the system architecture?",
    "compatibility_notes": "Any compatibility concerns with existing code?",
    "dependencies": ["List of file/module dependencies identified"],
    "review_focus_areas": ["Priority areas that reviewers should focus on"],
    "risk_level": "low/medium/high/critical",
    "breaking_changes": ["List of any breaking changes if applicable"]
}}"""

    def _extract_findings_from_analysis(self, analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
        findings = []
        risk_level = analysis.get("risk_level", "medium")

        risk_mapping = {
            "low": "INFO",
            "medium": "MEDIUM",
            "high": "HIGH",
            "critical": "CRITICAL"
        }

        findings.append({
            "issue_type": "best_practice",
            "severity": risk_mapping.get(risk_level, "MEDIUM"),
            "title": f"Code Change Analysis: {analysis.get('intent_summary', 'No summary')[:100]}",
            "description": analysis.get("intent_summary", ""),
            "suggestion": f"Review Focus: {', '.join(analysis.get('review_focus_areas', []))}",
            "rule_id": "ANALYZER_001"
        })

        return findings
