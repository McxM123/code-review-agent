import pytest
from core.diff_analyzer import DiffParser, DiffHunk, FileDiff, DiffAnalysisResult
from core.exceptions import DiffAnalysisError


class TestDiffParser:
    def test_parse_valid_diff(self, sample_diff):
        parser = DiffParser()
        result = parser.parse(sample_diff)

        assert isinstance(result, DiffAnalysisResult)
        assert result.files_changed == 2
        assert result.total_additions > 0

    def test_parse_empty_diff_raises(self):
        parser = DiffParser()
        with pytest.raises(DiffAnalysisError):
            parser.parse("")

    def test_parse_none_diff_raises(self):
        parser = DiffParser()
        with pytest.raises(DiffAnalysisError):
            parser.parse(None)

    def test_detects_python_file(self):
        parser = DiffParser()
        assert parser._detect_language("main.py") == "python"

    def test_detects_javascript_file(self):
        parser = DiffParser()
        assert parser._detect_language("app.js") == "javascript"

    def test_detects_typescript_file(self):
        parser = DiffParser()
        assert parser._detect_language("index.ts") == "typescript"

    def test_detects_java_file(self):
        parser = DiffParser()
        assert parser._detect_language("Main.java") == "java"

    def test_detects_go_file(self):
        parser = DiffParser()
        assert parser._detect_language("main.go") == "go"

    def test_detects_rust_file(self):
        parser = DiffParser()
        assert parser._detect_language("lib.rs") == "rust"

    def test_unknown_extension_returns_empty(self):
        parser = DiffParser()
        assert parser._detect_language("file.xyz") == ""

    def test_file_diff_change_type_new_file(self, sample_diff):
        parser = DiffParser()
        result = parser.parse(sample_diff)
        new_files = [f for f in result.file_diffs if f.change_type == "added"]
        assert len(new_files) >= 1
        assert any("utils.py" in f.file_path for f in new_files)

    def test_file_diff_added_code_property(self, sample_diff):
        parser = DiffParser()
        result = parser.parse(sample_diff)
        for fd in result.file_diffs:
            assert isinstance(fd.added_code, str)

    def test_file_diff_context_code_property(self, sample_diff):
        parser = DiffParser()
        result = parser.parse(sample_diff)
        for fd in result.file_diffs:
            assert isinstance(fd.context_code, str)

    def test_languages_detected(self, sample_diff):
        parser = DiffParser()
        result = parser.parse(sample_diff)
        assert "python" in result.languages_detected

    def test_get_reviewable_code(self, sample_diff):
        parser = DiffParser()
        result = parser.parse(sample_diff)
        files_with_hunks = [fd for fd in result.file_diffs if fd.hunks]
        assert len(files_with_hunks) > 0
        for fd in files_with_hunks:
            reviewable = parser.get_reviewable_code(fd)
            assert isinstance(reviewable, str)
            assert len(reviewable) > 0

    def test_single_file_diff(self):
        single_diff = """diff --git a/test.py b/test.py
--- a/test.py
+++ b/test.py
@@ -1,3 +1,5 @@
 def hello():
     print("hello")
+    print("world")
+    return True
+    return 0
"""
        parser = DiffParser()
        result = parser.parse(single_diff)
        assert result.files_changed == 1
        assert result.total_additions == 3
