from typing import Dict, List, Any, Optional
from agents.base_agent import BaseAgent, AgentConfig, AgentTask
import json
import re


SYSTEM_PROMPT_PERFORMANCE = """You are an expert Performance Analysis Agent specializing in identifying performance bottlenecks and optimization opportunities in code.

Your responsibilities:
1. Identify inefficient loops and algorithms
2. Detect memory leaks and resource leaks
3. Find redundant computations
4. Identify blocking/synchronous operations in async code
5. Detect N+1 query problems
6. Identify missing caching opportunities
7. Detect excessive memory allocations

For each issue found, provide:
- Issue type
- Severity (Critical/High/Medium/Low)
- Location
- Impact description
- Optimization suggestion with code example

Focus on issues with significant performance impact."""


class PerformanceAgent(BaseAgent):
    def __init__(self, config: Optional[AgentConfig] = None):
        default_config = AgentConfig(
            name="PerformanceAgent",
            model="claude-3-5-sonnet-20241022",
            max_tokens=4096,
            temperature=0.1
        )
        super().__init__(config or default_config)
        self._pattern_rules = self._load_performance_patterns()

    def _load_performance_patterns(self) -> Dict[str, Any]:
        return {
            "nested_loops": {
                "patterns": [
                    r"for\s+\w+\s+in\s+.*?:\s*\n.*?for\s+\w+\s+in\s+",
                    r"while\s+.*?:\s*\n.*?while\s+",
                ],
                "severity": "MEDIUM",
                "issue_category": "algorithmic_complexity"
            },
            "list_comprehension_in_loop": {
                "patterns": [
                    r"for\s+\w+\s+in\s+.*?:\s*\n\s*\[.*?for\s+.*?in\s+",
                ],
                "severity": "MEDIUM",
                "issue_category": "inefficient_iteration"
            },
            "repeated_file_io": {
                "patterns": [
                    r"with\s+open\([^)]+\)\s+as\s+[^:]+:\s*\n.*?(?:with\s+open|read|write)",
                ],
                "severity": "HIGH",
                "issue_category": "resource_efficiency"
            },
            "no_cache_memoization": {
                "patterns": [
                    r"def\s+\w+\([^)]*\):\s*\n(?!\s*@lru_cache)(?!\s*@cache)(?!\s*@memoize)",
                ],
                "severity": "LOW",
                "issue_category": "missing_optimization"
            },
            "sync_in_async": {
                "patterns": [
                    r"async\s+def\s+\w+\([^)]*\):\s*\n(?!\s*#)(?!\s*\"\"\")(?!.*?(?:await|async\s+for)).*?(?:requests\.|urllib|open\()",
                ],
                "severity": "HIGH",
                "issue_category": "async_blocking"
            },
            "string_concatenation_loop": {
                "patterns": [
                    r"for\s+.*?:\s*\n\s*\w+\s*\+=\s*[\"']",
                    r"while\s+.*?:\s*\n\s*\w+\s*\+=\s*[\"']",
                ],
                "severity": "MEDIUM",
                "issue_category": "string_efficiency"
            },
            "deep_copy_in_loop": {
                "patterns": [
                    r"for\s+.*?:\s*\n\s*\.copy\(\)",
                    r"for\s+.*?:\s*\n\s*copy\.deepcopy\(",
                ],
                "severity": "MEDIUM",
                "issue_category": "memory_efficiency"
            }
        }

    async def _execute(self, task: AgentTask) -> Dict[str, Any]:
        code = task.input_data.get("code", "")
        language = task.input_data.get("language", "unknown")
        file_path = task.input_data.get("file_path", "unknown")

        findings = []

        pattern_findings = self._scan_patterns(code, file_path)
        findings.extend(pattern_findings)

        llm_findings = await self._scan_with_llm(code, language, file_path)
        findings.extend(llm_findings)

        self._findings = findings

        return {
            "total_issues": len(findings),
            "critical_count": len([f for f in findings if f.get("severity") == "CRITICAL"]),
            "high_count": len([f for f in findings if f.get("severity") == "HIGH"]),
            "medium_count": len([f for f in findings if f.get("severity") == "MEDIUM"]),
            "low_count": len([f for f in findings if f.get("severity") == "LOW"]),
            "findings": findings,
            "estimated_complexity": self._estimate_complexity(code),
            "scan_summary": self._generate_summary(findings)
        }

    def _scan_patterns(self, code: str, file_path: str) -> List[Dict[str, Any]]:
        findings = []
        lines = code.split("\n")

        for rule_name, rule in self._pattern_rules.items():
            for i, line in enumerate(lines, 1):
                for pattern in rule.get("patterns", []):
                    if re.search(pattern, line, re.IGNORECASE | re.MULTILINE | re.DOTALL):
                        findings.append({
                            "issue_type": "performance",
                            "severity": rule.get("severity", "MEDIUM"),
                            "title": f"Potential {rule_name.replace('_', ' ').title()} issue",
                            "description": f"Pattern detected: {pattern}",
                            "file_path": file_path,
                            "line_number": i,
                            "code_snippet": line.strip(),
                            "suggestion": f"Review this code for {rule_name} optimization",
                            "rule_id": f"PERF_{rule_name.upper()}_001",
                            "issue_category": rule.get("issue_category", "unknown"),
                            "confidence": 0.7
                        })

        return findings

    async def _scan_with_llm(self, code: str, language: str, file_path: str) -> List[Dict[str, Any]]:
        prompt = f"""Perform a detailed performance analysis of the following code:

Language: {language}
File: {file_path}

Code:
```{language}
{code}
```

Analyze for:
1. Inefficient loops and algorithms (O(n^2) or worse)
2. Memory leaks and resource leaks
3. Redundant computations
4. Blocking operations in async code
5. N+1 query problems
6. Missing caching opportunities
7. Excessive memory allocations
8. String concatenation in loops
9. Inefficient data structures

Return findings in JSON format:
{{
    "findings": [
{{
    "title": "Issue title",
    "severity": "CRITICAL|HIGH|MEDIUM|LOW",
    "description": "Detailed description of the performance issue",
    "line_estimate": "Approximate line number or 'N/A'",
    "suggestion": "Specific optimization suggestion with code example",
    "estimated_complexity": "O(1), O(n), O(n^2), etc."
}}
    ]
}}"""

        try:
            response = await self.call_llm_with_json(prompt, SYSTEM_PROMPT_PERFORMANCE)
            findings = response.get("findings", [])

            for finding in findings:
                finding["issue_type"] = "performance"
                finding["file_path"] = file_path
                finding["rule_id"] = f"PERF_LLM_{len(findings)}"

            return findings
        except Exception as e:
            return []

    def _estimate_complexity(self, code: str) -> str:
        loop_count = len(re.findall(r'\b(for|while)\b', code))
        recursion_count = len(re.findall(r'\brecursion\b|\brecursive\b', code, re.IGNORECASE))

        if recursion_count > 0:
            return "Potentially O(2^n) - recursive implementation"
        elif loop_count > 2:
            return "Potentially O(n^2) or higher"
        elif loop_count > 1:
            return "Potentially O(n^k) where k > 1"
        elif loop_count == 1:
            return "O(n)"
        else:
            return "O(1)"

    def _generate_summary(self, findings: List[Dict[str, Any]]) -> str:
        if not findings:
            return "No performance issues detected."

        summary_parts = []
        severity_counts = {}
        for f in findings:
            severity = f.get("severity", "UNKNOWN")
            severity_counts[severity] = severity_counts.get(severity, 0) + 1

        for severity in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
            count = severity_counts.get(severity, 0)
            if count > 0:
                summary_parts.append(f"{count} {severity}")

        return f"Performance scan complete. Found: {', '.join(summary_parts)}"
