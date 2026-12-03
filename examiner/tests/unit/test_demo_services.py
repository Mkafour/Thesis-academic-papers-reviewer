# Phase UI-5: Demo services satisfy contracts, contain no suggested-text fields
from __future__ import annotations

import pytest
from app.services.factory import ServiceFactory
from app.services.contracts import (
    ProjectService, DocumentService, AnalysisService,
    ReportService, CompareService, QuotaService, RetentionService
)
from app.demo.demo_services import (
    DemoProjectService, DemoDocumentService, DemoAnalysisService,
    DemoReportService, DemoCompareService, DemoQuotaService, DemoRetentionService
)
from app.demo.demo_data import _DEMO_STATES, DEMO_USERS
from app.schemas import (
    ProjectView, DocumentView, SectionView, JobStatusView,
    FindingView, ReportView, CompareView
)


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


def test_demo_project_service_implements_protocol():
    """DemoProjectService implements ProjectService protocol."""
    service = DemoProjectService()
    assert isinstance(service, ProjectService)


def test_demo_document_service_implements_protocol():
    """DemoDocumentService implements DocumentService protocol."""
    service = DemoDocumentService()
    assert isinstance(service, DocumentService)


def test_demo_analysis_service_implements_protocol():
    """DemoAnalysisService implements AnalysisService protocol."""
    service = DemoAnalysisService()
    assert isinstance(service, AnalysisService)


def test_demo_report_service_implements_protocol():
    """DemoReportService implements ReportService protocol."""
    service = DemoReportService()
    assert isinstance(service, ReportService)


def test_demo_compare_service_implements_protocol():
    """DemoCompareService implements CompareService protocol."""
    service = DemoCompareService()
    assert isinstance(service, CompareService)


def test_demo_quota_service_implements_protocol():
    """DemoQuotaService implements QuotaService protocol."""
    service = DemoQuotaService()
    assert isinstance(service, QuotaService)


def test_demo_retention_service_implements_protocol():
    """DemoRetentionService implements RetentionService protocol."""
    service = DemoRetentionService()
    assert isinstance(service, RetentionService)


@pytest.mark.asyncio
async def test_demo_project_service_list_projects():
    """list_projects returns user's projects."""
    service = DemoProjectService()
    projects = await service.list_projects(1)
    assert isinstance(projects, list)
    assert len(projects) >= 1
    assert all(isinstance(p, ProjectView) for p in projects)
    assert all(p.id > 0 for p in projects)


@pytest.mark.asyncio
async def test_demo_project_service_get_project():
    """get_project returns project by ID for owner."""
    service = DemoProjectService()
    project = await service.get_project(1, 1)
    assert project is not None
    assert isinstance(project, ProjectView)
    assert project.id == 1


@pytest.mark.asyncio
async def test_demo_project_service_get_project_not_found():
    """get_project returns None for non-existent project."""
    service = DemoProjectService()
    project = await service.get_project(1, 999)
    assert project is None


@pytest.mark.asyncio
async def test_demo_project_service_create_project():
    """create_project creates a new project."""
    service = DemoProjectService()
    project = await service.create_project(1, "New Project", "MSc", "Business")
    assert isinstance(project, ProjectView)
    assert project.title == "New Project"
    assert project.level == "MSc"
    assert project.discipline == "Business"
    assert project.id > 0


@pytest.mark.asyncio
async def test_demo_project_service_delete_project():
    """delete_project removes project and cascades."""
    service = DemoProjectService()
    # Create a project first
    project = await service.create_project(1, "To Delete", "MSc", "Business")
    # Delete it
    deleted = await service.delete_project(1, project.id)
    assert deleted is True
    # Verify it's gone
    result = await service.get_project(1, project.id)
    assert result is None


@pytest.mark.asyncio
async def test_demo_document_service_list_documents():
    """list_documents returns documents for a project."""
    service = DemoDocumentService()
    docs = await service.list_documents(1, 1)
    assert isinstance(docs, list)
    assert all(isinstance(d, DocumentView) for d in docs)


@pytest.mark.asyncio
async def test_demo_document_service_get_document():
    """get_document returns document by ID for owner."""
    service = DemoDocumentService()
    doc = await service.get_document(1, 1)
    assert doc is not None
    assert isinstance(doc, DocumentView)


@pytest.mark.asyncio
async def test_demo_document_service_create_document():
    """create_document creates a new document version."""
    service = DemoDocumentService()
    doc = await service.create_document(1, 1, "test.docx")
    assert isinstance(doc, DocumentView)
    assert doc.file_name == "test.docx"
    assert doc.version_no >= 1


@pytest.mark.asyncio
async def test_demo_document_service_get_outline():
    """get_outline returns sections for a document."""
    service = DemoDocumentService()
    sections = await service.get_outline(1, 1)
    assert isinstance(sections, list)
    assert len(sections) > 0
    assert all(isinstance(s, SectionView) for s in sections)


@pytest.mark.asyncio
async def test_demo_document_service_update_outline():
    """update_outline accepts corrections (demo: returns existing)."""
    service = DemoDocumentService()
    sections = await service.update_outline(1, 1, [{"id": 1, "title": "Corrected"}])
    assert isinstance(sections, list)


@pytest.mark.asyncio
async def test_demo_document_service_start_analysis():
    """start_analysis creates a job and returns JobStatusView."""
    service = DemoDocumentService()
    job = await service.start_analysis(1, 1)
    assert isinstance(job, JobStatusView)
    assert job.status == "queued"
    assert job.document_id == 1


@pytest.mark.asyncio
async def test_demo_document_service_get_job_status():
    """get_job_status returns job by ID."""
    service = DemoDocumentService()
    job = await service.start_analysis(1, 1)
    retrieved = await service.get_job_status(1, job.id)
    assert retrieved is not None
    assert retrieved.id == job.id


@pytest.mark.asyncio
async def test_demo_report_service_get_report():
    """get_report returns ReportView with findings and filters."""
    service = DemoReportService()
    report = await service.get_report(1, 1, {})
    assert isinstance(report, ReportView)
    assert report.document_id == 1
    assert isinstance(report.findings, list)
    assert "high" in report.summary
    assert "medium" in report.summary
    assert "low" in report.summary
    assert "reasons" in report.summary


@pytest.mark.asyncio
async def test_demo_report_service_get_report_with_filters():
    """get_report applies category, severity, status filters."""
    service = DemoReportService()
    report = await service.get_report(1, 1, {"category": "Objectives", "severity": "high", "status": "open"})
    assert isinstance(report, ReportView)
    for finding in report.findings:
        assert finding.category == "Objectives"
        assert finding.severity == "high"
        assert finding.status == "open"


@pytest.mark.asyncio
async def test_demo_report_service_update_finding_status():
    """update_finding_status updates finding status and note."""
    service = DemoReportService()
    # Get a finding first
    report = await service.get_report(1, 1, {})
    assert len(report.findings) > 0
    finding_id = report.findings[0].id
    
    updated = await service.update_finding_status(1, finding_id, "acknowledged", "My note")
    assert updated.status == "acknowledged"
    assert updated.user_note == "My note"


@pytest.mark.asyncio
async def test_demo_compare_service_compare_versions():
    """compare_versions returns CompareView with new/persisting/resolved."""
    service = DemoCompareService()
    compare = await service.compare_versions(1, 1, 1, 2)
    assert isinstance(compare, CompareView)
    assert compare.project_id == 1
    assert compare.from_version == 1
    assert compare.to_version == 2
    assert isinstance(compare.new_findings, list)
    assert isinstance(compare.persisting_findings, list)
    assert isinstance(compare.resolved_findings, list)


@pytest.mark.asyncio
async def test_demo_quota_service_check_quota():
    """check_quota always returns True in demo."""
    service = DemoQuotaService()
    assert await service.check_quota(1) is True


@pytest.mark.asyncio
async def test_demo_quota_service_consume_quota():
    """consume_quota does nothing in demo."""
    service = DemoQuotaService()
    await service.consume_quota(1)  # Should not raise


@pytest.mark.asyncio
async def test_demo_retention_service_run_retention():
    """run_retention returns 0 in demo."""
    service = DemoRetentionService()
    count = await service.run_retention()
    assert count == 0


def test_demo_services_no_suggested_text_fields():
    """Demo services and data contain no 'suggested_text' fields anywhere."""
    # Check FindingView schema
    finding_fields = FindingView.model_fields.keys()
    assert "suggested_text" not in finding_fields
    assert "suggested_fix" not in finding_fields
    assert "rewrite" not in finding_fields
    assert "correction" not in finding_fields
    
    # Check ReportView schema
    report_fields = ReportView.model_fields.keys()
    assert "suggested_text" not in report_fields
    
    # Check CompareView schema
    compare_fields = CompareView.model_fields.keys()
    assert "suggested_text" not in compare_fields


def test_demo_data_no_suggested_text():
    """Demo data contains no suggested_text in findings."""
    from app.demo.demo_data import get_state
    state = get_state(1)
    for findings in state.findings.values():
        for finding in findings:
            # FindingView doesn't have suggested_text field
            assert not hasattr(finding, "suggested_text")
            assert not hasattr(finding, "suggested_fix")
            assert not hasattr(finding, "rewrite")
            assert not hasattr(finding, "correction")
