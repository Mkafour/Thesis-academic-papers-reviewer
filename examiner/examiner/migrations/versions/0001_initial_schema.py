# Phase B1: Initial schema migration
"""Initial schema

Revision ID: 0001
Revises: 
Create Date: 2024-01-15 10:00:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

# revision identifiers, used by Alembic.
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Users table
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('email', sa.String(255), nullable=False),
        sa.Column('display_name', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email'),
    )
    op.create_index('ix_users_email', 'users', ['email'], unique=True)

    # Projects table
    op.create_table(
        'projects',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('level', sa.String(10), nullable=False),
        sa.Column('discipline', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_projects_owner_id', 'projects', ['owner_id'])
    op.create_index('ix_projects_created_at', 'projects', ['created_at'])

    # Documents table
    op.create_table(
        'documents',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('project_id', sa.String(36), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('version_no', sa.Integer(), nullable=False),
        sa.Column('storage_key', sa.String(36), nullable=False),
        sa.Column('file_hash', sa.String(64), nullable=False),
        sa.Column('previous_version_id', sa.String(36), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='uploaded'),
        sa.Column('images_not_analysed', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('equations_not_analysed', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('text_char_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['previous_version_id'], ['documents.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'version_no', name='uq_project_version'),
        sa.UniqueConstraint('storage_key'),
    )
    op.create_index('ix_documents_project_id', 'documents', ['project_id'])
    op.create_index('ix_documents_owner_id', 'documents', ['owner_id'])
    op.create_index('ix_documents_storage_key', 'documents', ['storage_key'], unique=True)
    op.create_index('ix_documents_project_status', 'documents', ['project_id', 'status'])

    # Sections table
    op.create_table(
        'sections',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('document_id', sa.String(36), nullable=False),
        sa.Column('parent_id', sa.String(36), nullable=True),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('order', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('text_hash', sa.String(64), nullable=False),
        sa.Column('stable_key', sa.String(100), nullable=False),
        sa.Column('page_start', sa.Integer(), nullable=True),
        sa.Column('page_end', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['parent_id'], ['sections.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_id', 'stable_key', name='uq_document_stable_key'),
    )
    op.create_index('ix_sections_document_id', 'sections', ['document_id'])
    op.create_index('ix_sections_parent_id', 'sections', ['parent_id'])
    op.create_index('ix_sections_stable_key', 'sections', ['stable_key'])
    op.create_index('ix_sections_document_parent_order', 'sections', ['document_id', 'parent_id', 'order'])

    # Ledger items table
    op.create_table(
        'ledger_items',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('document_id', sa.String(36), nullable=False),
        sa.Column('section_id', sa.String(36), nullable=False),
        sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('label', sa.String(100), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('normalised_value', sa.String(500), nullable=False),
        sa.Column('canonical_value', sa.String(500), nullable=False),
        sa.Column('source_hash', sa.String(64), nullable=False),
        sa.Column('extractor_version', sa.String(20), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['sections.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ledger_items_document_id', 'ledger_items', ['document_id'])
    op.create_index('ix_ledger_items_section_id', 'ledger_items', ['section_id'])
    op.create_index('ix_ledger_items_kind', 'ledger_items', ['kind'])
    op.create_index('ix_ledger_items_document_kind', 'ledger_items', ['document_id', 'kind'])
    op.create_index('ix_ledger_items_canonical', 'ledger_items', ['canonical_value'])

    # Ledger links table
    op.create_table(
        'ledger_links',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('from_item_id', sa.String(36), nullable=False),
        sa.Column('to_item_id', sa.String(36), nullable=False),
        sa.Column('relation', sa.String(50), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(['from_item_id'], ['ledger_items.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['to_item_id'], ['ledger_items.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('from_item_id', 'to_item_id', 'relation', name='uq_ledger_link'),
    )
    op.create_index('ix_ledger_links_from_item', 'ledger_links', ['from_item_id'])
    op.create_index('ix_ledger_links_to_item', 'ledger_links', ['to_item_id'])

    # Reference entries table
    op.create_table(
        'reference_entries',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('document_id', sa.String(36), nullable=False),
        sa.Column('raw_text', sa.Text(), nullable=False),
        sa.Column('parsed_authors', sa.Text(), nullable=True),
        sa.Column('parsed_year', sa.Integer(), nullable=True),
        sa.Column('parsed_title', sa.String(500), nullable=True),
        sa.Column('parsed_venue', sa.String(500), nullable=True),
        sa.Column('parsed_doi', sa.String(100), nullable=True),
        sa.Column('position_in_list', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_reference_entries_document_id', 'reference_entries', ['document_id'])
    op.create_index('ix_reference_entries_document_year', 'reference_entries', ['document_id', 'parsed_year'])

    # Citations table
    op.create_table(
        'citations',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('document_id', sa.String(36), nullable=False),
        sa.Column('section_id', sa.String(36), nullable=False),
        sa.Column('reference_entry_id', sa.String(36), nullable=True),
        sa.Column('raw_text', sa.String(200), nullable=False),
        sa.Column('position_in_text', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['reference_entry_id'], ['reference_entries.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['section_id'], ['sections.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_citations_document_id', 'citations', ['document_id'])
    op.create_index('ix_citations_section_id', 'citations', ['section_id'])
    op.create_index('ix_citations_reference_entry_id', 'citations', ['reference_entry_id'])
    op.create_index('ix_citations_document_section', 'citations', ['document_id', 'section_id'])

    # Findings table
    op.create_table(
        'findings',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('document_id', sa.String(36), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('category', sa.String(20), nullable=False),
        sa.Column('type', sa.String(50), nullable=False),
        sa.Column('severity', sa.String(10), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='open'),
        sa.Column('explanation', sa.Text(), nullable=False),
        sa.Column('evidence', sa.JSON(), nullable=False),
        sa.Column('examiner_question', sa.Text(), nullable=False),
        sa.Column('prompt_version', sa.String(20), nullable=False),
        sa.Column('model', sa.String(50), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('first_seen_document_id', sa.String(36), nullable=False),
        sa.Column('resolved_in_document_id', sa.String(36), nullable=True),
        sa.Column('user_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['first_seen_document_id'], ['documents.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['resolved_in_document_id'], ['documents.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_findings_document_id', 'findings', ['document_id'])
    op.create_index('ix_findings_owner_id', 'findings', ['owner_id'])
    op.create_index('ix_findings_category', 'findings', ['category'])
    op.create_index('ix_findings_type', 'findings', ['type'])
    op.create_index('ix_findings_severity', 'findings', ['severity'])
    op.create_index('ix_findings_status', 'findings', ['status'])
    op.create_index('ix_findings_fingerprint', 'findings', ['fingerprint'])
    op.create_index('ix_findings_document_status', 'findings', ['document_id', 'status'])

    # Finding dependencies table
    op.create_table(
        'finding_dependencies',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('finding_id', sa.String(36), nullable=False),
        sa.Column('ledger_item_id', sa.String(36), nullable=False),
        sa.Column('section_id', sa.String(36), nullable=False),
        sa.Column('indexed', sa.Boolean(), nullable=False, server_default='1'),
        sa.ForeignKeyConstraint(['finding_id'], ['findings.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['ledger_item_id'], ['ledger_items.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['sections.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('finding_id', 'ledger_item_id', 'section_id', name='uq_finding_dependency'),
    )
    op.create_index('ix_finding_dependencies_finding_id', 'finding_dependencies', ['finding_id'])
    op.create_index('ix_finding_dependencies_ledger_item_id', 'finding_dependencies', ['ledger_item_id'])
    op.create_index('ix_finding_dependencies_section_id', 'finding_dependencies', ['section_id'])

    # Jobs table
    op.create_table(
        'jobs',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('type', sa.String(30), nullable=False, server_default='audit'),
        sa.Column('document_id', sa.String(36), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='queued'),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('queued_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('heartbeat_at', sa.DateTime(), nullable=True),
        sa.Column('locked_at', sa.DateTime(), nullable=True),
        sa.Column('error_code', sa.String(50), nullable=True),
        sa.Column('input_hash', sa.String(64), nullable=False),
        sa.Column('stage_progress', sa.JSON(), nullable=False),
        sa.Column('section_progress', sa.JSON(), nullable=False),
        sa.Column('llm_call_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_jobs_document_id', 'jobs', ['document_id'])
    op.create_index('ix_jobs_owner_id', 'jobs', ['owner_id'])
    op.create_index('ix_jobs_status', 'jobs', ['status'])
    op.create_index('ix_jobs_owner_status', 'jobs', ['owner_id', 'status'])
    op.create_index('ix_jobs_status_queued_at', 'jobs', ['status', 'queued_at'])

    # Stage cache table
    op.create_table(
        'stage_cache',
        sa.Column('cache_key', sa.String(128), nullable=False),
        sa.Column('output', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('last_accessed', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('hit_count', sa.Integer(), nullable=False, server_default='0'),
        sa.PrimaryKeyConstraint('cache_key'),
    )
    op.create_index('ix_stage_cache_last_accessed', 'stage_cache', ['last_accessed'])

    # LLM calls table
    op.create_table(
        'llm_calls',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('job_id', sa.String(36), nullable=False),
        sa.Column('stage', sa.String(30), nullable=False),
        sa.Column('tier', sa.String(10), nullable=False),
        sa.Column('model', sa.String(50), nullable=False),
        sa.Column('prompt_version', sa.String(20), nullable=False),
        sa.Column('tokens_in', sa.Integer(), nullable=False),
        sa.Column('tokens_out', sa.Integer(), nullable=False),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('cost_usd', sa.Float(), nullable=False, server_default='0.0'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_llm_calls_job_id', 'llm_calls', ['job_id'])
    op.create_index('ix_llm_calls_job_stage', 'llm_calls', ['job_id', 'stage'])

    # Audit log table
    op.create_table(
        'audit_log',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('actor', sa.String(100), nullable=False),
        sa.Column('action', sa.String(50), nullable=False),
        sa.Column('object', sa.String(100), nullable=False),
        sa.Column('object_id', sa.String(36), nullable=False),
        sa.Column('timestamp', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_audit_log_actor_timestamp', 'audit_log', ['actor', 'timestamp'])
    op.create_index('ix_audit_log_object_object_id', 'audit_log', ['object', 'object_id'])

    # Spines table
    op.create_table(
        'spines',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('document_id', sa.String(36), nullable=False),
        sa.Column('research_questions', sa.JSON(), nullable=False),
        sa.Column('objectives', sa.JSON(), nullable=False),
        sa.Column('design', sa.Text(), nullable=False),
        sa.Column('sampling', sa.Text(), nullable=False),
        sa.Column('sample_size', sa.Text(), nullable=False),
        sa.Column('key_findings', sa.JSON(), nullable=False),
        sa.Column('conclusions', sa.JSON(), nullable=False),
        sa.Column('recommendations', sa.JSON(), nullable=False),
        sa.Column('limitations', sa.JSON(), nullable=False),
        sa.Column('token_count', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_id'),
    )
    op.create_index('ix_spines_document_id', 'spines', ['document_id'], unique=True)


def downgrade() -> None:
    op.drop_table('spines')
    op.drop_table('audit_log')
    op.drop_table('llm_calls')
    op.drop_table('stage_cache')
    op.drop_table('jobs')
    op.drop_table('finding_dependencies')
    op.drop_table('findings')
    op.drop_table('citations')
    op.drop_table('reference_entries')
    op.drop_table('ledger_links')
    op.drop_table('ledger_items')
    op.drop_table('sections')
    op.drop_table('documents')
    op.drop_table('projects')
    op.drop_table('users')
