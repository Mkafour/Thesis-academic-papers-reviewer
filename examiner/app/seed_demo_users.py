"""
Seed the database with the two demo users (Alice and Bob) matching demo UUIDs.
Run once after creating the database: python -m app.seed_demo_users
"""

from sqlalchemy.orm import Session
from app.db import engine
from app.models import User

# Demo user UUIDs (must match DEMO_USERS in demo_data.py)
DEMO_USERS = [
    {
        "id": "11111111-1111-1111-1111-111111111111",
        "email": "alice@example.com",
        "display_name": "Alice Researcher",
    },
    {
        "id": "22222222-2222-2222-2222-222222222222",
        "email": "bob@example.com",
        "display_name": "Bob Scholar",
    },
]


def seed_users():
    # Tables come from Alembic: run `alembic upgrade head` before seeding.
    with Session(engine) as db:
        for u in DEMO_USERS:
            existing = db.get(User, u["id"])
            if not existing:
                user = User(id=u["id"], email=u["email"], display_name=u["display_name"])
                db.add(user)
                print(f"Created user: {u['display_name']} ({u['id']})")
            else:
                print(f"User already exists: {u['display_name']} ({u['id']})")
        db.commit()
    print("Seeding complete.")


if __name__ == "__main__":
    seed_users()
