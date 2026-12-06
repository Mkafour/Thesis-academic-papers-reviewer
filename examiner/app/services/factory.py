"""
Service factory with demo guard.

Chooses between demo and real service implementations based on ENV.
Refuses to start if demo services are active in non-development environments.
"""

import os
from typing import Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.services.contracts import (
    ProjectService, DocumentService, AnalysisService, ReportService,
    CompareService, QuotaService, RetentionService
)
from app.demo.demo_services import (
    DemoProjectService, DemoDocumentService, DemoAnalysisService,
    DemoReportService, DemoCompareService, DemoQuotaService, DemoRetentionService
)
from app.services.project_service import RealProjectService
from app.services.document_service import RealDocumentService


class ServiceFactory:
    """
    Factory for creating service instances.

    In development: can use demo or real services (controlled by USE_DEMO_SERVICES env var).
    In production: ONLY real services allowed; startup fails if demo services requested.
    """

    def __init__(self, db: Optional[Session] = None, user_id: Optional[str] = None):
        self.db = db
        self.user_id = user_id
        self._use_demo = self._determine_demo_mode()

    def _determine_demo_mode(self) -> bool:
        """Determine if demo services should be used."""
        # Explicit env var override
        use_demo_env = os.getenv("USE_DEMO_SERVICES", "").lower()
        if use_demo_env in ("true", "1", "yes"):
            if not settings.is_development:
                raise RuntimeError(
                    "DEMO GUARD: USE_DEMO_SERVICES=true but ENV is not 'development'. "
                    "Demo services are forbidden in non-development environments."
                )
            return True

        # Default: demo in development, real otherwise
        if settings.is_development:
            return True

        return False

    @property
    def use_demo(self) -> bool:
        return self._use_demo

    def get_project_service(self) -> ProjectService:
        if self._use_demo:
            return DemoProjectService(self.user_id or "demo-user")
        if not self.db or not self.user_id:
            raise RuntimeError("Real ProjectService requires database session and user_id")
        return RealProjectService(self.db, self.user_id)

    def get_document_service(self) -> DocumentService:
        if self._use_demo:
            return DemoDocumentService(self.user_id or "demo-user")
        if not self.db or not self.user_id:
            raise RuntimeError("Real DocumentService requires database session and user_id")
        return RealDocumentService(self.db, self.user_id)

    def get_analysis_service(self) -> AnalysisService:
        if self._use_demo:
            return DemoAnalysisService(self.user_id or "demo-user")
        # Real analysis service will be implemented in B3
        raise NotImplementedError("Real AnalysisService not yet implemented (B3)")

    def get_report_service(self) -> ReportService:
        if self._use_demo:
            return DemoReportService(self.user_id or "demo-user")
        raise NotImplementedError("Real ReportService not yet implemented (B4)")

    def get_compare_service(self) -> CompareService:
        if self._use_demo:
            return DemoCompareService(self.user_id or "demo-user")
        raise NotImplementedError("Real CompareService not yet implemented (B5)")

    def get_quota_service(self) -> QuotaService:
        if self._use_demo:
            return DemoQuotaService(self.user_id or "demo-user")
        raise NotImplementedError("Real QuotaService not yet implemented (B2)")

    def get_retention_service(self) -> RetentionService:
        if self._use_demo:
            return DemoRetentionService(self.user_id or "demo-user")
        raise NotImplementedError("Real RetentionService not yet implemented (B6)")


def create_service_factory(db: Optional[Session] = None, user_id: Optional[str] = None) -> ServiceFactory:
    """Create a service factory instance."""
    return ServiceFactory(db, user_id)
