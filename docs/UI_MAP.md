# Page → URL → Purpose → Service Methods

## Public Pages
| Page | URL | Purpose | Service Methods |
|------|-----|---------|-----------------|
| Landing | GET / | Public landing page with hero, how-it-works, who-it's-for | None |
| Health | GET /health | Health check for monitoring | None |
| Login | GET /login | Dev login page (user picker) | None |
| Dev Login | POST /dev-login | Authenticate as demo user (dev only) | None |
| Logout | POST /logout | Clear session cookie | None |

## Projects
| Page | URL | Purpose | Service Methods |
|------|-----|---------|-----------------|
| Projects List | GET /projects | List user's projects, create form | ProjectService.list_projects, ProjectService.create_project |
| Create Project | POST /projects | Create new project | ProjectService.create_project |
| Project Detail | GET /projects/{id} | Show project with version list, upload form | ProjectService.get_project |
| Delete Project | POST /projects/{id}/delete | Delete project (cascades) | ProjectService.delete_project |
| Upload Document | POST /projects/{id}/upload | Upload new DOCX version | DocumentService.create_document_from_upload (demo) |

## Document Analysis
| Page | URL | Purpose | Service Methods |
|------|-----|---------|-----------------|
| Outline | GET /documents/{id}/outline | Show detected sections with correction fields | DocumentService.get_outline |
| Update Outline | POST /documents/{id}/outline | Apply user corrections to section titles | DocumentService.update_outline |
| **Ledger (NEW)** | **GET /documents/{id}/ledger** | **Show extracted ledger with spine (read-only)** | **DocumentService.get_ledger** |
| Start Analysis | POST /documents/{id}/analyze | Check quota, create job, redirect to progress | DocumentService.analyze |
| Progress | GET /documents/{id}/progress | Show 7-stage checklist with polling | DocumentService.get_progress |
| Job Status API | GET /jobs/{id}/status | JSON status for polling (queued/running/completed/failed) | DocumentService.get_job_status |

## Report & Compare
| Page | URL | Purpose | Service Methods |
|------|-----|---------|-----------------|
| Report | GET /documents/{id}/report | Summary cards, filterable findings list | DocumentService.get_report |
| Finding Action | POST /findings/{id}/action | Acknowledge/Dispute/Dismiss finding | FindingService.update_status (TBD) |
| Compare | GET /projects/{id}/compare?from=&to= | Version diff: New, Still open, Resolved | CompareService.compare_versions (TBD) |

## Service Contracts (app/services/contracts.py)
- **ProjectService**: list_projects, get_project, create_project, delete_project
- **DocumentService**: get_document, get_outline, update_outline, get_ledger, analyze, get_progress, get_job_status, get_report
- **AnalysisService**: (B3) run_pipeline_stages
- **ReportService**: (B4) get_report_data, update_finding_status
- **CompareService**: (B5) compare_versions
- **QuotaService**: (B2) check_quota, increment_quota
- **RetentionService**: (B6) cleanup_expired
