import re
import yaml
import os
import logging
from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass, field

from core.exceptions import RuleEngineError, RuleNotFoundError

logger = logging.getLogger(__name__)


@dataclass
class RuleDefinition:
    id: str
    name: str
    description: str
    severity: str
    category: str
    patterns: List[str] = field(default_factory=list)
    languages: List[str] = field(default_factory=list)
    message: str = ""
    suggestion: str = ""
    enabled: bool = True
    confidence: float = 0.8
    owasp_category: str = ""
    cwe_id: str = ""


@dataclass
class RuleMatch:
    rule_id: str
    rule_name: str
    severity: str
    category: str
    message: str
    suggestion: str
    file_path: str
    line_number: int
    code_snippet: str
    confidence: float
    owasp_category: str = ""
    cwe_id: str = ""


class RuleEngine:
    def __init__(self, rules_dir: Optional[str] = None):
        self._rules: Dict[str, RuleDefinition] = {}
        self._rules_by_category: Dict[str, List[RuleDefinition]] = {}
        self._enabled_categories: Optional[Set[str]] = None

        if rules_dir and os.path.isdir(rules_dir):
            self._load_rules_from_dir(rules_dir)
        else:
            self._load_default_rules()

    def _load_default_rules(self) -> None:
        security_rules = [
            RuleDefinition(
                id="SEC_SQL_INJECTION_001",
                name="SQL Injection",
                description="Potential SQL injection vulnerability detected",
                severity="CRITICAL",
                category="security",
                patterns=[
                    r"execute\s*\(\s*[\"'].*?%s",
                    r"\.execute\s*\(\s*f[\"']",
                    r"cursor\.execute\s*\([^)]*\+",
                    r"SELECT.*?FROM.*?WHERE.*?\+",
                    r"INSERT INTO.*?VALUES.*?\+",
                ],
                message="SQL query uses string concatenation or formatting, which may lead to SQL injection",
                suggestion="Use parameterized queries or an ORM to prevent SQL injection",
                owasp_category="A03:2021 - Injection",
                cwe_id="CWE-89",
            ),
            RuleDefinition(
                id="SEC_XSS_001",
                name="Cross-Site Scripting (XSS)",
                description="Potential XSS vulnerability detected",
                severity="HIGH",
                category="security",
                patterns=[
                    r"innerHTML\s*=",
                    r"outerHTML\s*=",
                    r"document\.write\s*\(",
                    r"\.html\s*\(",
                    r"dangerouslySetInnerHTML",
                    r"v-html\s*=",
                ],
                message="Unsanitized user input may be rendered as HTML",
                suggestion="Sanitize user input before rendering, or use textContent instead of innerHTML",
                owasp_category="A03:2021 - Injection",
                cwe_id="CWE-79",
            ),
            RuleDefinition(
                id="SEC_COMMAND_INJECTION_001",
                name="Command Injection",
                description="Potential command injection vulnerability detected",
                severity="CRITICAL",
                category="security",
                patterns=[
                    r"os\.system\s*\(",
                    r"os\.popen\s*\(",
                    r"subprocess\.\w+\s*\([^)]*shell\s*=\s*True",
                    r"eval\s*\(",
                    r"exec\s*\(",
                ],
                message="User input may be passed to a system command or eval",
                suggestion="Use subprocess with shell=False and pass arguments as a list; avoid eval/exec",
                owasp_category="A03:2021 - Injection",
                cwe_id="CWE-78",
            ),
            RuleDefinition(
                id="SEC_HARDCODED_SECRET_001",
                name="Hardcoded Secrets",
                description="Hardcoded credentials or API keys detected",
                severity="CRITICAL",
                category="security",
                patterns=[
                    r"password\s*=\s*[\"'][^'\"]{8,}[\"']",
                    r"api_key\s*=\s*[\"'][^'\"]{8,}[\"']",
                    r"secret\s*=\s*[\"'][^'\"]{8,}[\"']",
                    r"Bearer\s+[a-zA-Z0-9\-_]+\.",
                    r"-----BEGIN\s+(RSA\s+)?PRIVATE\s+KEY-----",
                ],
                message="Hardcoded credentials detected in source code",
                suggestion="Use environment variables or a secrets manager for sensitive values",
                owasp_category="A02:2021 - Cryptographic Failures",
                cwe_id="CWE-798",
            ),
            RuleDefinition(
                id="SEC_WEAK_CRYPTO_001",
                name="Weak Cryptography",
                description="Use of weak cryptographic algorithms detected",
                severity="HIGH",
                category="security",
                patterns=[
                    r"hashlib\.md5\s*\(",
                    r"hashlib\.sha1\s*\(",
                    r"Crypto\.Cipher\.DES\s*\(",
                    r"DES\.new\s*\(",
                ],
                message="Weak cryptographic algorithm detected",
                suggestion="Use SHA-256 or stronger for hashing; use AES-256 for encryption",
                owasp_category="A02:2021 - Cryptographic Failures",
                cwe_id="CWE-327",
            ),
            RuleDefinition(
                id="SEC_PATH_TRAVERSAL_001",
                name="Path Traversal",
                description="Potential path traversal vulnerability detected",
                severity="HIGH",
                category="security",
                patterns=[
                    r"open\s*\([^)]*\%s",
                    r"readFile\s*\([^)]*\%s",
                    r"\.join\s*\([^)]*request\.path",
                ],
                message="File path constructed from user input may allow path traversal",
                suggestion="Validate and sanitize file paths; use os.path.realpath and check prefix",
                owasp_category="A01:2021 - Broken Access Control",
                cwe_id="CWE-22",
            ),
        ]

        performance_rules = [
            RuleDefinition(
                id="PERF_NESTED_LOOP_001",
                name="Nested Loops",
                description="Nested loop pattern detected, which may cause O(n^2) or worse",
                severity="MEDIUM",
                category="performance",
                patterns=[
                    r"for\s+\w+\s+in\s+.*?:\s*\n.*?for\s+\w+\s+in\s+",
                ],
                languages=["python", "javascript", "typescript", "java", "go", "rust", "cpp", "c"],
                message="Nested loops detected, which may lead to quadratic time complexity",
                suggestion="Consider using hash maps, sets, or more efficient data structures",
                confidence=0.7,
            ),
            RuleDefinition(
                id="PERF_SYNC_IN_ASYNC_001",
                name="Blocking Call in Async Context",
                description="Synchronous blocking call detected in async function",
                severity="HIGH",
                category="performance",
                patterns=[
                    r"async\s+def\s+\w+\([^)]*\):\s*\n(?!\s*#)(?!\s*\"\"\")(?!.*?(?:await|async\s+for)).*?(?:requests\.|urllib|open\()",
                ],
                languages=["python"],
                message="Blocking I/O call in async function blocks the event loop",
                suggestion="Use async I/O libraries (e.g., httpx, aiofiles) instead of synchronous equivalents",
                confidence=0.7,
            ),
            RuleDefinition(
                id="PERF_STRING_CONCAT_001",
                name="String Concatenation in Loop",
                description="String concatenation in a loop is inefficient",
                severity="MEDIUM",
                category="performance",
                patterns=[
                    r"for\s+.*?:\s*\n\s*\w+\s*\+=\s*[\"']",
                ],
                languages=["python", "javascript"],
                message="Repeated string concatenation creates new string objects each iteration",
                suggestion="Use a list and join(), or use io.StringIO for building strings",
                confidence=0.8,
            ),
        ]

        quality_rules = [
            RuleDefinition(
                id="QUALITY_EMPTY_EXCEPT_001",
                name="Empty Exception Handler",
                description="Empty except/catch block silently swallows errors",
                severity="HIGH",
                category="code_quality",
                patterns=[
                    r"except\s*:\s*\n\s*pass",
                    r"except\s+.*?:\s*\n\s*pass",
                    r"try:\s*\n\s*except:\s*\n\s*pass",
                ],
                languages=["python"],
                message="Empty except block silently ignores errors, making debugging difficult",
                suggestion="Log the exception or handle it properly; at minimum use 'except Exception'",
            ),
            RuleDefinition(
                id="QUALITY_MAGIC_NUMBER_001",
                name="Magic Number",
                description="Unexplained numeric literal in code",
                severity="LOW",
                category="code_quality",
                patterns=[
                    r"(?<!\w)(?<!\.)(?:[2-9]\d{2,}|[1-9]\d{3,})(?!\w)(?!\.)",
                ],
                message="Numeric literal without a named constant or comment explaining its meaning",
                suggestion="Extract magic numbers into named constants with descriptive names",
                confidence=0.4,
            ),
        ]

        all_rules = security_rules + performance_rules + quality_rules
        for rule in all_rules:
            self._rules[rule.id] = rule
            self._rules_by_category.setdefault(rule.category, []).append(rule)

        logger.info(f"Loaded {len(all_rules)} default rules")

    def _load_rules_from_dir(self, rules_dir: str) -> None:
        for filename in os.listdir(rules_dir):
            if filename.endswith((".yaml", ".yml")):
                filepath = os.path.join(rules_dir, filename)
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        data = yaml.safe_load(f)
                    if not data or "rules" not in data:
                        continue
                    for rule_data in data["rules"]:
                        rule = RuleDefinition(**rule_data)
                        self._rules[rule.id] = rule
                        self._rules_by_category.setdefault(rule.category, []).append(rule)
                    logger.info(f"Loaded rules from {filename}")
                except Exception as e:
                    logger.error(f"Failed to load rules from {filepath}: {e}")

    def get_rule(self, rule_id: str) -> Optional[RuleDefinition]:
        return self._rules.get(rule_id)

    def get_rules(self, category: Optional[str] = None, language: Optional[str] = None) -> List[RuleDefinition]:
        rules = list(self._rules.values())

        if category:
            rules = [r for r in rules if r.category == category]
        if language:
            rules = [r for r in rules if not r.languages or language.lower() in r.languages]

        return [r for r in rules if r.enabled]

    def set_enabled_categories(self, categories: Optional[Set[str]]) -> None:
        self._enabled_categories = categories

    def scan_code(self, code: str, file_path: str = "", language: str = "") -> List[RuleMatch]:
        matches: List[RuleMatch] = []
        lines = code.split("\n")

        for rule in self._rules.values():
            if not rule.enabled:
                continue
            if self._enabled_categories and rule.category not in self._enabled_categories:
                continue
            if rule.languages and language and language.lower() not in rule.languages:
                continue

            for pattern_str in rule.patterns:
                try:
                    pattern = re.compile(pattern_str, re.IGNORECASE | re.MULTILINE)
                except re.error:
                    continue

                for i, line in enumerate(lines, 1):
                    if pattern.search(line):
                        match = RuleMatch(
                            rule_id=rule.id,
                            rule_name=rule.name,
                            severity=rule.severity,
                            category=rule.category,
                            message=rule.message,
                            suggestion=rule.suggestion,
                            file_path=file_path,
                            line_number=i,
                            code_snippet=line.strip(),
                            confidence=rule.confidence,
                            owasp_category=rule.owasp_category,
                            cwe_id=rule.cwe_id,
                        )
                        matches.append(match)

        return matches

    def add_rule(self, rule: RuleDefinition) -> None:
        self._rules[rule.id] = rule
        self._rules_by_category.setdefault(rule.category, []).append(rule)

    def remove_rule(self, rule_id: str) -> bool:
        if rule_id not in self._rules:
            return False
        rule = self._rules.pop(rule_id)
        if rule.category in self._rules_by_category:
            self._rules_by_category[rule.category] = [
                r for r in self._rules_by_category[rule.category] if r.id != rule_id
            ]
        return True

    def toggle_rule(self, rule_id: str, enabled: bool) -> None:
        if rule_id not in self._rules:
            raise RuleNotFoundError(rule_id)
        self._rules[rule_id].enabled = enabled

    def get_stats(self) -> Dict[str, Any]:
        total = len(self._rules)
        enabled = sum(1 for r in self._rules.values() if r.enabled)
        by_category = {cat: len(rules) for cat, rules in self._rules_by_category.items()}
        by_severity = {}
        for r in self._rules.values():
            by_severity[r.severity] = by_severity.get(r.severity, 0) + 1
        return {
            "total_rules": total,
            "enabled_rules": enabled,
            "disabled_rules": total - enabled,
            "by_category": by_category,
            "by_severity": by_severity,
        }
