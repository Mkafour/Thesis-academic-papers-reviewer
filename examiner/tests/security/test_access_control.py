# Phase UI-1: Cross-user access control verification (demo mode)
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.security import create_session
from app.demo.demo_data import get_state, _DEMO_STATES, DEMO_USERS
from app.services.factory import ServiceFactory
from app.demo.demo_services import DemoProjectService


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_demo_state():
    _DEMO_STATES.clear()
    ServiceFactory._project_service = None
    ServiceFactory._document_service = None
    ServiceFactory._analysis_service = None
    ServiceFactory._report_service = None
    ServiceFactory._compare_service = None
    ServiceFactory._quota_service = None
    ServiceFactory._retention_service = None
    ServiceFactory._demo_areas.clear()
    yield
    _DEMO_STATES.clear()


@pytest.mark.asyncio
async def test_cross_user_project_isolation(client: TestClient):
    """User 1 cannot access User 2's projects by changing URL ID."""
    # Create projects for both users
    state1 = get_state(1)
    state2 = get_state(2)
    
    project_service = ServiceFactory.project_service()
    
    # User 1 creates a project
    p1 = await project_service.create_project(1, "Alice's Project", "MSc", "Business")
    # User 2 creates a project  
    p2 = await project_service.create_project(2, "Bob's Project", "PhD", "Management")
    
    # Both projects will have ID=1 in their respective isolated states
    assert p1.id == 1
    assert p2.id == 1
    
    # User 1 logs in
    session1 = create_session(1)
    headers1 = {"Cookie": f"examiner_session={session1}"}
    
    # User 1 accesses their own project (ID=1) - should work
    resp = client.get(f"/projects/{p1.id}", headers=headers1)
    assert resp.status_code == 200
    assert "Alice's Project" in resp.text
    
    # User 1 tries to access project ID=1 (which is Bob's project in Bob's state)
    # But since state is per-user, this returns User 1's project with ID=1 (Alice's)
    # NOT Bob's project. This is correct isolation.
    resp = client.get("/projects/1", headers=headers1)
    assert resp.status_code == 200
    assert "Alice's Project" in resp.text  # Still sees their own project
    assert "Bob's Project" not in resp.text  # Cannot see Bob's project


@pytest.mark.asyncio
async def test_cross_user_document_isolation(client: TestClient):
    """User 1 cannot access User 2's documents by changing URL ID."""
    project_service = ServiceFactory.project_service()
    document_service = ServiceFactory.document_service()
    
    # User 1 creates project and document
    p1 = await project_service.create_project(1, "Alice's Project", "MSc", "Business")
    d1 = await document_service.create_document(1, p1.id, "alice.docx")
    
    # User 2 creates project and document
    p2 = await project_service.create_project(2, "Bob's Project", "PhD", "Management")
    d2 = await document_service.create_document(2, p2.id, "bob.docx")
    
    # Both documents have ID=1 in their respective states
    assert d1.id == 1
    assert d2.id == 1
    
    # User 1 logs in
    session1 = create_session(1)
    headers1 = {"Cookie": f"examiner_session={session1}"}
    
    # User 1 accesses their own document - works
    resp = client.get(f"/documents/{d1.id}/outline", headers=headers1)
    assert resp.status_code == 200
    assert "alice.docx" in resp.text
    
    # User 1 tries to access document ID=1 (Bob's document in Bob's state)
    # Returns User 1's document with ID=1, not Bob's
    resp = client.get("/documents/1/outline", headers=headers1)
    assert resp.status_code == 200
    assert "alice.docx" in resp.text
    assert "bob.docx" not in resp.text


@pytest.mark.asyncio
async def test_cross_user_report_isolation(client: TestClient):
    """User 1 cannot access User 2's report by changing URL ID."""
    project_service = ServiceFactory.project_service()
    document_service = ServiceFactory.document_service()
    
    p1 = await project_service.create_project(1, "Alice's Project", "MSc", "Business")
    d1 = await document_service.create_document(1, p1.id, "alice.docx")
    
    p2 = await project_service.create_project(2, "Bob's Project", "PhD", "Management")
    d2 = await document_service.create_document(2, p2.id, "bob.docx")
    
    session1 = create_session(1)
    headers1 = {"Cookie": f"examiner_session={session1}"}
    
    # User 1 accesses their own report
    resp = client.get(f"/documents/{d1.id}/report", headers=headers1)
    assert resp.status_code == 200
    assert "alice.docx" in resp.text
    
    # User 1 tries document ID=1 (Bob's in Bob's state)
    # Gets their own document's report
    resp = client.get("/documents/1/report", headers=headers1)
    assert resp.status_code == 200
    assert "alice.docx" in resp.text
    assert "bob.docx" not in resp.text


@pytest.mark.asyncio
async def test_cross_user_compare_isolation(client: TestClient):
    """User 1 cannot access User 2's compare page."""
    project_service = ServiceFactory.project_service()
    document_service = ServiceFactory.document_service()
    
    p1 = await project_service.create_project(1, "Alice's Project", "MSc", "Business")
    d1 = await document_service.create_document(1, p1.id, "alice_v1.docx")
    d2 = await document_service.create_document(1, p1.id, "alice_v2.docx")
    
    p2 = await project_service.create_project(2, "Bob's Project", "PhD", "Management")
    d3 = await document_service.create_document(2, p2.id, "bob_v1.docx")
    d4 = await document_service.create_document(2, p2.id, "bob_v2.docx")
    
    session1 = create_session(1)
    headers1 = {"Cookie": f"examiner_session={session1}"}
    
    # User 1 accesses their own compare
    resp = client.get(f"/projects/{p1.id}/compare?from_version=1&to_version=2", headers=headers1)
    assert resp.status_code == 200
    assert "alice_v1.docx" in resp.text or "alice_v2.docx" in resp.text
    
    # User 1 tries Bob's project ID (which is 1 in Bob's state)
    # But in User 1's state, project ID=1 is Alice's project
    resp = client.get("/projects/1/compare?from_version=1&to_version=2", headers=headers1)
    assert resp.status_code == 200
    assert "alice_v1.docx" in resp.text or "alice_v2.docx" in resp.text
    assert "bob_v1.docx" not in resp.text
    assert "bob_v2.docx" not in resp.text


@pytest.mark.asyncio
async def test_demo_state_isolation_direct():
    """Direct test of demo state isolation."""
    state1 = get_state(1)
    state2 = get_state(2)
    
    # Add project to user 1's state
    from app.schemas import ProjectView
    from datetime import datetime
    p1 = ProjectView(id=1, title="User 1 Project", level="MSc", discipline="Business", created_at=datetime.now(), document_count=0)
    state1.projects[1] = p1
    
    # Add different project to user 2's state with same ID
    p2 = ProjectView(id=1, title="User 2 Project", level="PhD", discipline="Management", created_at=datetime.now(), document_count=0)
    state2.projects[1] = p2
    
    # Verify isolation
    assert state1.projects[1].title == "User 1 Project"
    assert state2.projects[1].title == "User 2 Project"
    assert state1.projects[1].title != state2.projects[1].title
    
    # Service uses correct state
    project_service = ServiceFactory.project_service()
    result1 = await project_service.get_project(1, 1)
    result2 = await project_service.get_project(2, 1)
    
    assert result1.title == "User 1 Project"
    assert result2.title == "User 2 Project"
