from typing import Dict, Any, Optional, List
import asyncio
import logging
from datetime import datetime
import httpx

from agents.coordinator import CoordinatorAgent
from git_integration.webhook_handler import WebhookHandler, PullRequestListener

logger = logging.getLogger(__name__)


class GitListener:
    def __init__(
        self,
        coordinator: CoordinatorAgent,
        github_token: Optional[str] = None,
        gitlab_token: Optional[str] = None,
        webhook_secret: Optional[str] = None
    ):
        self.coordinator = coordinator
        self.github_token = github_token
        self.gitlab_token = gitlab_token
        self.webhook_secret = webhook_secret or ""

        self.webhook_handler = WebhookHandler(webhook_secret=self.webhook_secret)
        self.pr_listener = PullRequestListener(coordinator)

        self._running = False
        self._github_poll_task: Optional[asyncio.Task] = None
        self._gitlab_poll_task: Optional[asyncio.Task] = None

        self._setup_webhook_handlers()

        self._github_repos: List[Dict[str, Any]] = []
        self._gitlab_projects: List[Dict[str, Any]] = []
        self._poll_interval = 60

    def _setup_webhook_handlers(self):
        self.webhook_handler.register_handler("pull_request", self._handle_pr_event)
        self.webhook_handler.register_handler("merge_request", self._handle_mr_event)
        self.webhook_handler.register_handler("push", self._handle_push_event)

    async def _handle_pr_event(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            pr_info = self.webhook_handler.extract_pull_request_info(payload, "github")
            action = payload.get("action", "")

            if action in ["opened", "synchronize", "reopened"]:
                result = await self.pr_listener.process_pull_request(pr_info)
                return {
                    "status": "success",
                    "action": action,
                    "pr_number": pr_info.get("pr_number"),
                    "result": result
                }
            else:
                logger.info(f"Ignoring PR action: {action}")
                return {"status": "ignored", "action": action}

        except Exception as e:
            logger.error(f"Error handling PR event: {e}")
            return {"status": "error", "message": str(e)}

    async def _handle_mr_event(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            mr_info = self.webhook_handler.extract_pull_request_info(payload, "gitlab")
            action = mr_info.get("state", "")

            if action in ["opened", "reopened", "updated"]:
                result = await self.pr_listener.process_pull_request(mr_info)
                return {
                    "status": "success",
                    "action": action,
                    "mr_number": mr_info.get("mr_number"),
                    "result": result
                }
            else:
                logger.info(f"Ignoring MR action: {action}")
                return {"status": "ignored", "action": action}

        except Exception as e:
            logger.error(f"Error handling MR event: {e}")
            return {"status": "error", "message": str(e)}

    async def _handle_push_event(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        logger.info("Received push event, checking for PRs")
        return {"status": "ignored", "reason": "push_event"}

    async def start(self):
        self._running = True
        logger.info("GitListener started")

        if self.github_token:
            self._github_poll_task = asyncio.create_task(self._github_poll_loop())

        if self.gitlab_token:
            self._gitlab_poll_task = asyncio.create_task(self._gitlab_poll_loop())

    async def stop(self):
        self._running = False
        logger.info("GitListener stopping")

        if self._github_poll_task:
            self._github_poll_task.cancel()
            try:
                await self._github_poll_task
            except asyncio.CancelledError:
                pass

        if self._gitlab_poll_task:
            self._gitlab_poll_task.cancel()
            try:
                await self._gitlab_poll_task
            except asyncio.CancelledError:
                pass

        await self.pr_listener.stop()

    async def _github_poll_loop(self):
        logger.info("Starting GitHub poll loop")
        while self._running:
            try:
                await self._poll_github_repos()
            except Exception as e:
                logger.error(f"Error in GitHub poll loop: {e}")

            await asyncio.sleep(self._poll_interval)

    async def _gitlab_poll_loop(self):
        logger.info("Starting GitLab poll loop")
        while self._running:
            try:
                await self._poll_gitlab_projects()
            except Exception as e:
                logger.error(f"Error in GitLab poll loop: {e}")

            await asyncio.sleep(self._poll_interval)

    async def _poll_github_repos(self):
        if not self.github_token:
            return

        headers = {
            "Authorization": f"token {self.github_token}",
            "Accept": "application/vnd.github.v3+json"
        }

        for repo in self._github_repos:
            try:
                async with httpx.AsyncClient() as client:
                    url = f"https://api.github.com/repos/{repo['full_name']}/pulls"
                    response = await client.get(url, headers=headers, timeout=30.0)

                    if response.status_code == 200:
                        prs = response.json()
                        for pr in prs:
                            pr_info = {
                                "platform": "github",
                                "external_id": str(pr.get("id", "")),
                                "pr_number": pr.get("number"),
                                "title": pr.get("title", ""),
                                "description": pr.get("body", ""),
                                "author": pr.get("user", {}).get("login", ""),
                                "repository_url": pr.get("repo", {}).get("html_url", ""),
                                "repository_name": repo["full_name"],
                                "branch": pr.get("head", {}).get("ref", ""),
                                "base_branch": pr.get("base", {}).get("ref", ""),
                                "commit_sha": pr.get("head", {}).get("sha", ""),
                                "state": pr.get("state", ""),
                                "url": pr.get("html_url", ""),
                                "created_at": pr.get("created_at", ""),
                                "updated_at": pr.get("updated_at", "")
                            }
                            await self.pr_listener.process_pull_request(pr_info)
            except Exception as e:
                logger.error(f"Error polling GitHub repo {repo.get('full_name')}: {e}")

    async def _poll_gitlab_projects(self):
        if not self.gitlab_token:
            return

        for project in self._gitlab_projects:
            try:
                async with httpx.AsyncClient() as client:
                    url = f"https://gitlab.com/api/v4/projects/{project['id']}/merge_requests"
                    headers = {"PRIVATE-TOKEN": self.gitlab_token}
                    response = await client.get(url, headers=headers, timeout=30.0)

                    if response.status_code == 200:
                        mrs = response.json()
                        for mr in mrs:
                            mr_info = {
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
                            await self.pr_listener.process_pull_request(mr_info)
            except Exception as e:
                logger.error(f"Error polling GitLab project {project.get('path_with_namespace')}: {e}")

    def add_github_repo(self, owner: str, repo: str):
        self._github_repos.append({"owner": owner, "repo": repo, "full_name": f"{owner}/{repo}"})
        logger.info(f"Added GitHub repo to poll: {owner}/{repo}")

    def add_gitlab_project(self, project_id: int):
        self._gitlab_projects.append({"id": project_id})
        logger.info(f"Added GitLab project to poll: {project_id}")

    async def get_status(self) -> Dict[str, Any]:
        return {
            "running": self._running,
            "github_repos_count": len(self._github_repos),
            "gitlab_projects_count": len(self._gitlab_projects),
            "github_polling": self._github_poll_task is not None and not self._github_poll_task.done(),
            "gitlab_polling": self._gitlab_poll_task is not None and not self._gitlab_poll_task.done(),
            "processed_prs_cache_size": len(self.pr_listener._processed_ids)
        }
