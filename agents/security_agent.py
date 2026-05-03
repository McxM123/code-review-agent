from typing import Dict, List, Any, Optional
from agents.base_agent import BaseAgent, AgentConfig, AgentTask
import json
import re


SYSTEM_PROMPT_SECURITY = """You are an expert Security Analysis Agent specializing in identifying security vulnerabilities in code.

Your responsibilities:
1. Detect SQL injection vulnerabilities
2. Identify XSS (Cross-Site Scripting) vulnerabilities
3. Find CSRF (Cross-Site Request Forgery) issues
4. Identify sensitive data exposure risks
5. Check authentication/authorization flaws
6. Detect command injection vulnerabilities

For each vulnerability found, provide:
- Vulnerability type (OWASP Top 10 category)
- Severity (Critical/High/Medium/Low)
- Location (file, line number)
- Description of the issue
- Exploitation scenario
- Remediation suggestion

Be thorough and prioritize by severity."""


class SecurityAgent(BaseAgent):
    def __init__(self, config: Optional[AgentConfig] = None):
        default_config = AgentConfig(
            name="SecurityAgent",
            model="claude-3-5-sonnet-20241022",
            max_tokens=4096,
            temperature=0.1
        )
        super().__init__(config or default_config)
        self._pattern_rules = self._load_security_patterns()

    def _load_security_patterns(self) -> Dict[str, Any]:
        return {
            "sql_injection": {
                "patterns": [
                    r"execute\s*\(\s*[\"'].*?%s",
                    r"\.execute\s*\(\s*f[\"']",
                    r"cursor\.execute\s*\([^)]*\+",
                    r"SELECT.*?FROM.*?WHERE.*?\+",
                    r"INSERT INTO.*?VALUES.*?\+",
                ],
                "severity": "CRITICAL",
                "owasp_category": "A03:2021 - Injection"
            },
            "xss": {
                "patterns": [
                    r"innerHTML\s*=",
                    r"outerHTML\s*=",
                    r"document\.write\s*\(",
                    r"\.html\s*\(",
                    r"dangerouslySetInnerHTML",
                    r"v-html\s*=",
                ],
                "severity": "HIGH",
                "owasp_category": "A03:2021 - Injection"
            },
            "path_traversal": {
                "patterns": [
                    r"open\s*\([^)]*\%s",
                    r"readFile\s*\([^)]*\%s",
                    r"\.join\s*\([^)]*request\.path",
                    r"path\.join\s*\([^)]*user_input",
                ],
                "severity": "HIGH",
                "owasp_category": "A01:2021 - Broken Access Control"
            },
            "hardcoded_secret": {
                "patterns": [
                    r"password\s*=\s*[\"'][^'\"]{8,}[\"']",
                    r"api_key\s*=\s*[\"'][^'\"]{8,}[\"']",
                    r"secret\s*=\s*[\"'][^'\"]{8,}[\"']",
                    r"Bearer\s+[a-zA-Z0-9\-_]+\.",
                    r"-----BEGIN\s+(RSA\s+)?PRIVATE\s+KEY-----",
                ],
                "severity": "CRITICAL",
                "owasp_category": "A02:2021 - Cryptographic Failures"
            },
            "weak_crypto": {
                "patterns": [
                    r"hashlib\.md5\s*\(",
                    r"hashlib\.sha1\s*\(",
                    r"Crypto\.Cipher\.DES\s*\(",
                    r"DES\.new\s*\(",
                    r"ssl\.SSLContext\s*\(\s*ssl\.PROTOCOL_SSLv23",
                ],
                "severity": "HIGH",
                "owasp_category": "A02:2021 - Cryptographic Failures"
            },
            "command_injection": {
                "patterns": [
                    r"os\.system\s*\(",
                    r"os\.popen\s*\(",
                    r"subprocess\.\w+\s*\([^)]*shell\s*=\s*True",
                    r"eval\s*\(",
                    r"exec\s*\(",
                ],
                "severity": "CRITICAL",
                "owasp_category": "A03:2021 - Injection"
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
            "total_vulnerabilities": len(findings),
            "critical_count": len([f for f in findings if f.get("severity") == "CRITICAL"]),
            "high_count": len([f for f in findings if f.get("severity") == "HIGH"]),
            "medium_count": len([f for f in findings if f.get("severity") == "MEDIUM"]),
            "low_count": len([f for f in findings if f.get("severity") == "LOW"]),
            "findings": findings,
            "scan_summary": self._generate_summary(findings)
        }

    def _scan_patterns(self, code: str, file_path: str) -> List[Dict[str, Any]]:
        findings = []
        lines = code.split("\n")

        for rule_name, rule in self._pattern_rules.items():
            for i, line in enumerate(lines, 1):
                for pattern in rule.get("patterns", []):
                    if re.search(pattern, line, re.IGNORECASE):
                        findings.append({
                            "issue_type": "security",
                            "severity": rule.get("severity", "MEDIUM"),
                            "title": f"Potential {rule_name.replace('_', ' ').title()} vulnerability",
                            "description": f"Pattern detected: {pattern}",
                            "file_path": file_path,
                            "line_number": i,
                            "code_snippet": line.strip(),
                            "suggestion": f"Review this code for {rule_name} vulnerability",
                            "rule_id": f"SEC_{rule_name.upper()}_001",
                            "owasp_category": rule.get("owasp_category", "Unknown"),
                            "confidence": 0.8
                        })

        return findings

    async def _scan_with_llm(self, code: str, language: str, file_path: str) -> List[Dict[str, Any]]:
        prompt = f"""Perform a detailed security analysis of the following code:

Language: {language}
File: {file_path}

Code:
```{language}
{code}
```

Analyze for:
1. SQL Injection
2. XSS (Cross-Site Scripting)
3. CSRF (Cross-Site Request Forgery)
4. Path Traversal
5. Hardcoded Secrets
6. Weak Cryptography
7. Command Injection
8. Authentication/Authorization issues

Return findings in JSON format:
{{
    "findings": [
{{
    "title": "Issue title",
    "severity": "CRITICAL|HIGH|MEDIUM|LOW",
    "description": "Detailed description",
    "line_estimate": "Approximate line number or 'N/A'",
    "suggestion": "How to fix",
    "cwe_id": "CWE-XXX if applicable"
}}
    ]
}}"""

        try:
            response = await self.call_llm_with_json(prompt, SYSTEM_PROMPT_SECURITY)
            findings = response.get("findings", [])

            for finding in findings:
                finding["issue_type"] = "security"
                finding["file_path"] = file_path
                finding["rule_id"] = f"SEC_LLM_{finding.get('cwe_id', 'CUSTOM')}"

            return findings
        except Exception as e:
            return []

    def _generate_summary(self, findings: List[Dict[str, Any]]) -> str:
        if not findings:
            return "No security vulnerabilities detected."

        summary_parts = []
        severity_counts = {}
        for f in findings:
            severity = f.get("severity", "UNKNOWN")
            severity_counts[severity] = severity_counts.get(severity, 0) + 1

        for severity in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
            count = severity_counts.get(severity, 0)
            if count > 0:
                summary_parts.append(f"{count} {severity}")

        return f"Security scan complete. Found: {', '.join(summary_parts)}"
