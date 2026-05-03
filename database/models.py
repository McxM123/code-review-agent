from datetime import datetime
from typing import Optional, List
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, ForeignKey, Enum, JSON, Float
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship, Session
from pydantic import BaseModel, Field
from enum import Enum as PyEnum

Base = declarative_base()


class ReviewStatus(str, PyEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class Severity(str, PyEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class IssueType(str, PyEnum):
    SECURITY = "security"
    PERFORMANCE = "performance"
    CODE_QUALITY = "code_quality"
    STYLE = "style"
    BEST_PRACTICE = "best_practice"
    DOCUMENTATION = "documentation"


class CodeReview(Base):
    __tablename__ = "code_reviews"

    id = Column(Integer, primary_key=True, index=True)
    external_id = Column(String(255), unique=True, nullable=True)
    repository_url = Column(String(512), nullable=False)
    branch = Column(String(255), nullable=True)
    commit_sha = Column(String(64), nullable=True)
    author = Column(String(255), nullable=True)
    title = Column(String(512), nullable=True)
    description = Column(Text, nullable=True)
    status = Column(Enum(ReviewStatus), default=ReviewStatus.PENDING)
    language = Column(String(50), nullable=True)
    file_count = Column(Integer, default=0)
    lines_changed = Column(Integer, default=0)
    findings_json = Column(JSON, default=list)
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    findings = relationship("Finding", back_populates="review", cascade="all, delete-orphan")


class Finding(Base):
    __tablename__ = "findings"

    id = Column(Integer, primary_key=True, index=True)
    review_id = Column(Integer, ForeignKey("code_reviews.id"), nullable=False)
    file_path = Column(String(512), nullable=True)
    line_number = Column(Integer, nullable=True)
    issue_type = Column(Enum(IssueType), nullable=False)
    severity = Column(Enum(Severity), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    code_snippet = Column(Text, nullable=True)
    suggestion = Column(Text, nullable=True)
    rule_id = Column(String(100), nullable=True)
    confidence = Column(Float, default=1.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    review = relationship("CodeReview", back_populates="findings")


class ReviewRequest(Base):
    __tablename__ = "review_requests"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(Text, nullable=False)
    file_path = Column(String(512), nullable=True)
    language = Column(String(50), nullable=True)
    repository_url = Column(String(512), nullable=True)
    branch = Column(String(255), nullable=True)
    commit_sha = Column(String(64), nullable=True)
    requester = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class AgentSession(Base):
    __tablename__ = "agent_sessions"

    id = Column(Integer, primary_key=True, index=True)
    agent_name = Column(String(100), nullable=False)
    task_type = Column(String(100), nullable=False)
    input_data = Column(JSON, default=dict)
    output_data = Column(JSON, default=dict)
    status = Column(String(50), default="started")
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)


class KnowledgeEntry(Base):
    __tablename__ = "knowledge_entries"

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String(100), nullable=False)
    title = Column(String(255), nullable=False)
    content = Column(Text, nullable=False)
    tags = Column(JSON, default=list)
    language = Column(String(50), nullable=True)
    issue_type = Column(Enum(IssueType), nullable=True)
    example_code = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PydanticFinding(BaseModel):
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    issue_type: IssueType
    severity: Severity
    title: str
    description: Optional[str] = None
    code_snippet: Optional[str] = None
    suggestion: Optional[str] = None
    rule_id: Optional[str] = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class PydanticReviewRequest(BaseModel):
    code: str
    file_path: Optional[str] = None
    language: Optional[str] = None
    repository_url: Optional[str] = None
    branch: Optional[str] = None
    commit_sha: Optional[str] = None
    requester: Optional[str] = None


class PydanticCodeReviewResponse(BaseModel):
    id: int
    repository_url: str
    branch: Optional[str]
    author: Optional[str]
    title: Optional[str]
    status: ReviewStatus
    language: Optional[str]
    file_count: int
    lines_changed: int
    findings: List[PydanticFinding]
    summary: Optional[str]
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime]

    class Config:
        from_attributes = True


class DatabaseManager:
    def __init__(self, database_url: str = "sqlite:///./code_review.db"):
        self.engine = create_engine(database_url, echo=False)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def create_tables(self):
        Base.metadata.create_all(bind=self.engine)

    def get_session(self) -> Session:
        return self.SessionLocal()

    def init_db(self):
        self.create_tables()


_db_manager: Optional[DatabaseManager] = None


def get_db_manager() -> DatabaseManager:
    global _db_manager
    if _db_manager is None:
        from dotenv import load_dotenv
        import os
        load_dotenv()
        db_url = os.getenv("DATABASE_URL", "sqlite:///./code_review.db")
        _db_manager = DatabaseManager(db_url)
    return _db_manager


def init_db():
    db = get_db_manager()
    db.init_db()


def get_db():
    db_manager = get_db_manager()
    session = db_manager.get_session()
    try:
        yield session
    finally:
        session.close()
