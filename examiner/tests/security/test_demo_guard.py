# Phase UI-1: App refuses start if demo services active and ENV != development
from __future__ import annotations

import os
import pytest
from unittest.mock import patch

from app.services.factory import ServiceFactory, DemoGuardError
from app.demo.demo_services import DemoProjectService


def test_demo_guard_allows_development_env():
    """Demo guard should allow startup when ENV=development."""
    with patch.dict(os.environ, {"ENV": "development"}, clear=False):
        # Reset factory state
        ServiceFactory._demo_areas.clear()
        ServiceFactory._project_service = DemoProjectService()
        ServiceFactory._demo_areas.add("project")
        
        # Should not raise
        ServiceFactory.check_demo_guard()


def test_demo_guard_blocks_production_env():
    """Demo guard should refuse startup when ENV != development and demo services active."""
    with patch.dict(os.environ, {"ENV": "production"}, clear=False):
        # Reset factory state
        ServiceFactory._demo_areas.clear()
        ServiceFactory._project_service = DemoProjectService()
        ServiceFactory._demo_areas.add("project")
        
        with pytest.raises(DemoGuardError) as exc_info:
            ServiceFactory.check_demo_guard()
        
        assert "Demo services active in non-development environment" in str(exc_info.value)
        assert "project" in str(exc_info.value)


def test_demo_guard_allows_production_when_no_demo_services():
    """Demo guard should allow production when no demo services are active."""
    with patch.dict(os.environ, {"ENV": "production"}, clear=False):
        # Reset factory state - no demo services
        ServiceFactory._demo_areas.clear()
        ServiceFactory._project_service = None
        
        # Should not raise
        ServiceFactory.check_demo_guard()
