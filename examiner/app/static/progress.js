// Polling for audit job progress: stage checklist, overall percentage, completion and failure states.

let pollInterval = null;
const POLL_INTERVAL_MS = 2000;
const POLL_INTERVAL_QUEUED_MS = 5000;
const MAX_POLL_DURATION_MS = 60 * 60 * 1000; // 1 hour: a real audit can take 20-30+ minutes on a CPU

const STAGE_ORDER = ['ingest', 'segment', 'extract_ledger', 'rule_checks', 'cross_check', 'generate_viva', 'verify', 'assemble_report'];
const STAGE_STATES = ['pending', 'running', 'completed'];

const FAILURE_MESSAGES = {
    not_enough_text: 'This document does not have enough readable text to audit. Please check it has real paragraphs, not just scanned images.',
    parse_failed: 'We could not read this file as a DOCX. Please re-save it from Word and upload the fresh copy.',
    no_sections: 'We could not find any chapters or sections in this document. Please check the outline on the project page.',
    nothing_to_analyse: 'There was not enough substantial text in this document to audit, once references and short sections were set aside.',
    extraction_failed: 'The analysis engine struggled to read most of this document. Please try again in a few minutes.',
    stale_too_many_attempts: 'This audit was interrupted too many times and could not finish. Please try again.',
    llm_unavailable: 'The analysis engine was not reachable. Please check it is running and try again.',
    llm_disabled: 'Analysis is temporarily switched off. Please try again later.',
    llm_bad_output: 'The analysis engine gave an unreadable response. Please try again.',
    llm_timeout: 'The analysis engine took too long to respond. Please try again.',
    timeout: 'The audit timed out. Please try again.',
    token_budget_exceeded: 'This document was too large for one audit pass. Please contact support if this keeps happening.',
    llm_input_too_large: 'Part of this document was too large for the analysis engine to read in one piece.',
    pipeline_error: 'Something unexpected went wrong during the audit.',
    llm_error: 'An error occurred during analysis. Please try again later.'
};

function setPollingInterval(delayMs, jobId, documentId, projectId) {
    stopPolling();
    pollInterval = setInterval(() => pollJobStatus(jobId, documentId, projectId), delayMs);
}

function setElementsDisplay(ids, show) {
    ids.forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.classList.toggle('hidden', !show);
    });
}

function setFillPercent(el, percent) {
    if (!el) return;
    const stepped = Math.max(0, Math.min(100, Math.round(percent / 5) * 5));
    el.className = el.className.replace(/\bpct-\d+\b/g, '').trim();
    el.classList.add(`pct-${stepped}`);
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
    pollJobStatus(jobId, documentId, projectId);
    setPollingInterval(POLL_INTERVAL_MS, jobId, documentId, projectId);
    setTimeout(() => { stopPolling(); }, MAX_POLL_DURATION_MS);
}

async function pollJobStatus(jobId, documentId, projectId) {
    try {
        const response = await fetch(`/jobs/${jobId}/status`, {
            headers: { 'Accept': 'application/json',
                      'X-CSRF-Token': document.querySelector('input[name="csrf_token"]')?.value || '' },
            credentials: 'same-origin'
        });
        if (!response.ok) {
            if (response.status === 401 || response.status === 403) {
                window.location.href = '/login';
                return;
            }
            throw new Error(`HTTP ${response.status}`);
        }
        const data = await response.json();
        updateUI(data, documentId, projectId);

        if (data.status === 'completed') {
            stopPolling();
            showCompleted(documentId);
        } else if (data.status === 'failed') {
            stopPolling();
            showFailure(data.error_code || 'pipeline_error');
        } else if (data.status === 'queued') {
            setPollingInterval(POLL_INTERVAL_QUEUED_MS, jobId, documentId, projectId);
        } else if (data.status === 'running') {
            setPollingInterval(POLL_INTERVAL_MS, jobId, documentId, projectId);
        }
    } catch (error) {
        console.error('Polling error:', error);
    }
}

function computeOverallPercent(stageProgress, current, total) {
    const n = STAGE_ORDER.length;
    let completed = 0;
    STAGE_ORDER.forEach((s) => { if (stageProgress[s] === 'completed') completed += 1; });
    let fraction = 0;
    if (stageProgress['extract_ledger'] === 'running' && total) {
        fraction = Math.min((current || 0) / total, 1);
    }
    return Math.min(100, Math.round(((completed + fraction) / n) * 100));
}

function updateUI(jobData, documentId, projectId) {
    const status = jobData.status;
    const spinner = document.getElementById('progress-spinner');
    if (spinner) spinner.classList.toggle('hidden', !(status === 'running' || status === 'queued'));

    const stageProgress = jobData.stage_progress || {};
    const currentStage = jobData.stage;
    const estimatedWait = jobData.estimated_wait_seconds;
    const current = jobData.section_progress_current;
    const total = jobData.section_progress_total;

    if (status === 'queued') {
        setElementsDisplay(['queued-state'], true);
        setElementsDisplay(['stage-checklist', 'overall-progress'], false);
        return;
    }

    setElementsDisplay(['queued-state'], false);
    setElementsDisplay(['stage-checklist', 'overall-progress'], true);

    const stageChecklist = document.getElementById('stage-checklist');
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
            setStageVisualState(item, icon, statusEl, 'running', '', 'Running…');
        } else {
            setStageVisualState(item, icon, statusEl, 'pending', index + 1, 'Pending');
        }
    });

    const percent = computeOverallPercent(stageProgress, current, total);
    setFillPercent(document.getElementById('overall-progress-fill'), percent);
    const pctText = document.getElementById('overall-progress-percent');
    if (pctText) pctText.textContent = percent;

    const etaEl = document.getElementById('eta-text');
    if (etaEl) {
        etaEl.textContent = (estimatedWait !== undefined && estimatedWait !== null && estimatedWait > 5)
            ? ` — about ${Math.max(1, Math.round(estimatedWait / 60))} min left` : '';
    }
}

function showCompleted(documentId) {
    const spinner = document.getElementById('progress-spinner');
    if (spinner) spinner.classList.add('hidden');
    setElementsDisplay(['queued-state', 'stage-checklist', 'overall-progress'], false);
    setElementsDisplay(['completed-state'], true);
    const link = document.getElementById('view-report-link');
    if (link) link.href = `/documents/${documentId}/report`;
    setTimeout(() => { window.location.href = `/documents/${documentId}/report`; }, 4000);
}

function showFailure(errorCode) {
    const spinner = document.getElementById('progress-spinner');
    if (spinner) spinner.classList.add('hidden');
    setElementsDisplay(['stage-checklist', 'overall-progress'], false);
    setElementsDisplay(['failure-state'], true);
    const failureState = document.getElementById('failure-state');
    if (failureState) {
        document.getElementById('failure-title').textContent = "We couldn't finish the audit";
        document.getElementById('failure-message').textContent =
            FAILURE_MESSAGES[errorCode] || "Something unexpected went wrong during the audit.";
    }
}

function stopPolling() {
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = { initProgressPolling, pollJobStatus, updateUI, stopPolling };
}
