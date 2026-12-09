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

const STAGE_STATES = ['pending', 'running', 'completed'];

const FAILURE_MESSAGES = {
    not_enough_text: 'The document does not contain enough readable text for analysis. Please ensure your DOCX has extractable text content.',
    parse_failed: 'Failed to parse the document. Please check the file is a valid DOCX.',
    timeout: 'The audit timed out. Please try again with a smaller document.',
    llm_error: 'An error occurred during analysis. Please try again later.'
};

function setPollingInterval(delayMs, jobId, documentId, projectId) {
    stopPolling();
    pollInterval = setInterval(() => pollJobStatus(jobId, documentId, projectId), delayMs);
}

function setElementsDisplay(ids, displayValue) {
    ids.forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.style.display = displayValue;
    });
}

function setStageVisualState(item, icon, statusEl, state, iconText, statusText) {
    [item, icon, statusEl].forEach((el) => {
        el.classList.remove(...STAGE_STATES);
        el.classList.add(state);
    });
    icon.textContent = iconText;
    statusEl.textContent = statusText;
}

function initProgressPolling(jobId, documentId, projectId) {
    console.log('Starting progress polling for job', jobId);
    pollJobStatus(jobId, documentId, projectId);
    setPollingInterval(POLL_INTERVAL_MS, jobId, documentId, projectId);

    // Stop polling after max duration
    setTimeout(() => {
        if (pollInterval) {
            stopPolling();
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
            setPollingInterval(POLL_INTERVAL_QUEUED_MS, jobId, documentId, projectId);
        } else if (data.status === 'running') {
            setPollingInterval(POLL_INTERVAL_MS, jobId, documentId, projectId);
        }
    } catch (error) {
        console.error('Polling error:', error);
        // Don't stop polling on network errors, just retry
    }
}

function updateSectionProgress(sectionProgress) {
    const sectionProgressEl = document.getElementById('section-progress');
    if (!sectionProgressEl || sectionProgress.current === undefined || sectionProgress.total === undefined) {
        return;
    }

    sectionProgressEl.style.display = 'block';
    document.getElementById('current-section-num').textContent = sectionProgress.current;
    document.getElementById('total-sections').textContent = sectionProgress.total;
    document.getElementById('current-section-name').textContent = sectionProgress.current_name || '—';

    const pct = sectionProgress.total > 0 ? (sectionProgress.current / sectionProgress.total) * 100 : 0;
    document.getElementById('section-progress-fill').style.width = `${pct}%`;
}

function updateUI(jobData, documentId, projectId) {
    const status = jobData.status;
    const stageProgress = jobData.stage_progress || {};
    const currentStage = jobData.stage;
    const queuePosition = jobData.queue_position;
    const estimatedWait = jobData.estimated_wait_seconds;
    const sectionProgress = jobData.section_progress || {};

    const stageChecklist = document.getElementById('stage-checklist');

    if (status === 'queued') {
        setElementsDisplay(['queued-state'], 'block');
        setElementsDisplay(['stage-checklist', 'section-progress'], 'none');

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
    setElementsDisplay(['queued-state'], 'none');
    setElementsDisplay(['stage-checklist'], 'block');

    const currentStageIndex = STAGE_ORDER.indexOf(currentStage);

    STAGE_ORDER.forEach((stageKey, index) => {
        const item = stageChecklist?.querySelector(`[data-stage="${stageKey}"]`);
        if (!item) return;

        const icon = item.querySelector('.stage-icon');
        const statusEl = item.querySelector('.stage-status');
        const progress = stageProgress[stageKey];

        if (progress === 'completed' || (currentStage !== stageKey && currentStageIndex > index)) {
            setStageVisualState(item, icon, statusEl, 'completed', '✓', 'Completed');
        } else if (currentStage === stageKey || progress === 'running') {
            setStageVisualState(item, icon, statusEl, 'running', index + 1, 'Running…');
            updateSectionProgress(sectionProgress);
        } else {
            setStageVisualState(item, icon, statusEl, 'pending', index + 1, 'Pending');
        }
    });
}

function showFailure(errorCode) {
    setElementsDisplay(['stage-checklist', 'section-progress'], 'none');
    setElementsDisplay(['failure-state'], 'block');

    const failureState = document.getElementById('failure-state');
    if (failureState) {
        document.getElementById('failure-title').textContent = 'Audit Failed';
        document.getElementById('failure-message').textContent =
            FAILURE_MESSAGES[errorCode] || `The audit could not be completed. Error: ${errorCode}`;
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