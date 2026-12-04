#!/usr/bin/env python
"""
Quick database setup verification script.

Run from project root: python test_db.py
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from app.db import engine, Base, init_db, get_db_context
from app.models import User, Project, ProjectLevel, Document, DocumentStatus
from sqlalchemy import inspect


def test_database_setup():
    """Test that database tables are created correctly."""
    print("Creating tables...")
    init_db()

    # Verify tables exist
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    print(f"\nCreated tables ({len(tables)}):")
    for table in sorted(tables):
        print(f"  - {table}")

    # Expected tables from models
    expected = {
        'users', 'projects', 'documents', 'sections',
        'ledger_items', 'ledger_links', 'reference_entries', 'citations',
        'findings', 'finding_evidence', 'finding_dependencies',
        'jobs', 'stage_cache', 'llm_calls', 'audit_logs'
    }

    missing = expected - set(tables)
    extra = set(tables) - expected

    if missing:
        print(f"\n❌ MISSING tables: {missing}")
        return False
    if extra:
        print(f"\n⚠️  EXTRA tables: {extra}")

    print("\n✅ All expected tables created")

    # Test basic CRUD
    print("\nTesting basic CRUD...")
    with get_db_context() as db:
        # Create user
        user = User(email="test@example.com", display_name="Test User")
        db.add(user)
        db.flush()
        print(f"  Created user: {user.id}")

        # Create project
        project = Project(
            owner_id=user.id,
            title="Test Project",
            level=ProjectLevel.MSC,
            discipline="Computer Science"
        )
        db.add(project)
        db.flush()
        print(f"  Created project: {project.id}")

        # Create document
        doc = Document(
            project_id=project.id,
            owner_id=user.id,
            version_no=1,
            storage_key="test-key-123",
            file_hash="abc123",
            status=DocumentStatus.UPLOADED,
            text_char_count=10000
        )
        db.add(doc)
        db.flush()
        print(f"  Created document: {doc.id}")

        # Verify relationships
        db.refresh(user)
        assert len(user.projects) == 1
        assert user.projects[0].id == project.id
        print("  Relationships verified")

        # Rollback (don't commit test data)
        db.rollback()

    print("\n✅ Database setup verification PASSED")
    return True


if __name__ == "__main__":
    success = test_database_setup()
    sys.exit(0 if success else 1)
