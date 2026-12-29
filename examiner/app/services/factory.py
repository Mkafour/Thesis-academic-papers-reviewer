# Phase UI-1: Chooses demo or real implementation per area; enforces demo guard
from __future__ import annotations

from typing import Optional
from app.config import settings
from app.services.contracts import (
    ProjectService, DocumentService, AnalysisService,
    ReportService, CompareService, QuotaService, RetentionService, VivaService
)


class DemoGuardError(RuntimeError):
    """Raised when demo services are active in non-development environment."""
    pass


class ServiceFactory:
    """
    Central factory for service instances.
    In UI phases, returns demo implementations.
    In backend phases, swapped for real implementations one area at a time.
    """

    _project_service: Optional[ProjectService] = None
    _document_service: Optional[DocumentService] = None
    _analysis_service: Optional[AnalysisService] = None
    _report_service: Optional[ReportService] = None
    _compare_service: Optional[CompareService] = None
    _viva_service: Optional[VivaService] = None
    _quota_service: Optional[QuotaService] = None
    _retention_service: Optional[RetentionService] = None

    # Track which areas are using demo implementations
    _demo_areas: set[str] = set()

    @classmethod
    def check_demo_guard(cls) -> None:
        """
        Called at startup. If ENV != development and any demo service is active, refuse to start.
        """
        # Services are created lazily, so resolve them all before checking
        for area in ("project", "document", "analysis", "report",
                     "compare", "quota", "retention", "viva"):
            getattr(cls, f"{area}_service")()

        if not settings.is_development and cls._demo_areas:
            raise DemoGuardError(
                f"Demo services active in non-development environment: {sorted(cls._demo_areas)}. "
                "Set ENV=development or replace demo services with real implementations."
            )

    @classmethod
    def _mark_demo(cls, area: str) -> None:
        cls._demo_areas.add(area)

    @classmethod
    def _mark_real(cls, area: str) -> None:
        cls._demo_areas.discard(area)

    # --- Project Service ---
    @classmethod
    def project_service(cls) -> ProjectService:
        if cls._project_service is None:
            from app.demo.demo_services import DemoProjectService
            cls._project_service = DemoProjectService()
            cls._mark_demo("project")
        return cls._project_service

    @classmethod
    def set_project_service(cls, service: ProjectService) -> None:
        cls._project_service = service
        cls._mark_real("project")

    # --- Document Service ---
    @classmethod
    def document_service(cls) -> DocumentService:
        if cls._document_service is None:
            from app.demo.demo_services import DemoDocumentService
            cls._document_service = DemoDocumentService()
            cls._mark_demo("document")
        return cls._document_service

    @classmethod
    def set_document_service(cls, service: DocumentService) -> None:
        cls._document_service = service
        cls._mark_real("document")

    # --- Analysis Service ---
    @classmethod
    def analysis_service(cls) -> AnalysisService:
        if cls._analysis_service is None:
            from app.demo.demo_services import DemoAnalysisService
            cls._analysis_service = DemoAnalysisService()
            cls._mark_demo("analysis")
        return cls._analysis_service

    @classmethod
    def set_analysis_service(cls, service: AnalysisService) -> None:
        cls._analysis_service = service
        cls._mark_real("analysis")

    # --- Report Service ---
    @classmethod
    def report_service(cls) -> ReportService:
        if cls._report_service is None:
            from app.demo.demo_services import DemoReportService
            cls._report_service = DemoReportService()
            cls._mark_demo("report")
        return cls._report_service

    @classmethod
    def set_report_service(cls, service: ReportService) -> None:
        cls._report_service = service
        cls._mark_real("report")

    # --- Compare Service ---
    @classmethod
    def compare_service(cls) -> CompareService:
        if cls._compare_service is None:
            from app.demo.demo_services import DemoCompareService
            cls._compare_service = DemoCompareService()
            cls._mark_demo("compare")
        return cls._compare_service

    @classmethod
    def set_compare_service(cls, service: CompareService) -> None:
        cls._compare_service = service
        cls._mark_real("compare")

    # --- Quota Service ---
    @classmethod
    def quota_service(cls) -> QuotaService:
        if cls._quota_service is None:
            from app.demo.demo_services import DemoQuotaService
            cls._quota_service = DemoQuotaService()
            cls._mark_demo("quota")
        return cls._quota_service

    @classmethod
    def set_quota_service(cls, service: QuotaService) -> None:
        cls._quota_service = service
        cls._mark_real("quota")

    # --- Retention Service ---
    @classmethod
    def retention_service(cls) -> RetentionService:
        if cls._retention_service is None:
            from app.demo.demo_services import DemoRetentionService
            cls._retention_service = DemoRetentionService()
            cls._mark_demo("retention")
        return cls._retention_service

    @classmethod
    def set_retention_service(cls, service: RetentionService) -> None:
        cls._retention_service = service
        cls._mark_real("retention")

    # --- Viva Service ---
    @classmethod
    def viva_service(cls) -> VivaService:
        if cls._viva_service is None:
            from app.demo.demo_services import DemoVivaService
            cls._viva_service = DemoVivaService()
            cls._mark_demo("viva")
        return cls._viva_service

    @classmethod
    def set_viva_service(cls, service: VivaService) -> None:
        cls._viva_service = service
        cls._mark_real("viva")

    @classmethod
    def demo_banner_active(cls, areas: "set[str] | None" = None) -> bool:
        """True if any demo service is active. Pass `areas` to check only the areas a particular
        page actually uses, so a demo-backed area used by some other action (e.g. the audit-run
        quota check) doesn't make every other, fully-real page show the banner too."""
        if areas is None:
            return bool(cls._demo_areas)
        return bool(cls._demo_areas & areas)

    @classmethod
    def demo_areas(cls) -> set[str]:
        """Returns the set of areas currently using demo implementations."""
        return cls._demo_areas.copy()
