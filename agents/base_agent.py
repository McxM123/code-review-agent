from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime
import asyncio
import logging
import json

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


@dataclass
class AgentConfig:
    name: str
    model: str = "claude-3-5-sonnet-20241022"
    max_tokens: int = 4096
    temperature: float = 0.3
    timeout_seconds: int = 300
    retry_attempts: int = 3


@dataclass
class AgentTask:
    task_id: str
    task_type: str
    input_data: Dict[str, Any]
    priority: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentResult:
    task_id: str
    success: bool
    output_data: Dict[str, Any] = field(default_factory=dict)
    findings: List[Dict[str, Any]] = field(default_factory=list)
    error_message: Optional[str] = None
    execution_time_seconds: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


_llm_manager = None


def _get_llm_manager():
    global _llm_manager
    if _llm_manager is None:
        from core.llm_providers import create_llm_manager_from_env
        _llm_manager = create_llm_manager_from_env()
    return _llm_manager


class BaseAgent(ABC):
    def __init__(self, config: Optional[AgentConfig] = None):
        self.config = config or AgentConfig(name=self.__class__.__name__)
        self._findings: List[Dict[str, Any]] = []
        self._llm_manager = _get_llm_manager()
        logger.info(f"Initialized {self.config.name}")

    async def execute_task(self, task: AgentTask) -> AgentResult:
        start_time = datetime.utcnow()
        retry_count = 0

        while retry_count <= self.config.retry_attempts:
            try:
                result = await self._execute(task)
                execution_time = (datetime.utcnow() - start_time).total_seconds()
                return AgentResult(
                    task_id=task.task_id,
                    success=True,
                    output_data=result,
                    findings=self._findings,
                    execution_time_seconds=execution_time
                )
            except Exception as e:
                retry_count += 1
                logger.error(
                    f"{self.config.name} task {task.task_id} failed "
                    f"(attempt {retry_count}/{self.config.retry_attempts}): {str(e)}"
                )
                if retry_count > self.config.retry_attempts:
                    execution_time = (datetime.utcnow() - start_time).total_seconds()
                    return AgentResult(
                        task_id=task.task_id,
                        success=False,
                        error_message=str(e),
                        execution_time_seconds=execution_time
                    )
                await asyncio.sleep(min(2 ** retry_count, 30))

    @abstractmethod
    async def _execute(self, task: AgentTask) -> Dict[str, Any]:
        pass

    def add_finding(self, finding: Dict[str, Any]):
        self._findings.append(finding)

    def clear_findings(self):
        self._findings = []

    async def call_llm(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None
    ) -> str:
        messages = [{"role": "user", "content": prompt}]
        response = await self._llm_manager.chat(
            messages=messages,
            system_prompt=system_prompt,
            temperature=temperature or self.config.temperature,
            max_tokens=self.config.max_tokens,
        )
        return response.content

    async def call_llm_with_json(
        self,
        prompt: str,
        system_prompt: Optional[str] = None
    ) -> Dict[str, Any]:
        messages = [{"role": "user", "content": prompt}]
        return await self._llm_manager.chat_with_json(
            messages=messages,
            system_prompt=system_prompt,
            temperature=self.config.temperature,
        )


class AgentRegistry:
    _agents: Dict[str, BaseAgent] = {}
    _registry_lock = asyncio.Lock()

    @classmethod
    async def register(cls, name: str, agent: BaseAgent):
        async with cls._registry_lock:
            cls._agents[name] = agent
            logger.info(f"Registered agent: {name}")

    @classmethod
    async def get_agent(cls, name: str) -> Optional[BaseAgent]:
        return cls._agents.get(name)

    @classmethod
    async def get_all_agents(cls) -> Dict[str, BaseAgent]:
        async with cls._registry_lock:
            return cls._agents.copy()

    @classmethod
    async def clear(cls):
        async with cls._registry_lock:
            cls._agents.clear()


class AgentFactory:
    @staticmethod
    def create_agent(agent_type: str, config: Optional[AgentConfig] = None) -> BaseAgent:
        from agents.analyzer_agent import AnalyzerAgent
        from agents.security_agent import SecurityAgent
        from agents.performance_agent import PerformanceAgent
        from agents.reviewer_agent import ReviewerAgent
        from agents.refactor_agent import RefactorAgent

        agents_map = {
            "analyzer": AnalyzerAgent,
            "security": SecurityAgent,
            "performance": PerformanceAgent,
            "reviewer": ReviewerAgent,
            "refactor": RefactorAgent,
        }

        agent_class = agents_map.get(agent_type.lower())
        if not agent_class:
            raise ValueError(f"Unknown agent type: {agent_type}")

        return agent_class(config)
