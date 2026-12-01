import pytest
from app.postgres_store import PostgresStore
from app.engine import Session, PlanItem


@pytest.fixture
def store():
    # Use SQLite in-memory for fast, isolated testing
    return PostgresStore("sqlite:///:memory:")


def test_profile_lifecycle(store):
    uid = "test-cand-001"
    
    # 1. Non-existent profile should return defaults
    prof = store.get_profile(uid)
    assert prof["name"] == ""
    assert prof["account_type"] == "candidate"
    assert store.has_stored_profile(uid) is False

    # 2. Save profile updates
    store.save_profile(uid, {"name": "Kanishka", "skills": ["Python", "FastAPI"], "account_type": "candidate"})
    assert store.has_stored_profile(uid) is True

    # 3. Read back profile
    updated = store.get_profile(uid)
    assert updated["name"] == "Kanishka"
    assert "FastAPI" in updated["skills"]
    assert updated["account_type"] == "candidate"


def test_session_crud_and_scoping(store):
    uid_1 = "user-123"
    uid_2 = "user-456"

    # Create session for user 1
    sess_1 = Session(
        id="sess-001",
        uid=uid_1,
        profile={"role": "Backend Engineer"},
        plan=[PlanItem(type="technical", topic="Databases", question="Explain B-Trees")],
        current_question="Explain B-Trees",
        status="complete",
        report={"overall": 4.5, "strengths": ["Indexing"], "gaps": []},
    )
    store.save(sess_1)

    # Scoped get
    assert store.get("sess-001", uid_1) is not None
    assert store.get("sess-001", uid_1).id == "sess-001"
    # Unowned get should return None
    assert store.get("sess-001", uid_2) is None
    # Unscoped get (for public verify & recruiter)
    assert store.get_unscoped("sess-001") is not None

    # List for user 1
    user1_sessions = store.list(uid_1)
    assert len(user1_sessions) == 1
    assert user1_sessions[0]["id"] == "sess-001"
    assert user1_sessions[0]["overall"] == 4.5

    # List for user 2 should be empty
    assert len(store.list(uid_2)) == 0

    # Employer pipeline completed sessions
    completed = store.all_completed_sessions()
    assert len(completed) >= 1
    assert completed[0]["id"] == "sess-001"

    # Delete single session
    store.delete("sess-001", uid_1)
    assert store.get("sess-001", uid_1) is None


def test_delete_all(store):
    uid = "user-purge"
    store.save_profile(uid, {"name": "Purge Me", "account_type": "candidate"})
    sess = Session(
        id="purge-sess-1",
        uid=uid,
        profile={"role": "DevOps"},
        plan=[],
        current_question="Intro",
        status="active",
    )
    store.save(sess)

    assert store.has_stored_profile(uid) is True
    assert len(store.list(uid)) == 1

    deleted_count = store.delete_all(uid)
    assert deleted_count == 1
    assert len(store.list(uid)) == 0
    assert store.has_stored_profile(uid) is False
