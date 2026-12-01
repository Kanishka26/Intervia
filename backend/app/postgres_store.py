"""PostgreSQL / Relational Store implementation using SQLAlchemy.

Supports:
- PostgreSQL (via psycopg2 / asyncpg, e.g. Neon, Supabase, AWS RDS, Docker)
- SQLite fallback (e.g. sqlite:///./intervia.db for local offline testing/CI)

Implements the exact same interface as FirestoreStore and MemoryStore.
"""
from __future__ import annotations
import copy
import json
import os
import time
from typing import Any

from sqlalchemy import (
    Column,
    Float,
    Index,
    String,
    Text,
    create_engine,
    select,
    delete as sql_delete,
)
from sqlalchemy.orm import declarative_base, sessionmaker, scoped_session

from .engine import Session as InterviewSession

MAX_LIST = 50
PROFILE_DEFAULTS = {
    "name": "", "bio": "", "country": "", "city": "", "college": "", "degree": "",
    "grad_year": None, "target_role": "", "experience_level": "mid", "skills": [],
    "github": "", "linkedin": "", "portfolio": "", "phone": "",
    "account_type": "candidate", "company_name": "",
}

Base = declarative_base()


class ProfileRecord(Base):
    __tablename__ = "intervia_profiles"

    uid = Column(String(128), primary_key=True, index=True)
    account_type = Column(String(32), default="candidate", index=True)
    company_name = Column(String(255), default="")
    data_json = Column(Text, nullable=False, default="{}")
    updated_at = Column(Float, default=time.time)


class SessionRecord(Base):
    __tablename__ = "intervia_sessions"

    id = Column(String(64), primary_key=True, index=True)
    uid = Column(String(128), nullable=False, index=True)
    status = Column(String(32), default="active", index=True)
    role = Column(String(255), default="")
    overall_score = Column(Float, nullable=True, index=True)
    created_at = Column(Float, nullable=False, index=True)
    data_json = Column(Text, nullable=False)


def _summarize_doc(doc: dict) -> dict:
    report = doc.get("report") or {}
    return {
        "id": doc["id"],
        "role": (doc.get("profile") or {}).get("role", ""),
        "created_at": doc.get("created_at", 0),
        "status": doc.get("status", "active"),
        "answers": len(doc.get("turns", [])),
        "total_questions": len(doc.get("plan", [])),
        "overall": report.get("overall"),
    }


class PostgresStore:
    def __init__(self, db_url: str | None = None):
        if not db_url:
            db_url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
        
        # If no DB URL is provided, fall back gracefully to local SQLite database file
        if not db_url:
            db_url = "sqlite:///./intervia.db"

        # Normalize postgres:// to postgresql:// and select psycopg2 driver on SQLAlchemy 2.1+
        if db_url.startswith("postgres://"):
            db_url = "postgresql://" + db_url[len("postgres://"):]
        if db_url.startswith("postgresql://"):
            try:
                import psycopg  # noqa: F401
            except ImportError:
                db_url = "postgresql+psycopg2://" + db_url[len("postgresql://"):]

        connect_args = {}
        if db_url.startswith("sqlite"):
            connect_args["check_same_thread"] = False

        self.engine = create_engine(
            db_url,
            connect_args=connect_args,
            pool_pre_ping=True,
            future=True,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = scoped_session(sessionmaker(bind=self.engine, expire_on_commit=False))

    def _get_db(self):
        return self.session_factory()

    def has_stored_profile(self, uid: str) -> bool:
        """Returns True if the profile exists in the database and has account_type set."""
        with self._get_db() as db:
            row = db.execute(select(ProfileRecord).where(ProfileRecord.uid == uid)).scalar_one_or_none()
            if not row or not row.data_json:
                return False
            try:
                data = json.loads(row.data_json)
                return bool(data.get("account_type"))
            except Exception:
                return False

    def get_profile(self, uid: str) -> dict:
        with self._get_db() as db:
            row = db.execute(select(ProfileRecord).where(ProfileRecord.uid == uid)).scalar_one_or_none()
            saved = {}
            if row and row.data_json:
                try:
                    saved = json.loads(row.data_json)
                except Exception:
                    saved = {}
            return {**copy.deepcopy(PROFILE_DEFAULTS), **copy.deepcopy(saved)}

    def save_profile(self, uid: str, data: dict) -> dict:
        with self._get_db() as db:
            row = db.execute(select(ProfileRecord).where(ProfileRecord.uid == uid)).scalar_one_or_none()
            current = {}
            if row and row.data_json:
                try:
                    current = json.loads(row.data_json)
                except Exception:
                    current = {}
            
            merged = {**current, **data}
            account_type = merged.get("account_type", "candidate")
            company_name = merged.get("company_name", "")

            if row:
                row.data_json = json.dumps(merged)
                row.account_type = account_type
                row.company_name = company_name
                row.updated_at = time.time()
            else:
                row = ProfileRecord(
                    uid=uid,
                    account_type=account_type,
                    company_name=company_name,
                    data_json=json.dumps(merged),
                    updated_at=time.time(),
                )
                db.add(row)
            db.commit()
            return self.get_profile(uid)

    def save(self, s: InterviewSession) -> None:
        data = s.model_dump()
        report = data.get("report") or {}
        overall_score = report.get("overall")
        role = (data.get("profile") or {}).get("role", "")
        data_json = json.dumps(data)

        with self._get_db() as db:
            row = db.execute(select(SessionRecord).where(SessionRecord.id == s.id)).scalar_one_or_none()
            if row:
                row.uid = s.uid
                row.status = s.status
                row.role = role
                row.overall_score = float(overall_score) if overall_score is not None else None
                row.created_at = float(s.created_at)
                row.data_json = data_json
            else:
                row = SessionRecord(
                    id=s.id,
                    uid=s.uid,
                    status=s.status,
                    role=role,
                    overall_score=float(overall_score) if overall_score is not None else None,
                    created_at=float(s.created_at),
                    data_json=data_json,
                )
                db.add(row)
            db.commit()

    def get(self, sid: str, uid: str) -> InterviewSession | None:
        with self._get_db() as db:
            row = db.execute(
                select(SessionRecord).where(SessionRecord.id == sid, SessionRecord.uid == uid)
            ).scalar_one_or_none()
            if not row or not row.data_json:
                return None
            try:
                return InterviewSession(**json.loads(row.data_json))
            except Exception:
                return None

    def get_unscoped(self, sid: str) -> InterviewSession | None:
        with self._get_db() as db:
            row = db.execute(select(SessionRecord).where(SessionRecord.id == sid)).scalar_one_or_none()
            if not row or not row.data_json:
                return None
            try:
                return InterviewSession(**json.loads(row.data_json))
            except Exception:
                return None

    def all_completed_sessions(self, limit: int = 50) -> list[dict]:
        with self._get_db() as db:
            stmt = (
                select(SessionRecord)
                .where(SessionRecord.status == "complete")
                .order_by(SessionRecord.created_at.desc())
                .limit(limit)
            )
            rows = db.execute(stmt).scalars().all()
            res = []
            for r in rows:
                try:
                    res.append(json.loads(r.data_json))
                except Exception:
                    continue
            return res

    def list(self, uid: str) -> list[dict]:
        with self._get_db() as db:
            stmt = (
                select(SessionRecord)
                .where(SessionRecord.uid == uid)
                .order_by(SessionRecord.created_at.desc())
                .limit(MAX_LIST)
            )
            rows = db.execute(stmt).scalars().all()
            docs = []
            for r in rows:
                try:
                    docs.append(_summarize_doc(json.loads(r.data_json)))
                except Exception:
                    continue
            return docs

    def delete(self, sid: str, uid: str) -> None:
        with self._get_db() as db:
            stmt = sql_delete(SessionRecord).where(SessionRecord.id == sid, SessionRecord.uid == uid)
            db.execute(stmt)
            db.commit()

    def all_docs(self, uid: str) -> list[dict]:
        with self._get_db() as db:
            stmt = (
                select(SessionRecord)
                .where(SessionRecord.uid == uid)
                .order_by(SessionRecord.created_at.desc())
                .limit(100)
            )
            rows = db.execute(stmt).scalars().all()
            docs = []
            for r in rows:
                try:
                    docs.append(json.loads(r.data_json))
                except Exception:
                    continue
            return docs

    def delete_all(self, uid: str) -> int:
        with self._get_db() as db:
            # Delete sessions
            stmt_sess = sql_delete(SessionRecord).where(SessionRecord.uid == uid)
            res = db.execute(stmt_sess)
            deleted = res.rowcount or 0

            # Delete profile
            stmt_prof = sql_delete(ProfileRecord).where(ProfileRecord.uid == uid)
            db.execute(stmt_prof)

            db.commit()
            return deleted
