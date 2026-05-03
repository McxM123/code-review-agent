from typing import Dict, Any, Optional, List
import hmac
import hashlib
import logging
import json
from datetime import datetime

from fastapi import Request, HTTPException, Depends
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class GitHubWebhookPayload(BaseModel):
    action: Optional[str] = None
    number: Optional[int] = None
    pull_request: Optional[Dict[str, Any]] = None
    repository: Optional[Dict[str, Any]] = None
    sender: Optional[Dict[str, Any]] = None


class GitLabWebhookPayload(BaseModel):
    object_kind: Optional[str] = None
    event_type: Optional[str] = None
    project: Optional[Dict[str, Any]] = None
    merge_request: Optional[Dict[str, Any]] = None
    user: Optional[Dict[str, Any]] = None


class WebhookHandler:
    def __init__(self, webhook_secret: str = ""):
        self.webhook_secret = webhook_secret
        self._event_handlers: Dict[str, callable] = {}

    def register_handler(self, event_type: str, handler: callable):
        self._event_handlers[event_type] = handler
        logger.info(f"Registered webhook handler for event type: {event_type}")

    async def handle_github_webhook(self, request: Request) -> Dict[str, Any]:
        if self.webhook_secret:
            await self._verify_github_signature(request)

        payload = await request.json()
        event_type = request.headers.get("X-GitHub-Event", "unknown")

        logger.info(f"Received GitHub webhook: {event_type}")

        handler = self._event_handlers.get(event_type)
        if handler:
            return await handler(payload)
        else:
            logger.info(f"No handler registered for GitHub event: {event_type}")
            return {"status": "ignored", "event_type": event_type}

    async def handle_gitlab_webhook(self, request: Request) -> Dict[str, Any]:
        if self.webhook_secret:
            await self._verify_gitlab_token(request)

        payload = await request.json()
        event_type = payload.get("object_kind", "unknown")

        logger.info(f"Received GitLab webhook: {event_type}")

        handler = self._event_handlers.get(event_type)
        if handler:
            return await handler(payload)
        else:
            logger.info(f"No handler registered for GitLab event: {event_type}")
            return {"status": "ignored", "event_type": event_type}

    async def _verify_github_signature(self, request: Request):
        signature = request.headers.get("X-Hub-Signature-256")
        if not signature:
            raise HTTPException(status_code=401, detail="Missing signature")

        body = await request.body()
        expected_signature = "sha256=" + hmac.new(
            self.webhook_secret.encode(),
            body,
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(signature, expected_signature):
            raise HTTPException(status_code=401, detail="Invalid signature")

    async def _verify_gitlab_token(self, request: Request):
        token = request.headers.get("X-Gitlab-Token")
        if not token:
            raise HTTPException(status_code=401, detail="Missing token")

        if token != self.webhook_secret:
            raise HTTPException(status_code=401, detail="Invalid token")

    def extract_pull_request_info(self, payload: Dict[str, Any], platform: str = "github") -> Dict[str, Any]:
        if platform == "github":
            return self._extract_github_pr_info(payload)
        elif platform == "gitlab":
            return self._extract_gitlab_mr_info(payload)
        else:
            raise ValueError(f"Unknown platform: {platform}")

    def _extract_github_pr_info(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        pr = payload.get("pull_request", {})
        repo = payload.get("repository", {})

        return {
            "platform": "github",
            "external_id": str(pr.get("id", "")),
            "pr_number": pr.get("number"),
            "title": pr.get("title", ""),
            "description": pr.get("body", ""),
            "author": pr.get("user", {}).get("login", ""),
            "repository_url": repo.get("html_url", ""),
            "repository_name": repo.get("full_name", ""),
            "branch": pr.get("head", {}).get("ref", ""),
            "base_branch": pr.get("base", {}).get("ref", ""),
            "commit_sha": pr.get("head", {}).get("sha", ""),
            "state": pr.get("state", ""),
            "url": pr.get("html_url", ""),
            "created_at": pr.get("created_at", ""),
            "updated_at": pr.get("updated_at", "")
        }

    def _extract_gitlab_mr_info(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        mr = payload.get("merge_request", {})
        project = payload.get("project", {})

        return {
            "platform": "gitlab",
            "external_id": str(mr.get("id", "")),
            "mr_number": mr.get("iid"),
            "title": mr.get("title", ""),
            "description": mr.get("description", ""),
            "author": mr.get("author", {}).get("username", ""),
            "repository_url": project.get("web_url", ""),
            "repository_name": project.get("path_with_namespace", ""),
            "branch": mr.get("source_branch", ""),
            "base_branch": mr.get("target_branch", ""),
            "commit_sha": mr.get("last_commit", {}).get("id", ""),
            "state": mr.get("state", ""),
            "url": mr.get("web_url", ""),
            "created_at": mr.get("created_at", ""),
            "updated_at": mr.get("updated_at", "")
        }


class PullRequestListener:
    def __init__(self, coordinator: Any):
        self.coordinator = coordinator
        self._running = False
        self._processed_ids: set = set()

    async def start(self):
        self._running = True
        logger.info("PullRequestListener started")

    async def stop(self):
        self._running = False
        logger.info("PullRequestListener stopped")

    async def process_pull_request(self, pr_info: Dict[str, Any]) -> Dict[str, Any]:
        pr_id = pr_info.get("external_id", "")

        if pr_id in self._processed_ids:
            logger.info(f"PR {pr_id} already processed, skipping")
            return {"status": "skipped", "reason": "already_processed"}

        if not self._should_process(pr_info):
            logger.info(f"PR {pr_id} does not meet processing criteria")
            return {"status": "skipped", "reason": "criteria_not_met"}

        self._processed_ids.add(pr_id)

        logger.info(f"Processing PR: {pr_info.get('title', 'Unknown')}")

        review_request = {
            "code": "",
            "file_path": "",
            "language": self._detect_language(pr_info),
            "repository_url": pr_info.get("repository_url", ""),
            "branch": pr_info.get("branch", ""),
            "commit_sha": pr_info.get("commit_sha", ""),
            "pr_info": pr_info
        }

        result = await self.coordinator.coordinate_review(review_request)

        return {
            "status": "completed",
            "task_id": result.get("task_id"),
            "findings_count": result.get("total_findings", 0)
        }

    def _should_process(self, pr_info: Dict[str, Any]) -> bool:
        state = pr_info.get("state", "")
        if state in ["closed", "merged"]:
            return False

        return True

    def _detect_language(self, pr_info: Dict[str, Any]) -> str:
        repo_url = pr_info.get("repository_url", "").lower()

        language_extensions = {
            "python": [".py"],
            "javascript": [".js", ".jsx"],
            "typescript": [".ts", ".tsx"],
            "java": [".java"],
            "go": [".go"],
            "rust": [".rs"],
            "cpp": [".cpp", ".cc", ".cxx", ".h", ".hpp"],
            "c": [".c", ".h"]
        }

        return "unknown"

    def clear_processed_cache(self):
        self._processed_ids.clear()
        logger.info("Processed PR cache cleared")
