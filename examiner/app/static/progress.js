// Phase UI-3: Vanilla JS for polling /jobs/{id}/status and updating checklist

/**
 * Progress polling for audit job stages.
 * Expects global variables: jobId, documentId, projectId
 */
let pollInterval = null;
const POLL_INTERVAL_MS = 2000;
const POLL_INTERVAL_QUEUED_MS = 5000; // Less frequent when queued
const MAX_POLL_DURATION_MS = 5 * 60 * 1000; // 5 minutes max
const startTime = Date.now();

const STAGE_ORDER = [
    'ingest',
    'segment',
    'extract_ledger',
    'rule_checks',
    'cross_check',
    'verify',
    'assemble_report'
];

const STAGE_LABELS = {
    ingest: 'Ingest — Parse DOCX, extract text, headings, references',
    segment: 'Segment — Split into chapters/sections, compute stable keys',
    extract_ledger: 'Extract Ledger — LLM extracts objectives, questions, methods, claims',
    rule_checks: 'Rule Checks — Deterministic checks (objectives, citations, certainty, design)',
    cross_check: 'Cross-Check — LLM alignment, contradictions, methods fit',
    verify: 'Verify — Verbatim quote validation against document text',
    assemble_report: 'Assemble Report — Rank findings, severity bands, final report'
};

function initProgressPolling(jobId, documentId, projectId) {
    console.log('Starting progress polling for job', jobId);
    pollJobStatus(jobId, documentId, projectId);
    pollInterval = setInterval(() => pollJobStatus(jobId, documentId, projectId), POLL_INTERVAL_MS);
    
    // Stop polling after max duration
    setTimeout(() => {
        if (pollInterval) {
            clearInterval(pollInterval);
            pollInterval = null;
            console.log('Max poll duration reached, stopping');
        }
    }, MAX_POLL_DURATION_MS);
}

async function pollJobStatus(jobId, documentId, projectId) {
    try {
        const response = await fetch(`/jobs/${jobId}/status`, {
            headers: {
                'Accept': 'application/json',
                'X-CSRF-Token': document.querySelector('input[name="csrf_token"]')?.value || ''
            },
            credentials: 'same-origin'
        });
        
        if (!response.ok) {
            if (response.status === 401 || response.status === 403) {
                // Session expired, redirect to login
                window.location.href = '/login';
                return;
            }
            throw new Error(`HTTP ${response.status}`);
        }
        
        const data = await response.json();
        updateUI(data, documentId, projectId);
        
        // Check if job is complete
        if (data.status === 'completed') {
            stopPolling();
            // Redirect to report page after a short delay
            setTimeout(() => {
                window.location.href = `/documents/${documentId}/report`;
            }, 1500);
        } else if (data.status === 'failed') {
            stopPolling();
            showFailure(data.error_code || 'Audit failed');
        } else if (data.status === 'queued') {
            // Switch to queued polling interval
            if (pollInterval) {
                clearInterval(pollInterval);
                pollInterval = setInterval(() => pollJobStatus(jobId, documentId, projectId), POLL_INTERVAL_QUEUED_MS);
            }
        } else if (data.status === 'running') {
            // Switch back to normal polling interval
            if (pollInterval) {
                clearInterval(pollInterval);
                pollInterval = setInterval(() => pollJobStatus(jobId, documentId, projectId), POLL_INTERVAL_MS);
            }
        }
    } catch (error) {
        console.error('Polling error:', error);
        // Don't stop polling on network errors, just retry
    }
}

function updateUI(jobData, documentId, projectId) {
    const status = jobData.status;
    const stageProgress = jobData.stage_progress || {};
    const currentStage = jobData.stage;
    const queuePosition = jobData.queue_position;
    const estimatedWait = jobData.estimated_wait_seconds;
    const sectionProgress = jobData.section_progress || {};
    
    // Handle queued state
    const queuedState = document.getElementById('queued-state');
    const stageChecklist = document.getElementById('stage-checklist');
    const sectionProgressEl = document.getElementById('section-progress');
    
    if (status === 'queued') {
        if (queuedState) {
            queuedState.style.display = 'block';
        }
        if (stageChecklist) {
            stageChecklist.style.display = 'none';
        }
        if (sectionProgressEl) {
            sectionProgressEl.style.display = 'none';
        }
        
        // Update queue position and estimated wait
        const queuePosEl = document.getElementById('queue-position');
        const estimatedWaitEl = document.getElementById('estimated-wait');
        const progressFillEl = document.getElementById('queued-progress-fill');
        
        if (queuePosEl && queuePosition !== undefined) {
            queuePosEl.textContent = queuePosition;
        }
        if (estimatedWaitEl && estimatedWait !== undefined) {
            const mins = Math.ceil(estimatedWait / 60);
            estimatedWaitEl.textContent = `${mins} minute${mins !== 1 ? 's' : ''}`;
        }
        if (progressFillEl && queuePosition !== undefined) {
            // Progress based on queue position (inverse - closer to 1 = more progress)
            const progress = Math.max(0, 100 - (queuePosition - 1) * 20);
            progressFillEl.style.width = `${progress}%`;
        }
        return;
    }
    
    // Running/completed state
    if (queuedState) {
        queuedState.style.display = 'none';
    }
    if (stageChecklist) {
        stageChecklist.style.display = 'block';
    }
    
    // Update stage checklist
    STAGE_ORDER.forEach((stageKey, index) => {
        const item = stageChecklist?.querySelector(`[data-stage="${stageKey}"]`);
        if (!item) return;
        
        const icon = item.querySelector('.stage-icon');
        const statusEl = item.querySelector('.stage-status');
        const progress = stageProgress[stageKey];
        
        // Remove all state classes
        item.classList.remove('pending', 'running', 'completed');
        icon.classList.remove('pending', 'running', 'completed');
        statusEl.classList.remove('pending', 'running', 'completed');
        
        if (progress === 'completed' || (currentStage !== stageKey && STAGE_ORDER.indexOf(currentStage) > index)) {
            // Completed
            item.classList.add('completed');
            icon.classList.add('completed');
            icon.textContent = '✓';
            statusEl.classList.add('completed');
            statusEl.textContent = 'Completed';
        } else if (currentStage === stageKey || progress === 'running') {
            // Currently running
            item.classList.add('running');
            icon.classList.add('running');
            icon.textContent = index + 1;
            statusEl.classList.add('running');
            statusEl.textContent = 'Running…';
            
            // Show section progress if available
            if (sectionProgressEl && sectionProgress.current !== undefined && sectionProgress.total !== undefined) {
                sectionProgressEl.style.display = 'block';
                document.getElementById('current-section-num').textContent = sectionProgress.current;
                document.getElementById('total-sections').textContent = sectionProgress.total;
                document.getElementById('current-section-name').textContent = sectionProgress.current_name || '—';
                const pct = sectionProgress.total > 0 ? (sectionProgress.current / sectionProgress.total) * 100 : 0;
                document.getElementById('section-progress-fill').style.width = `${pct}%`;
            }
        } else {
            // Pending
            item.classList.add('pending');
            icon.classList.add('pending');
            icon.textContent = index + 1;
            statusEl.classList.add('pending');
            statusEl.textContent = 'Pending';
        }
    });
}

function showFailure(errorCode) {
    const stageChecklist = document.getElementById('stage-checklist');
    const sectionProgressEl = document.getElementById('section-progress');
    const failureState = document.getElementById('failure-state');
    
    if (stageChecklist) stageChecklist.style.display = 'none';
    if (sectionProgressEl) sectionProgressEl.style.display = 'none';
    if (failureState) {
        failureState.style.display = 'block';
        
        const messages = {
            'not_enough_text': 'The document does not contain enough readable text for analysis. Please ensure your DOCX has extractable text content.',
            'parse_failed': 'Failed to parse the document. Please check the file is a valid DOCX.',
            'timeout': 'The audit timed out. Please try again with a smaller document.',
            'llm_error': 'An error occurred during analysis. Please try again later.',
        };
        
        document.getElementById('failure-title').textContent = 'Audit Failed';
        document.getElementById('failure-message').textContent = messages[errorCode] || `The audit could not be completed. Error: ${errorCode}`;
    }
}

function stopPolling() {
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }
}

// Export for potential module usage
if (typeof module !== 'undefined' && module.exports) {
    module.exports = { initProgressPolling, pollJobStatus, updateUI, stopPolling };
}
