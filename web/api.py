from typing import Optional, List, Dict, Any
from datetime import datetime
import logging
import json
import uuid

from fastapi import FastAPI, HTTPException, Depends, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
import os

from database.models import (
    init_db,
    get_db,
    CodeReview,
    Finding,
    ReviewStatus,
    Severity,
    IssueType,
    PydanticFinding,
    PydanticReviewRequest,
)
from agents.coordinator import CoordinatorAgent
from git_integration.git_listener import GitListener
from git_integration.webhook_handler import WebhookHandler
from core.security import InputSanitizer, RateLimiter, SecurityHeaders, WebhookVerifier
from core.auth import (
    token_manager, user_manager, Role, User,
    PermissionChecker, TokenManager, UserManager,
)
from core.exceptions import (
    CodeReviewError, SecurityError, InputValidationError,
    AuthenticationError, AuthorizationError, WebhookSignatureError,
)
from core.logger import setup_logging, get_audit_logger
from core.rule_engine import RuleEngine
from core.diff_analyzer import DiffParser
from core.workflow import auto_fix_workflow

logger = logging.getLogger(__name__)
audit_logger = get_audit_logger()

rate_limiter = RateLimiter(max_requests=60, window_seconds=60)
rule_engine = RuleEngine()
diff_parser = DiffParser()

AUTH_EXEMPT_PATHS = {
    "/", "/health", "/docs", "/openapi.json",
    "/api/auth/login", "/api/auth/register",
}


def _get_client_id(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _extract_auth_user(request: Request):
    api_key = request.headers.get("X-API-Key")
    if api_key:
        user = user_manager.verify_api_key(api_key)
        if user:
            return user
        raise AuthenticationError("Invalid API key")

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        payload = token_manager.verify_token(token)
        if payload:
            user = user_manager.get_user(payload.user_id)
            if user and user.is_active:
                return user
        raise AuthenticationError("Invalid or expired token")

    return None


app = FastAPI(
    title="AI Code Review Agent",
    description="Multi-agent automated code review and refactoring system",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_coordinator: Optional[CoordinatorAgent] = None
_git_listener: Optional[GitListener] = None


def get_coordinator() -> CoordinatorAgent:
    global _coordinator
    if _coordinator is None:
        _coordinator = CoordinatorAgent()
    return _coordinator


def get_git_listener() -> GitListener:
    global _git_listener
    if _git_listener is None:
        coordinator = get_coordinator()
        _git_listener = GitListener(coordinator)
    return _git_listener


class ReviewRequest(BaseModel):
    code: str = Field(..., description="Code to review")
    file_path: Optional[str] = Field(None, description="File path of the code")
    language: Optional[str] = Field(None, description="Programming language")
    repository_url: Optional[str] = Field(None, description="Repository URL")
    branch: Optional[str] = Field(None, description="Branch name")
    commit_sha: Optional[str] = Field(None, description="Commit SHA")


class ReviewResponse(BaseModel):
    task_id: str
    status: str
    total_findings: int
    findings_by_severity: Dict[str, int]
    findings_by_type: Dict[str, int]
    findings: List[Dict[str, Any]]
    summary: str
    refactoring_suggestions: List[Dict[str, Any]]
    completed_at: str


class StatsResponse(BaseModel):
    total_reviews: int
    pending_reviews: int
    completed_reviews: int
    total_findings: int
    findings_by_severity: Dict[str, int]
    average_findings_per_review: float


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: str = Field(..., min_length=5, max_length=200)
    role: Optional[str] = Field("viewer")


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    api_key: Optional[str] = Field(None)


class DiffReviewRequest(BaseModel):
    diff_text: str = Field(..., description="Unified diff text")


class RuleScanRequest(BaseModel):
    code: str = Field(..., description="Code to scan")
    file_path: Optional[str] = Field(None)
    language: Optional[str] = Field(None)
    categories: Optional[List[str]] = Field(None)


class AutoFixRequest(BaseModel):
    findings: List[Dict[str, Any]] = Field(..., description="List of findings to fix")
    code: str = Field(..., description="Original code")
    language: Optional[str] = Field(None)


class ApplyFixRequest(BaseModel):
    workflow_id: str = Field(...)
    fix_id: str = Field(...)
    code: str = Field(..., description="Original code to apply fix to")


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    client_id = _get_client_id(request)

    if not rate_limiter.is_allowed(client_id):
        retry_after = rate_limiter.get_retry_after(client_id)
        return JSONResponse(
            status_code=429,
            content={"error_code": "RATE_LIMIT_EXCEEDED", "message": "Too many requests"},
            headers={"Retry-After": str(retry_after)},
        )

    response: Response = await call_next(request)

    for key, value in SecurityHeaders.get_headers().items():
        response.headers[key] = value

    response.headers["X-RateLimit-Limit"] = str(rate_limiter.max_requests)
    response.headers["X-RateLimit-Remaining"] = str(rate_limiter.get_remaining(client_id))

    return response


@app.exception_handler(CodeReviewError)
async def code_review_error_handler(request: Request, exc: CodeReviewError):
    status_map = {
        "INPUT_VALIDATION_ERROR": 400,
        "AUTHENTICATION_ERROR": 401,
        "AUTHORIZATION_ERROR": 403,
        "WEBHOOK_SIGNATURE_ERROR": 403,
        "RULE_NOT_FOUND_ERROR": 404,
    }
    status_code = status_map.get(exc.code, 500)
    logger.warning(f"[{exc.code}] {exc.message} | path={request.url.path}")
    return JSONResponse(status_code=status_code, content=exc.to_dict())


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception on {request.url.path}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error_code": "INTERNAL_ERROR", "message": "An internal error occurred"},
    )


@app.on_event("startup")
async def startup_event():
    init_db()
    logger.info("Database initialized")

    if not user_manager.get_user_by_username("admin"):
        admin = user_manager.create_user("admin", "admin@localhost", Role.ADMIN)
        api_key = user_manager.generate_api_key(admin.id)
        logger.info(f"Default admin user created. API key: {api_key}")

    rate_limiter_cleanup_interval = 300
    import asyncio

    async def _cleanup_rate_limiter():
        while True:
            rate_limiter.cleanup()
            await asyncio.sleep(rate_limiter_cleanup_interval)

    asyncio.create_task(_cleanup_rate_limiter())


static_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
if os.path.isdir(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/", response_class=HTMLResponse)
async def root():
    index_path = os.path.join(static_dir, "index.html")
    if os.path.isfile(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return JSONResponse(
        content={"name": "AI Code Review Agent", "version": "2.0.0", "status": "running"}
    )


@app.get("/health")
async def health_check():
    return {"status": "healthy", "version": "2.0.0"}


@app.post("/api/auth/register")
async def register(request: RegisterRequest):
    if user_manager.get_user_by_username(request.username):
        raise HTTPException(status_code=409, detail="Username already exists")

    role_map = {"admin": Role.ADMIN, "reviewer": Role.REVIEWER, "viewer": Role.VIEWER}
    role = role_map.get(request.role.lower(), Role.VIEWER)

    user = user_manager.create_user(request.username, request.email, role)
    api_key = user_manager.generate_api_key(user.id)

    audit_logger.info(f"User registered: {request.username} with role {role.value}")

    return {
        "user_id": user.id,
        "username": user.username,
        "role": user.role.value,
        "api_key": api_key,
        "message": "Store your API key securely. It cannot be retrieved again.",
    }


@app.post("/api/auth/verify")
async def verify_api_key(request: Request):
    api_key = request.headers.get("X-API-Key")
    if not api_key:
        raise AuthenticationError("API Key required")
    user = user_manager.verify_api_key(api_key)
    if not user:
        return {"valid": False}
    return {
        "valid": True,
        "user": {
            "user_id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role.value,
        },
    }


@app.post("/api/auth/login")
async def login(request: LoginRequest):
    user = user_manager.get_user_by_username(request.username)
    if not user or not user.is_active:
        raise AuthenticationError("Invalid credentials")

    if request.api_key:
        verified_user = user_manager.verify_api_key(request.api_key)
        if not verified_user or verified_user.id != user.id:
            raise AuthenticationError("Invalid API key")

    token = token_manager.create_token(user)
    user.last_login = datetime.now()

    audit_logger.info(f"User logged in: {request.username}")

    return {
        "token": token,
        "token_type": "bearer",
        "user_id": user.id,
        "username": user.username,
        "role": user.role.value,
    }


@app.get("/api/auth/me")
async def get_current_user(request: Request):
    user = _extract_auth_user(request)
    if not user:
        raise AuthenticationError("Authentication required")
    return {
        "user_id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role.value,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
        "last_login": user.last_login.isoformat() if user.last_login else None,
    }


@app.post("/api/auth/api-key")
async def regenerate_api_key(request: Request):
    user = _extract_auth_user(request)
    if not user:
        raise AuthenticationError("Authentication required")

    new_key = user_manager.generate_api_key(user.id)
    audit_logger.info(f"API key regenerated for user: {user.username}")

    return {
        "api_key": new_key,
        "message": "Previous API key has been invalidated. Store the new key securely.",
    }


@app.get("/api/auth/users")
async def list_users(request: Request):
    user = _extract_auth_user(request)
    if not user:
        raise AuthenticationError("Authentication required")
    PermissionChecker.require_permission(user, "user:manage")

    users = user_manager.list_users()
    return [
        {
            "user_id": u.id,
            "username": u.username,
            "email": u.email,
            "role": u.role.value,
            "is_active": u.is_active,
            "created_at": u.created_at.isoformat(),
        }
        for u in users
    ]


@app.post("/api/review", response_model=ReviewResponse)
async def create_review(request: ReviewRequest):
    InputSanitizer.sanitize_code(request.code)
    if request.file_path:
        InputSanitizer.sanitize_file_path(request.file_path)
    if request.language:
        InputSanitizer.sanitize_language(request.language)
    if InputSanitizer.detect_injection(request.code):
        logger.warning(f"Injection pattern detected in review request")

    coordinator = get_coordinator()

    review_request = {
        "code": request.code,
        "file_path": request.file_path or "unknown",
        "language": request.language or "unknown",
        "repository_url": request.repository_url or "",
        "branch": request.branch or "",
        "commit_sha": request.commit_sha or "",
    }

    try:
        result = await coordinator.coordinate_review(review_request)

        return ReviewResponse(
            task_id=result["task_id"],
            status=result["status"],
            total_findings=result["total_findings"],
            findings_by_severity=result["findings_by_severity"],
            findings_by_type=result["findings_by_type"],
            findings=result["findings"],
            summary=result["summary"],
            refactoring_suggestions=result.get("refactoring_suggestions", []),
            completed_at=result["completed_at"],
        )
    except CodeReviewError:
        raise
    except Exception as e:
        logger.error(f"Review failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Review processing failed")


@app.post("/api/scan")
async def scan_code(request: RuleScanRequest):
    InputSanitizer.sanitize_code(request.code)
    if request.file_path:
        InputSanitizer.sanitize_file_path(request.file_path)
    if request.language:
        InputSanitizer.sanitize_language(request.language)

    categories = set(request.categories) if request.categories else None
    if categories:
        rule_engine.set_enabled_categories(categories)

    matches = rule_engine.scan_code(
        code=request.code,
        file_path=request.file_path or "",
        language=request.language or "",
    )

    rule_engine.set_enabled_categories(None)

    return {
        "total_matches": len(matches),
        "matches": [
            {
                "rule_id": m.rule_id,
                "rule_name": m.rule_name,
                "severity": m.severity,
                "category": m.category,
                "message": m.message,
                "suggestion": m.suggestion,
                "file_path": m.file_path,
                "line_number": m.line_number,
                "code_snippet": m.code_snippet,
                "confidence": m.confidence,
                "owasp_category": m.owasp_category,
                "cwe_id": m.cwe_id,
            }
            for m in matches
        ],
    }


@app.post("/api/diff/analyze")
async def analyze_diff(request: DiffReviewRequest):
    if not request.diff_text.strip():
        raise InputValidationError(field="diff_text", reason="Diff text cannot be empty")

    result = diff_parser.parse(request.diff_text)

    return {
        "total_additions": result.total_additions,
        "total_deletions": result.total_deletions,
        "files_changed": result.files_changed,
        "languages_detected": result.languages_detected,
        "files": [
            {
                "file_path": fd.file_path,
                "change_type": fd.change_type,
                "language": fd.language,
                "additions": fd.additions,
                "deletions": fd.deletions,
                "added_code_preview": fd.added_code[:500],
            }
            for fd in result.file_diffs
        ],
    }


@app.post("/api/fix/generate")
async def generate_auto_fix(request: AutoFixRequest):
    InputSanitizer.sanitize_code(request.code)
    language = InputSanitizer.sanitize_language(request.language) if request.language else None

    coordinator = get_coordinator()
    refactor_agent = coordinator._agents.get("refactor")

    result = await auto_fix_workflow.generate_fixes(
        findings=request.findings,
        code=request.code,
        language=language or "unknown",
        refactor_agent=refactor_agent,
    )

    audit_logger.info(f"Auto-fix workflow {result.workflow_id}: {result.total_fixes} fixes generated")
    return result.to_dict()


@app.post("/api/fix/apply")
async def apply_fix(request: ApplyFixRequest):
    InputSanitizer.sanitize_code(request.code)

    result = auto_fix_workflow.apply_fix(
        workflow_id=request.workflow_id,
        fix_id=request.fix_id,
        original_code=request.code,
    )

    if result is None:
        raise HTTPException(status_code=404, detail="Fix not found or not applicable")

    return {"fixed_code": result, "status": "applied"}


@app.get("/api/fix/workflows")
async def list_fix_workflows():
    return auto_fix_workflow.list_results()


@app.get("/api/fix/workflows/{workflow_id}")
async def get_fix_workflow(workflow_id: str):
    result = auto_fix_workflow.get_result(workflow_id)
    if not result:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return result.to_dict()


@app.get("/api/rules")
async def list_rules(
    category: Optional[str] = None,
    language: Optional[str] = None,
):
    rules = rule_engine.get_rules(category=category, language=language)
    return {
        "total": len(rules),
        "rules": [
            {
                "id": r.id,
                "name": r.name,
                "description": r.description,
                "severity": r.severity,
                "category": r.category,
                "enabled": r.enabled,
                "confidence": r.confidence,
                "owasp_category": r.owasp_category,
                "cwe_id": r.cwe_id,
            }
            for r in rules
        ],
    }


@app.get("/api/rules/stats")
async def get_rule_stats():
    return rule_engine.get_stats()


@app.put("/api/rules/{rule_id}/toggle")
async def toggle_rule(rule_id: str, enabled: bool = True):
    rule_engine.toggle_rule(rule_id, enabled)
    return {"rule_id": rule_id, "enabled": enabled}


@app.get("/api/reviews", response_model=List[Dict[str, Any]])
async def list_reviews(
    skip: int = 0,
    limit: int = 10,
    status: Optional[str] = None,
):
    db = next(get_db())
    try:
        query = db.query(CodeReview)

        if status:
            query = query.filter(CodeReview.status == status)

        reviews = query.order_by(CodeReview.created_at.desc()).offset(skip).limit(limit).all()

        return [
            {
                "id": r.id,
                "repository_url": r.repository_url,
                "branch": r.branch,
                "author": r.author,
                "title": r.title,
                "status": r.status.value if r.status else None,
                "language": r.language,
                "file_count": r.file_count,
                "lines_changed": r.lines_changed,
                "findings_count": len(r.findings),
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in reviews
        ]
    finally:
        db.close()


@app.get("/api/reviews/{review_id}", response_model=Dict[str, Any])
async def get_review(review_id: int):
    db = next(get_db())
    try:
        review = db.query(CodeReview).filter(CodeReview.id == review_id).first()

        if not review:
            raise HTTPException(status_code=404, detail="Review not found")

        findings = [
            {
                "id": f.id,
                "file_path": f.file_path,
                "line_number": f.line_number,
                "issue_type": f.issue_type.value if f.issue_type else None,
                "severity": f.severity.value if f.severity else None,
                "title": f.title,
                "description": f.description,
                "code_snippet": f.code_snippet,
                "suggestion": f.suggestion,
                "rule_id": f.rule_id,
                "confidence": f.confidence,
            }
            for f in review.findings
        ]

        return {
            "id": review.id,
            "external_id": review.external_id,
            "repository_url": review.repository_url,
            "branch": review.branch,
            "commit_sha": review.commit_sha,
            "author": review.author,
            "title": review.title,
            "description": review.description,
            "status": review.status.value if review.status else None,
            "language": review.language,
            "file_count": review.file_count,
            "lines_changed": review.lines_changed,
            "summary": review.summary,
            "findings": findings,
            "created_at": review.created_at.isoformat() if review.created_at else None,
            "updated_at": review.updated_at.isoformat() if review.updated_at else None,
            "completed_at": review.completed_at.isoformat() if review.completed_at else None,
        }
    finally:
        db.close()


@app.get("/api/reviews/{review_id}/export")
async def export_review(review_id: int, format: str = "markdown"):
    db = next(get_db())
    try:
        review = db.query(CodeReview).filter(CodeReview.id == review_id).first()
        if not review:
            raise HTTPException(status_code=404, detail="Review not found")

        findings = [
            {
                "title": f.title,
                "severity": f.severity.value if f.severity else "info",
                "type": f.issue_type.value if f.issue_type else "other",
                "description": f.description,
                "file_path": f.file_path,
                "line_number": f.line_number,
                "code_snippet": f.code_snippet,
                "suggestion": f.suggestion,
            }
            for f in review.findings
        ]

        if format == "json":
            import json
            content = json.dumps({
                "review_id": review.id,
                "title": review.title,
                "status": review.status.value if review.status else None,
                "language": review.language,
                "summary": review.summary,
                "findings": findings,
                "created_at": review.created_at.isoformat() if review.created_at else None,
            }, ensure_ascii=False, indent=2)
            return {
                "content": content,
                "content_type": "application/json",
                "filename": f"review_{review_id}.json",
            }
        else:
            lines = [
                f"# 代码审查报告 #{review.id}",
                f"",
                f"**状态**: {review.status.value if review.status else 'N/A'}",
                f"**语言**: {review.language or 'N/A'}",
                f"**时间**: {review.created_at.strftime('%Y-%m-%d %H:%M') if review.created_at else 'N/A'}",
                f"",
                f"## 摘要",
                f"",
                review.summary or "无摘要",
                f"",
                f"## 发现问题 ({len(findings)})",
                f"",
            ]
            for i, f in enumerate(findings, 1):
                lines.append(f"### {i}. [{f['severity'].upper()}] {f['title']}")
                lines.append(f"")
                lines.append(f"**类型**: {f['type']} | **位置**: {f['file_path'] or 'N/A'}:{f['line_number'] or 'N/A'}")
                lines.append(f"")
                lines.append(f"{f['description']}")
                if f['code_snippet']:
                    lines.append(f"")
                    lines.append(f"```")
                    lines.append(f"{f['code_snippet']}")
                    lines.append(f"```")
                if f['suggestion']:
                    lines.append(f"")
                    lines.append(f"**建议**: {f['suggestion']}")
                lines.append(f"")

            content = "\n".join(lines)
            return {
                "content": content,
                "content_type": "text/markdown; charset=utf-8",
                "filename": f"review_{review_id}.md",
            }
    finally:
        db.close()


@app.get("/api/stats", response_model=StatsResponse)
async def get_stats():
    db = next(get_db())
    try:
        total = db.query(CodeReview).count()
        pending = db.query(CodeReview).filter(CodeReview.status == ReviewStatus.PENDING).count()
        completed = db.query(CodeReview).filter(CodeReview.status == ReviewStatus.COMPLETED).count()

        all_findings = db.query(Finding).all()
        total_findings = len(all_findings)

        severity_counts = {}
        for f in all_findings:
            severity = f.severity.value if f.severity else "UNKNOWN"
            severity_counts[severity] = severity_counts.get(severity, 0) + 1

        avg_findings = total_findings / total if total > 0 else 0.0

        return StatsResponse(
            total_reviews=total,
            pending_reviews=pending,
            completed_reviews=completed,
            total_findings=total_findings,
            findings_by_severity=severity_counts,
            average_findings_per_review=round(avg_findings, 2),
        )
    finally:
        db.close()


@app.post("/api/webhook/github")
async def github_webhook(request: Request):
    payload = await request.body()
    event_type = request.headers.get("X-GitHub-Event", "unknown")

    webhook_secret = os.getenv("GITHUB_WEBHOOK_SECRET", "")
    if webhook_secret:
        signature = request.headers.get("X-Hub-Signature-256", "")
        if not WebhookVerifier.verify_github_signature(payload, signature, webhook_secret):
            raise WebhookSignatureError(platform="github")

    payload_json = json.loads(payload)
    git_listener = get_git_listener()
    logger.info(f"Received GitHub webhook: {event_type}")

    if event_type == "pull_request":
        pr_info = git_listener.webhook_handler.extract_pull_request_info(payload_json, "github")
        action = payload_json.get("action", "")

        if action in ["opened", "synchronize", "reopened"]:
            result = await git_listener.pr_listener.process_pull_request(pr_info)
            return result

    return {"status": "ignored", "event_type": event_type}


@app.post("/api/webhook/gitlab")
async def gitlab_webhook(request: Request):
    payload = await request.body()
    payload_json = json.loads(payload)
    event_type = payload_json.get("object_kind", "unknown")

    webhook_secret = os.getenv("GITLAB_WEBHOOK_SECRET", "")
    if webhook_secret:
        token = request.headers.get("X-Gitlab-Token", "")
        if not WebhookVerifier.verify_gitlab_token(token, webhook_secret):
            raise WebhookSignatureError(platform="gitlab")

    git_listener = get_git_listener()
    logger.info(f"Received GitLab webhook: {event_type}")

    if event_type == "merge_request":
        mr_info = git_listener.webhook_handler.extract_pull_request_info(payload_json, "gitlab")
        action = mr_info.get("state", "")

        if action in ["opened", "reopened", "updated"]:
            result = await git_listener.pr_listener.process_pull_request(mr_info)
            return result

    return {"status": "ignored", "event_type": event_type}


@app.get("/api/agents/status")
async def get_agent_status():
    coordinator = get_coordinator()
    return await coordinator.get_agent_status()


@app.get("/api/listener/status")
async def get_listener_status():
    git_listener = get_git_listener()
    return await git_listener.get_status()


@app.post("/api/listener/github/repo")
async def add_github_repo(owner: str, repo: str):
    git_listener = get_git_listener()
    git_listener.add_github_repo(owner, repo)
    return {"status": "success", "message": f"Added GitHub repo: {owner}/{repo}"}


@app.post("/api/listener/gitlab/project")
async def add_gitlab_project(project_id: int):
    git_listener = get_git_listener()
    git_listener.add_gitlab_project(project_id)
    return {"status": "success", "message": f"Added GitLab project: {project_id}"}


class ModelConfigUpdate(BaseModel):
    model: Optional[str] = None
    max_tokens: Optional[int] = Field(None, ge=256, le=128000)
    temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    enabled: Optional[bool] = None


class PrimaryProviderUpdate(BaseModel):
    provider: str = Field(...)


@app.get("/api/models")
async def get_models_config():
    from core.config_manager import get_config_manager
    cfg = get_config_manager()
    return cfg.get_all_configs()


@app.put("/api/models/{provider}")
async def update_model_config(provider: str, body: ModelConfigUpdate):
    from core.config_manager import get_config_manager, SUPPORTED_PROVIDERS
    if provider not in SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unsupported provider: {provider}")
    cfg = get_config_manager()
    update_data = {k: v for k, v in body.model_dump().items() if v is not None}
    cfg.set_model_config(provider, **update_data)
    return {"status": "success", "provider": provider}


@app.get("/api/models/primary")
async def get_primary_provider():
    from core.config_manager import get_config_manager
    cfg = get_config_manager()
    return {"provider": cfg.get_primary_provider()}


@app.put("/api/models/primary")
async def set_primary_provider(body: PrimaryProviderUpdate):
    from core.config_manager import get_config_manager, SUPPORTED_PROVIDERS
    if body.provider not in SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unsupported provider: {body.provider}")
    cfg = get_config_manager()
    cfg.set_primary_provider(body.provider)
    return {"status": "success", "provider": body.provider}


@app.post("/api/models/{provider}/test")
async def test_model_connection(provider: str):
    from core.config_manager import get_config_manager, SUPPORTED_PROVIDERS
    if provider not in SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unsupported provider: {provider}")

    cfg = get_config_manager()
    api_key = cfg.get_api_key(provider)

    if not api_key:
        return {"available": False, "reason": "未配置 API Key"}

    try:
        from core.llm_providers import LLMConfig, LLMProviderFactory
        model_cfg = cfg.get_model_config(provider)
        base_url = model_cfg.get("base_url")
        llm_config = LLMConfig(
            provider=provider,
            model=model_cfg.get("model", SUPPORTED_PROVIDERS[provider]["models"][0]),
            max_tokens=64,
            temperature=0.1,
            api_key=api_key,
            base_url=base_url,
        )
        provider_obj = LLMProviderFactory.create(llm_config)
        if provider_obj.is_available():
            response = await provider_obj.chat(
                [{"role": "user", "content": "Reply with only: OK"}],
                max_tokens=8,
            )
            return {"available": True, "model": llm_config.model, "response_preview": response.content[:50]}
        return {"available": False, "reason": "Provider 客户端未初始化"}
    except Exception as e:
        return {"available": False, "reason": str(e)[:200]}


@app.get("/api/models/agents")
async def get_agents_config():
    from core.config_manager import get_config_manager
    cfg = get_config_manager()
    return cfg.get_agents_config()


@app.put("/api/models/agents")
async def update_agents_config(body: Dict[str, Any]):
    from core.config_manager import get_config_manager
    cfg = get_config_manager()
    current = cfg.get_agents_config()
    current.update(body)
    cfg.set("agents", current)
    cfg.save()
    return {"status": "success", "config": current}


def create_app() -> FastAPI:
    return app
