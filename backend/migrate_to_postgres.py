"""One-time migration utility: Copies existing data from Firestore into PostgreSQL.

Run:
    python backend/migrate_to_postgres.py
"""
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Ensure backend directory is in path and .env is loaded
backend_dir = Path(__file__).resolve().parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

_env_path = backend_dir / ".env"
if _env_path.exists():
    load_dotenv(_env_path)
load_dotenv()

from app.engine import Session
from app.postgres_store import PostgresStore


def migrate():
    print("=" * 60)
    print("Intervia: Firestore to PostgreSQL Migration Tool")
    print("=" * 60)

    # 1. Target PostgreSQL Store
    db_url = os.getenv("DATABASE_URL")
    if db_url:
        print(f"Target Database: {db_url.split('@')[-1] if '@' in db_url else db_url}")
    else:
        print("Target Database: Local SQLite fallback (intervia.db)")
    
    pg_store = PostgresStore(db_url)

    # 2. Source Firestore Store
    cred_path = os.getenv("FIREBASE_CREDENTIALS", "backend/firebase-service-account.json")
    if not os.path.isabs(cred_path):
        cred_path = str(backend_dir / Path(cred_path).name)

    if not os.path.exists(cred_path):
        print(f"[Notice] Firebase credentials not found at '{cred_path}'.")
        print("Skipping Firestore export. PostgreSQL tables are initialized and ready to use fresh!")
        return

    try:
        from firebase_admin import firestore
        from app import firebase
        os.environ["FIREBASE_CREDENTIALS"] = cred_path
        firebase.init()
        db = firestore.client()
    except Exception as e:
        print(f"[Notice] Could not connect to Firestore: {e}")
        print("PostgreSQL tables are initialized and ready to use fresh!")
        return

    # 3. Migrate Profiles
    print("\n[1/2] Migrating Profiles from Firestore...")
    prof_count = 0
    try:
        for snap in db.collection("profiles").stream():
            uid = snap.id
            data = snap.to_dict() or {}
            pg_store.save_profile(uid, data)
            prof_count += 1
            print(f"  -> Migrated profile: {uid} ({data.get('name', 'Anonymous')})")
    except Exception as e:
        print(f"  Error reading profiles from Firestore: {e}")

    # 4. Migrate Sessions
    print("\n[2/2] Migrating Interview Sessions from Firestore...")
    sess_count = 0
    try:
        for snap in db.collection("sessions").stream():
            data = snap.to_dict() or {}
            try:
                s = Session(**data)
                pg_store.save(s)
                sess_count += 1
                print(f"  -> Migrated session: {s.id} (role={s.profile.get('role', 'N/A')}, status={s.status})")
            except Exception as e:
                print(f"  -> Skipped malformed session {snap.id}: {e}")
    except Exception as e:
        print(f"  Error reading sessions from Firestore: {e}")

    print("\n" + "=" * 60)
    print(f"Migration Complete: {prof_count} profiles and {sess_count} sessions transferred.")
    print("=" * 60)


if __name__ == "__main__":
    migrate()
