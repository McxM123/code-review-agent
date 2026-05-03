from typing import Dict, List, Any, Optional
from agents.base_agent import BaseAgent, AgentConfig, AgentTask
import json
import re


SYSTEM_PROMPT_REVIEWER = """You are an expert Code Review Agent specializing in code quality, best practices, and style consistency.

Your responsibilities:
1. Check code against team coding standards
2. Identify code smells and anti-patterns
3. Evaluate code maintainability
4. Check proper error handling
5. Verify test coverage considerations
6. Identify missing documentation
7. Check for proper naming conventions

For each issue found, provide:
- Issue type (style/best_practice/code_quality/documentation)
- Severity (Critical/High/Medium/Low/Info)
- Location (file, line number)
- Description of the issue
- Suggestion for improvement

Be constructive and focus on issues that impact maintainability."""


class ReviewerAgent(BaseAgent):
    def __init__(self, config: Optional[AgentConfig] = None):
        default_config = AgentConfig(
            name="ReviewerAgent",
            model="claude-3-5-sonnet-20241022",
            max_tokens=4096,
            temperature=0.2
        )
        super().__init__(config or default_config)
        self._style_rules = self._load_style_rules()

    def _load_style_rules(self) -> Dict[str, Any]:
        return {
            "naming_convention": {
                "python": {
                    "function": r"^[a-z_][a-z0-9_]*$",
                    "class": r"^[A-Z][a-zA-Z0-9]*$",
                    "constant": r"^[A-Z][A-Z0-9_]*$",
                    "variable": r"^[a-z_][a-z0-9_]*$"
                },
                "javascript": {
                    "function": r"^[a-z][a-zA-Z0-9]*$",
                    "class": r"^[A-Z][a-zA-Z0-9]*$",
                    "constant": r"^[A-Z_][A-Z0-9_]*$",
                    "variable": r"^[a-z][a-zA-Z0-9]*$"
                }
            },
            "code_smells": [
                r"long\s+method",
                r"large\s+class",
                r"duplicate\s+code",
                r"dead\s+code",
                r"magic\s+number"
            ],
            "error_handling": {
                "patterns": [
                    r"except\s*:\s*\n\s*pass",
                    r"except\s+.*?:\s*\n\s*#\s*TODO",
                    r"try:\s*\n\s*except:\s*\n\s*pass"
                ],
                "severity": "HIGH"
            },
            "documentation": {
                "missing_docstring": r"def\s+\w+\([^)]*\):\s*\n(?!\s*[\"\"\"\'\'\'])",
                "missing_comments_complex": r"#\s*(?:TODO|FIXME|HACK|XXX)"
            }
        }

    async def _execute(self, task: AgentTask) -> Dict[str, Any]:
        code = task.input_data.get("code", "")
        language = task.input_data.get("language", "unknown")
        file_path = task.input_data.get("file_path", "unknown")
        rules = task.input_data.get("rules", {})

        findings = []

        pattern_findings = self._scan_patterns(code, language, file_path)
        findings.extend(pattern_findings)

        llm_findings = await self._scan_with_llm(code, language, file_path, rules)
        findings.extend(llm_findings)

        self._findings = findings

        return {
            "total_issues": len(findings),
            "critical_count": len([f for f in findings if f.get("severity") == "CRITICAL"]),
            "high_count": len([f for f in findings if f.get("severity") == "HIGH"]),
            "medium_count": len([f for f in findings if f.get("severity") == "MEDIUM"]),
            "low_count": len([f for f in findings if f.get("severity") == "LOW"]),
            "info_count": len([f for f in findings if f.get("severity") == "INFO"]),
            "findings": findings,
            "maintainability_score": self._calculate_maintainability_score(findings),
            "scan_summary": self._generate_summary(findings)
        }

    def _scan_patterns(self, code: str, language: str, file_path: str) -> List[Dict[str, Any]]:
        findings = []
        lines = code.split("\n")

        naming_rules = self._style_rules.get("naming_convention", {}).get(language, {})

        for i, line in enumerate(lines, 1):
            func_match = re.search(r'(?:def|function)\s+([a-zA-Z_][a-zA-Z0-9_]*)', line)
            if func_match and naming_rules.get("function"):
                func_name = func_match.group(1)
                if not re.match(naming_rules.get("function", ""), func_name):
                    findings.append({
                        "issue_type": "style",
                        "severity": "LOW",
                        "title": "Function naming convention violation",
                        "description": f"Function '{func_name}' does not follow naming convention",
                        "file_path": file_path,
                        "line_number": i,
                        "code_snippet": line.strip(),
                        "suggestion": f"Rename to follow {language} conventions",
                        "rule_id": "STYLE_NAMING_001"
                    })

            class_match = re.search(r'(?:class\s+([A-Z][a-zA-Z0-9]*))', line)
            if class_match and naming_rules.get("class"):
                class_name = class_match.group(1)
                if not re.match(naming_rules.get("class", ""), class_name):
                    findings.append({
                        "issue_type": "style",
                        "severity": "LOW",
                        "title": "Class naming convention violation",
                        "description": f"Class '{class_name}' does not follow naming convention",
                        "file_path": file_path,
                        "line_number": i,
                        "code_snippet": line.strip(),
                        "suggestion": f"Rename to follow {language} conventions",
                        "rule_id": "STYLE_NAMING_002"
                    })

            for error_pattern in self._style_rules.get("error_handling", {}).get("patterns", []):
                if re.search(error_pattern, "\n".join(lines[max(0, i-1):min(len(lines), i+2)])):
                    findings.append({
                        "issue_type": "code_quality",
                        "severity": self._style_rules.get("error_handling", {}).get("severity", "HIGH"),
                        "title": "Poor error handling",
                        "description": "Empty except block or bare except found",
                        "file_path": file_path,
                        "line_number": i,
                        "code_snippet": line.strip(),
                        "suggestion": "Add proper error handling or logging",
                        "rule_id": "QUALITY_ERROR_001"
                    })

        return findings

    async def _scan_with_llm(self, code: str, language: str, file_path: str, rules: Dict[str, Any]) -> List[Dict[str, Any]]:
        prompt = f"""Perform a detailed code quality review of the following code:

Language: {language}
File: {file_path}

Code:
```{language}
{code}
```

Analyze for:
1. Code smells (long methods, large classes, duplicate code)
2. Best practices violations
3. Error handling issues
4. Missing documentation
5. Naming convention violations
6. Maintainability concerns
7. Test coverage recommendations
8. Code style inconsistencies

Return findings in JSON format:
{{
    "findings": [
{{
    "title": "Issue title",
    "issue_type": "style|best_practice|code_quality|documentation",
    "severity": "CRITICAL|HIGH|MEDIUM|LOW|INFO",
    "description": "Detailed description",
    "line_estimate": "Approximate line number or 'N/A'",
    "suggestion": "Specific improvement suggestion"
}}
    ]
}}"""

        try:
            response = await self.call_llm_with_json(prompt, SYSTEM_PROMPT_REVIEWER)
            findings = response.get("findings", [])

            for finding in findings:
                finding["file_path"] = file_path
                finding["rule_id"] = f"REVIEW_LLM_{len(findings)}"

            return findings
        except Exception as e:
            return []

    def _calculate_maintainability_score(self, findings: List[Dict[str, Any]]) -> float:
        if not findings:
            return 100.0

        severity_penalty = {
            "CRITICAL": 20,
            "HIGH": 10,
            "MEDIUM": 5,
            "LOW": 2,
            "INFO": 1
        }

        total_penalty = sum(severity_penalty.get(f.get("severity", ""), 5) for f in findings)
        score = max(0.0, 100.0 - total_penalty)

        return round(score, 1)

    def _generate_summary(self, findings: List[Dict[str, Any]]) -> str:
        if not findings:
            return "No code quality issues detected."

        by_type = {}
        for f in findings:
            issue_type = f.get("issue_type", "unknown")
            by_type[issue_type] = by_type.get(issue_type, 0) + 1

        type_summary = ", ".join([f"{count} {itype}" for itype, count in by_type.items()])
        return f"Code review complete. Found {len(findings)} issues: {type_summary}"
