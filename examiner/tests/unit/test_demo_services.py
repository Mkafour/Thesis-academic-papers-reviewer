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
from app.demo.demo_data import _DEMO_STATES, get_state
from app.schemas import (
    ProjectView, DocumentView, SectionView, JobStatusView,
    FindingView, ReportView, CompareView
)

ALICE = "11111111-1111-1111-1111-111111111111"


def pid() -> str:
    """ID of Alice's seeded project (IDs are random UUIDs, so look it up)."""
    return next(iter(get_state(ALICE).projects))


def did() -> str:
    """ID of Alice's seeded document."""
    return next(iter(get_state(ALICE).documents))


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
    assert isinstance(DemoProjectService(), ProjectService)


def test_demo_document_service_implements_protocol():
    assert isinstance(DemoDocumentService(), DocumentService)


def test_demo_analysis_service_implements_protocol():
    assert isinstance(DemoAnalysisService(), AnalysisService)


def test_demo_report_service_implements_protocol():
    assert isinstance(DemoReportService(), ReportService)


def test_demo_compare_service_implements_protocol():
    assert isinstance(DemoCompareService(), CompareService)


def test_demo_quota_service_implements_protocol():
    assert isinstance(DemoQuotaService(), QuotaService)


def test_demo_retention_service_implements_protocol():
    assert isinstance(DemoRetentionService(), RetentionService)


@pytest.mark.asyncio
async def test_demo_project_service_list_projects():
    """list_projects returns the user's projects."""
    projects = await DemoProjectService().list_projects(ALICE)
    assert isinstance(projects, list)
    assert len(projects) >= 1
    assert all(isinstance(p, ProjectView) for p in projects)
    assert all(isinstance(p.id, str) and len(p.id) == 36 for p in projects)


@pytest.mark.asyncio
async def test_demo_project_service_get_project():
    """get_project returns the project for its owner."""
    project = await DemoProjectService().get_project(ALICE, pid())
    assert isinstance(project, ProjectView)
    assert project.id == pid()


@pytest.mark.asyncio
async def test_demo_project_service_get_project_not_found():
    assert await DemoProjectService().get_project(ALICE, "999") is None


@pytest.mark.asyncio
async def test_demo_project_service_create_project():
    project = await DemoProjectService().create_project(ALICE, "New Project", "MSc", "Business")
    assert isinstance(project, ProjectView)
    assert project.title == "New Project"
    assert project.level == "MSc"
    assert project.discipline == "Business"
    assert len(project.id) == 36


@pytest.mark.asyncio
async def test_demo_project_service_delete_project():
    service = DemoProjectService()
    project = await service.create_project(ALICE, "To Delete", "MSc", "Business")
    assert await service.delete_project(ALICE, project.id) is True
    assert await service.get_project(ALICE, project.id) is None


@pytest.mark.asyncio
async def test_demo_document_service_list_documents():
    docs = await DemoDocumentService().list_documents(ALICE, pid())
    assert isinstance(docs, list)
    assert len(docs) >= 1
    assert all(isinstance(d, DocumentView) for d in docs)


@pytest.mark.asyncio
async def test_demo_document_service_get_document():
    doc = await DemoDocumentService().get_document(ALICE, did())
    assert isinstance(doc, DocumentView)
    assert doc.id == did()


@pytest.mark.asyncio
async def test_demo_document_service_create_document():
    doc = await DemoDocumentService().create_document(ALICE, pid(), "test.docx")
    assert isinstance(doc, DocumentView)
    assert doc.project_id == pid()
    assert doc.version_no >= 1


@pytest.mark.asyncio
async def test_demo_document_service_get_outline():
    sections = await DemoDocumentService().get_outline(ALICE, did())
    assert isinstance(sections, list)
    assert len(sections) > 0
    assert all(isinstance(s, SectionView) for s in sections)


@pytest.mark.asyncio
async def test_demo_document_service_update_outline():
    """update_outline accepts corrections (demo: returns existing)."""
    sections = await DemoDocumentService().update_outline(ALICE, did(), [{"id": "x", "title": "Corrected"}])
    assert isinstance(sections, list)


@pytest.mark.asyncio
async def test_demo_document_service_start_analysis():
    job = await DemoDocumentService().start_analysis(ALICE, did())
    assert isinstance(job, JobStatusView)
    assert job.status == "queued"
    assert job.document_id == did()


@pytest.mark.asyncio
async def test_demo_document_service_get_job_status():
    service = DemoDocumentService()
    job = await service.start_analysis(ALICE, did())
    retrieved = await service.get_job_status(ALICE, job.id)
    assert retrieved is not None
    assert retrieved.id == job.id


@pytest.mark.asyncio
async def test_demo_report_service_get_report():
    report = await DemoReportService().get_report(ALICE, did(), {})
    assert isinstance(report, ReportView)
    assert report.document_id == did()
    assert isinstance(report.findings, list)
    for key in ("high", "medium", "low", "reasons"):
        assert key in report.summary


@pytest.mark.asyncio
async def test_demo_report_service_get_report_with_filters():
    report = await DemoReportService().get_report(
        ALICE, did(), {"category": "Objectives", "severity": "high", "status": "open"}
    )
    assert isinstance(report, ReportView)
    for finding in report.findings:
        assert finding.category == "Objectives"
        assert finding.severity == "high"
        assert finding.status == "open"


@pytest.mark.asyncio
async def test_demo_report_service_update_finding_status():
    service = DemoReportService()
    report = await service.get_report(ALICE, did(), {})
    assert len(report.findings) > 0
    updated = await service.update_finding_status(ALICE, report.findings[0].id, "acknowledged", "My note")
    assert updated.status == "acknowledged"
    assert updated.user_note == "My note"


@pytest.mark.asyncio
async def test_demo_compare_service_compare_versions():
    """compare_versions returns new/persisting/resolved (needs a v2 first)."""
    await DemoDocumentService().create_document(ALICE, pid(), "v2.docx")
    compare = await DemoCompareService().compare_versions(ALICE, pid(), 1, 2)
    assert isinstance(compare, CompareView)
    assert compare.project_id == pid()
    assert compare.from_version == 1
    assert compare.to_version == 2
    assert isinstance(compare.new_findings, list)
    assert isinstance(compare.persisting_findings, list)
    assert isinstance(compare.resolved_findings, list)


@pytest.mark.asyncio
async def test_demo_quota_service_check_quota():
    assert await DemoQuotaService().check_quota(ALICE) is True


@pytest.mark.asyncio
async def test_demo_quota_service_consume_quota():
    await DemoQuotaService().consume_quota(ALICE)  # should not raise


@pytest.mark.asyncio
async def test_demo_retention_service_run_retention():
    assert await DemoRetentionService().run_retention() == 0


def test_demo_services_no_suggested_text_fields():
    """Schemas contain no suggested-text fields: the tool gives feedback, not rewrites."""
    finding_fields = FindingView.model_fields.keys()
    for name in ("suggested_text", "suggested_fix", "rewrite", "correction"):
        assert name not in finding_fields
    assert "suggested_text" not in ReportView.model_fields.keys()
    assert "suggested_text" not in CompareView.model_fields.keys()


def test_demo_data_no_suggested_text():
    state = get_state(ALICE)
    for findings in state.findings.values():
        for finding in findings:
            for name in ("suggested_text", "suggested_fix", "rewrite", "correction"):
                assert not hasattr(finding, name)
