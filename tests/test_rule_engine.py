import pytest
from core.rule_engine import RuleEngine, RuleDefinition, RuleMatch
from core.exceptions import RuleNotFoundError


class TestRuleEngine:
    def test_default_rules_loaded(self):
        engine = RuleEngine()
        stats = engine.get_stats()
        assert stats["total_rules"] > 0
        assert stats["enabled_rules"] > 0

    def test_default_rules_have_categories(self):
        engine = RuleEngine()
        stats = engine.get_stats()
        assert "security" in stats["by_category"]
        assert "performance" in stats["by_category"]
        assert "code_quality" in stats["by_category"]

    def test_scan_detects_sql_injection(self, sample_security_code):
        engine = RuleEngine()
        matches = engine.scan_code(sample_security_code, "test.py", "python")
        rule_ids = [m.rule_id for m in matches]
        assert "SEC_SQL_INJECTION_001" in rule_ids

    def test_scan_detects_xss(self, sample_security_code):
        engine = RuleEngine()
        matches = engine.scan_code(sample_security_code, "test.js", "javascript")
        rule_ids = [m.rule_id for m in matches]
        assert "SEC_XSS_001" in rule_ids

    def test_scan_detects_command_injection(self, sample_security_code):
        engine = RuleEngine()
        matches = engine.scan_code(sample_security_code, "test.py", "python")
        rule_ids = [m.rule_id for m in matches]
        assert "SEC_COMMAND_INJECTION_001" in rule_ids

    def test_scan_detects_hardcoded_secrets(self, sample_security_code):
        engine = RuleEngine()
        matches = engine.scan_code(sample_security_code, "test.py", "python")
        rule_ids = [m.rule_id for m in matches]
        assert "SEC_HARDCODED_SECRET_001" in rule_ids

    def test_scan_clean_code_has_no_security_issues(self, sample_clean_code):
        engine = RuleEngine()
        security_matches = [
            m for m in engine.scan_code(sample_clean_code, "test.py", "python")
            if m.category == "security"
        ]
        assert len(security_matches) == 0

    def test_scan_code_quality_magic_number(self):
        engine = RuleEngine()
        code_with_magic_number = "timeout = 3000\nbuffer_size = 10000"
        matches = engine.scan_code(code_with_magic_number, "test.py", "python")
        quality_matches = [m for m in matches if m.category == "code_quality"]
        assert len(quality_matches) > 0
        assert any(m.rule_id == "QUALITY_MAGIC_NUMBER_001" for m in quality_matches)

    def test_scan_quality_in_full_code(self, sample_python_code):
        engine = RuleEngine()
        matches = engine.scan_code(sample_python_code, "test.py", "python")
        all_categories = {m.category for m in matches}
        assert "security" in all_categories

    def test_filter_by_category(self):
        engine = RuleEngine()
        rules = engine.get_rules(category="security")
        assert all(r.category == "security" for r in rules)

    def test_filter_by_language(self):
        engine = RuleEngine()
        rules = engine.get_rules(language="python")
        for r in rules:
            assert not r.languages or "python" in r.languages

    def test_toggle_rule(self):
        engine = RuleEngine()
        engine.toggle_rule("SEC_SQL_INJECTION_001", False)
        rule = engine.get_rule("SEC_SQL_INJECTION_001")
        assert rule.enabled is False

    def test_toggle_nonexistent_rule(self):
        engine = RuleEngine()
        with pytest.raises(RuleNotFoundError):
            engine.toggle_rule("NONEXISTENT_RULE", True)

    def test_add_custom_rule(self):
        engine = RuleEngine()
        custom = RuleDefinition(
            id="CUSTOM_001",
            name="Custom Rule",
            description="Test custom rule",
            severity="LOW",
            category="custom",
            patterns=[r"TODO"],
            message="TODO found",
        )
        engine.add_rule(custom)
        assert engine.get_rule("CUSTOM_001") is not None

    def test_remove_rule(self):
        engine = RuleEngine()
        assert engine.remove_rule("SEC_SQL_INJECTION_001") is True
        assert engine.get_rule("SEC_SQL_INJECTION_001") is None

    def test_remove_nonexistent_rule(self):
        engine = RuleEngine()
        assert engine.remove_rule("NONEXISTENT") is False

    def test_set_enabled_categories(self):
        engine = RuleEngine()
        engine.set_enabled_categories({"security"})
        matches = engine.scan_code("password = 'test123'", "test.py", "python")
        categories = {m.category for m in matches}
        assert all(c == "security" for c in categories)
        engine.set_enabled_categories(None)

    def test_rule_match_attributes(self, sample_security_code):
        engine = RuleEngine()
        matches = engine.scan_code(sample_security_code, "test.py", "python")
        assert len(matches) > 0
        m = matches[0]
        assert isinstance(m, RuleMatch)
        assert m.rule_id
        assert m.severity in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
        assert m.line_number > 0
        assert m.code_snippet
