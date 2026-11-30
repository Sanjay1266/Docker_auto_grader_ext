// Unified Docker Auto-Grader Frontend Application
// Zero-build Vanilla ES6+ SPA

const state = {
    intakeMode: 'roster', // 'roster' or 'manual'
    currentRosterId: localStorage.getItem('grader_roster_id') || null,
    currentRosterFilename: localStorage.getItem('grader_roster_name') || null,
    currentStudentCount: parseInt(localStorage.getItem('grader_student_count') || '0', 10),
    activeJobId: localStorage.getItem('grader_active_job_id') || null,
    pollingInterval: null,
    jobData: null,
    elapsedSeconds: 0,
    timerInterval: null
};

document.addEventListener('DOMContentLoaded', () => {
    // Restore previous roster badge if stored
    if (state.currentRosterId && state.currentRosterFilename) {
        showRosterBadge(state.currentRosterFilename, state.currentStudentCount);
    }

    // Check backend health
    checkBackendHealth();

    // Restore active job if present
    if (state.activeJobId) {
        startPolling(state.activeJobId);
    }
});

// API Base
const API = {
    health: () => fetch('/api/health').then(r => r.json()),
    uploadRoster: (formData) => fetch('/api/roster/upload', { method: 'POST', body: formData }),
    startEval: (payload) => fetch('/api/evaluate/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    }),
    validateOnly: (payload) => fetch('/api/evaluate/validate-only', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    }),
    jobStatus: (jobId) => fetch(`/api/jobs/${jobId}/status`).then(r => r.json()),
    jobLogs: (jobId, roll) => fetch(`/api/jobs/${jobId}/logs?roll_number=${encodeURIComponent(roll || '')}`).then(r => r.json())
};

async function checkBackendHealth() {
    try {
        const res = await API.health();
        const indicator = document.getElementById('system-status');
        if (indicator && res.status === 'healthy') {
            indicator.innerHTML = '<span class="dot online"></span> System Online';
        }
    } catch (e) {
        const indicator = document.getElementById('system-status');
        if (indicator) {
            indicator.innerHTML = '<span class="dot" style="background:#EF4444;"></span> Server Unreachable';
        }
    }
}

// Intake Tab Switching
function switchIntakeTab(mode) {
    state.intakeMode = mode;
    const rosterBtn = document.getElementById('tab-roster-btn');
    const manualBtn = document.getElementById('tab-manual-btn');
    const paneRoster = document.getElementById('pane-roster');
    const paneManual = document.getElementById('pane-manual');

    if (mode === 'roster') {
        rosterBtn.classList.add('active');
        manualBtn.classList.remove('active');
        paneRoster.classList.add('active');
        paneManual.classList.remove('active');
    } else {
        manualBtn.classList.add('active');
        rosterBtn.classList.remove('active');
        paneManual.classList.add('active');
        paneRoster.classList.remove('active');
    }
}

// Drag & Drop Handlers
function handleDragOver(e) {
    e.preventDefault();
    e.stopPropagation();
    document.getElementById('dropzone').classList.add('drag-active');
}

function handleDragLeave(e) {
    e.preventDefault();
    e.stopPropagation();
    document.getElementById('dropzone').classList.remove('drag-active');
}

function handleDrop(e) {
    e.preventDefault();
    e.stopPropagation();
    document.getElementById('dropzone').classList.remove('drag-active');

    const files = e.dataTransfer.files;
    if (files.length > 0) {
        uploadRosterFile(files[0]);
    }
}

function handleFileSelect(e) {
    const files = e.target.files;
    if (files.length > 0) {
        uploadRosterFile(files[0]);
    }
}

async function uploadRosterFile(file) {
    if (!file.name.endsWith('.xlsx')) {
        alert('Please upload an Excel workbook (.xlsx). Macro-enabled .xlsm files are strictly rejected.');
        return;
    }

    const formData = new FormData();
    formData.append('file', file);

    try {
        const res = await API.uploadRoster(formData);
        if (!res.ok) {
            const err = await res.json();
            alert(`Upload failed: ${err.detail || 'Invalid roster file'}`);
            return;
        }

        const data = await res.json();
        state.currentRosterId = data.roster_id;
        state.currentRosterFilename = data.filename;
        state.currentStudentCount = data.student_count;

        localStorage.setItem('grader_roster_id', data.roster_id);
        localStorage.setItem('grader_roster_name', data.filename);
        localStorage.setItem('grader_student_count', data.student_count.toString());

        showRosterBadge(data.filename, data.student_count);
    } catch (err) {
        alert(`Error uploading file: ${err.message}`);
    }
}

function showRosterBadge(filename, count) {
    const meta = document.getElementById('roster-meta');
    document.getElementById('meta-filename').textContent = filename;
    document.getElementById('meta-count').textContent = `${count} students loaded`;
    meta.classList.remove('hidden');
}

function clearRoster() {
    state.currentRosterId = null;
    state.currentRosterFilename = null;
    state.currentStudentCount = 0;
    localStorage.removeItem('grader_roster_id');
    localStorage.removeItem('grader_roster_name');
    localStorage.removeItem('grader_student_count');
    document.getElementById('roster-meta').classList.add('hidden');
    document.getElementById('file-input').value = '';
}

// Start Evaluation
async function startEvaluation(runContainerTests) {
    const assignmentType = document.getElementById('assignment-type').value;
    const repoPatternInput = document.getElementById('repo-pattern-input');
    const repoPattern = repoPatternInput ? repoPatternInput.value.trim() : '';
    const deadlineVal = document.getElementById('deadline-input').value;
    const deadline = deadlineVal ? deadlineVal : null;

    let payload = {
        assignment_type: assignmentType,
        repo_pattern: repoPattern ? repoPattern : null,
        deadline: deadline,
        run_container_tests: runContainerTests
    };

    if (state.intakeMode === 'roster') {
        if (!state.currentRosterId) {
            alert('Please upload a valid class roster Excel file (.xlsx) first.');
            return;
        }
        payload.roster_id = state.currentRosterId;
    } else {
        const text = document.getElementById('manual-images').value.trim();
        if (!text) {
            alert('Please enter at least one Docker image repository:tag.');
            return;
        }
        const images = text.split('\n').map(s => s.trim()).filter(s => s.length > 0);
        if (images.length === 0) {
            alert('Please enter at least one valid Docker image repository:tag.');
            return;
        }
        payload.direct_images = images;
    }

    try {
        const endpoint = runContainerTests ? API.startEval : API.validateOnly;
        const res = await endpoint(payload);
        if (!res.ok) {
            const err = await res.json();
            alert(`Failed to start evaluation: ${err.detail || 'Unknown error'}`);
            return;
        }

        const data = await res.json();
        state.activeJobId = data.job_id;
        localStorage.setItem('grader_active_job_id', data.job_id);

        resetTimer();
        startTimer();
        startPolling(data.job_id);
    } catch (err) {
        alert(`Error starting evaluation: ${err.message}`);
    }
}

function startTimer() {
    state.elapsedSeconds = 0;
    const timerEl = document.getElementById('elapsed-time');
    clearInterval(state.timerInterval);
    state.timerInterval = setInterval(() => {
        state.elapsedSeconds++;
        const mins = String(Math.floor(state.elapsedSeconds / 60)).padStart(2, '0');
        const secs = String(state.elapsedSeconds % 60).padStart(2, '0');
        if (timerEl) timerEl.textContent = `Elapsed: ${mins}:${secs}`;
    }, 1000);
}

function resetTimer() {
    clearInterval(state.timerInterval);
    const timerEl = document.getElementById('elapsed-time');
    if (timerEl) timerEl.textContent = 'Elapsed: 00:00';
}

function startPolling(jobId) {
    if (state.pollingInterval) clearInterval(state.pollingInterval);

    // Initial immediate fetch
    fetchJobStatus(jobId);

    state.pollingInterval = setInterval(() => {
        fetchJobStatus(jobId);
    }, 2000);
}

async function fetchJobStatus(jobId) {
    try {
        const data = await API.jobStatus(jobId);
        state.jobData = data;
        renderJobProgress(data);
        filterResults();

        if (data.status === 'COMPLETED' || data.status === 'FAILED') {
            clearInterval(state.pollingInterval);
            clearInterval(state.timerInterval);
            document.getElementById('btn-export-excel').disabled = false;
        }
    } catch (e) {
        console.error('Error fetching job status:', e);
    }
}

function renderJobProgress(data) {
    const jobTitle = document.getElementById('job-title');
    const jobDesc = document.getElementById('job-desc');
    const statusPill = document.getElementById('job-status-pill');
    const barFill = document.getElementById('progress-bar-fill');
    const progressText = document.getElementById('progress-text');

    jobTitle.textContent = `Evaluation Pipeline (${data.assignment_type.toUpperCase()})`;
    jobDesc.textContent = `Job ID: ${data.job_id}`;

    statusPill.textContent = data.status;
    statusPill.className = 'pill';
    if (data.status === 'RUNNING') statusPill.classList.add('pill-running');
    else if (data.status === 'COMPLETED') statusPill.classList.add('pill-pass');
    else if (data.status === 'FAILED') statusPill.classList.add('pill-fail');
    else statusPill.classList.add('pill-idle');

    const pct = data.progress_percent || 0;
    barFill.style.width = `${pct}%`;
    progressText.textContent = `${data.processed_students} / ${data.total_students} completed (${pct}%)`;

    // Calculate KPI metrics
    const results = data.results || [];
    const total = results.length;
    let validImages = 0;
    let lateCount = 0;
    let passedCount = 0;
    let failedCount = 0;

    results.forEach(r => {
        if (r.hub_metadata && r.hub_metadata.exists) validImages++;
        if (r.hub_metadata && r.hub_metadata.is_late) lateCount++;
        if (r.verdict && r.verdict.includes('PASS')) passedCount++;
        else if (r.verdict && (r.verdict.includes('FAIL') || r.verdict.includes('INVALID') || r.verdict.includes('PULL_FAILED'))) failedCount++;
    });

    document.getElementById('kpi-total').textContent = total;
    document.getElementById('kpi-valid').textContent = validImages;
    document.getElementById('kpi-late').textContent = lateCount;
    document.getElementById('kpi-passed').textContent = passedCount;
    document.getElementById('kpi-failed').textContent = failedCount;
}

function filterResults() {
    if (!state.jobData || !state.jobData.results) return;

    const query = document.getElementById('table-search').value.toLowerCase().trim();
    const filter = document.getElementById('status-filter').value;
    const tbody = document.getElementById('results-tbody');

    const filtered = state.jobData.results.filter(r => {
        const matchesQuery = (
            r.roll_number.toLowerCase().includes(query) ||
            (r.name && r.name.toLowerCase().includes(query)) ||
            (r.image_name && r.image_name.toLowerCase().includes(query)) ||
            (r.docker_username && r.docker_username.toLowerCase().includes(query))
        );

        if (!matchesQuery) return false;

        if (filter === 'ALL') return true;
        if (filter === 'PASS') return r.verdict.includes('PASS');
        if (filter === 'FAIL') return r.verdict === 'FAIL';
        if (filter === 'LATE') return r.verdict.includes('LATE') || (r.hub_metadata && r.hub_metadata.is_late);
        if (filter === 'PULL_FAILED') return r.verdict === 'PULL_FAILED';
        if (filter === 'INVALID_IMAGE') return r.verdict === 'INVALID_IMAGE';
        if (filter === 'NO_REPO_FOUND') return r.verdict === 'NO_REPO_FOUND';
        return true;
    });

    if (filtered.length === 0) {
        tbody.innerHTML = '<tr class="empty-row"><td colspan="8">No matching submissions found.</td></tr>';
        return;
    }

    tbody.innerHTML = filtered.map(r => {
        const meta = r.hub_metadata;
        const test = r.test_result;

        let hubStatus = '<span class="pill pill-idle">PENDING</span>';
        if (meta) {
            hubStatus = meta.exists
                ? '<span class="pill pill-pass">FOUND</span>'
                : '<span class="pill pill-fail">NOT FOUND</span>';
        } else if (r.verdict === 'NO_REPO_FOUND') {
            hubStatus = '<span class="pill pill-fail">NO REPO</span>';
        }

        let latenessBadge = '-';
        if (meta && meta.exists) {
            latenessBadge = meta.is_late
                ? `<span class="pill pill-late">+${meta.lateness_minutes}m LATE</span>`
                : '<span class="pill pill-pass">ON TIME</span>';
        }

        let verdictClass = 'pill-idle';
        if (r.verdict.includes('PASS')) verdictClass = 'pill-pass';
        else if (r.verdict.includes('LATE')) verdictClass = 'pill-late';
        else if (r.verdict.includes('FAIL') || r.verdict.includes('INVALID') || r.verdict.includes('PULL_FAILED') || r.verdict === 'NO_REPO_FOUND') verdictClass = 'pill-fail';

        const safeRoll = escapeHtml(r.roll_number);

        let imageDisplay = r.image_name ? `<code>${escapeHtml(r.image_name)}</code>` : '<span style="color:#94A3B8; font-style:italic;">(Resolving from profile...)</span>';
        if (r.docker_username) {
            imageDisplay = `<div style="font-weight:600; color:#1E40AF; margin-bottom:2px;">@${escapeHtml(r.docker_username)}</div>${imageDisplay}`;
        }

        return `
            <tr>
                <td><strong>${safeRoll}</strong></td>
                <td>${escapeHtml(r.name || 'N/A')}</td>
                <td>${imageDisplay}</td>
                <td>${hubStatus}</td>
                <td>${latenessBadge}</td>
                <td><span class="pill ${verdictClass}">${escapeHtml(r.verdict)}</span></td>
                <td><strong>${r.final_score}</strong></td>
                <td>
                    <button class="btn-secondary btn-sm" onclick="openLogModal('${safeRoll}')">
                        🔍 View Log
                    </button>
                </td>
            </tr>
        `;
    }).join('');
}

// Diagnostics Modal
function openLogModal(rollNumber) {
    if (!state.jobData || !state.jobData.results) return;

    const student = state.jobData.results.find(r => r.roll_number === rollNumber);
    if (!student) return;

    document.getElementById('modal-title').textContent = `Diagnostics: ${student.roll_number}`;
    document.getElementById('modal-subtitle').textContent = `Student: ${student.name || 'N/A'} | Image: ${student.image_name}`;

    const assertionsList = document.getElementById('modal-assertions');
    const test = student.test_result;

    if (test && test.assertions && test.assertions.length > 0) {
        assertionsList.innerHTML = test.assertions.map(a => `
            <div class="assertion-item">
                <span class="pill ${a.passed ? 'pill-pass' : 'pill-fail'}">${a.passed ? 'PASS' : 'FAIL'}</span>
                <div>
                    <strong>${escapeHtml(a.name)}</strong>:
                    <span style="color:#64748B;">${escapeHtml(a.details || '')}</span>
                </div>
            </div>
        `).join('');
    } else if (student.hub_metadata && !student.hub_metadata.exists) {
        assertionsList.innerHTML = `
            <div class="assertion-item">
                <span class="pill pill-fail">FAIL</span>
                <div><strong>Docker Hub:</strong> ${escapeHtml(student.hub_metadata.error || 'Repository or tag not found on Docker Hub')}</div>
            </div>
        `;
    } else {
        assertionsList.innerHTML = '<p style="color:#64748B; font-size:0.8125rem;">No assertions evaluated yet.</p>';
    }

    const stdoutEl = document.getElementById('modal-stdout');
    const stderrEl = document.getElementById('modal-stderr');
    const stderrSection = document.getElementById('modal-stderr-section');

    stdoutEl.textContent = (test && test.stdout) ? test.stdout : 'No standard output recorded.';

    const errMsg = (test && test.stderr) ? test.stderr : (student.hub_metadata && student.hub_metadata.error ? student.hub_metadata.error : '');
    if (errMsg) {
        stderrSection.style.display = 'block';
        stderrEl.textContent = errMsg;
    } else {
        stderrSection.style.display = 'none';
    }

    document.getElementById('log-modal').classList.add('active');
}

function closeLogModal(e) {
    if (e && e.target !== e.currentTarget && !e.target.classList.contains('modal-close') && !e.target.classList.contains('btn-secondary')) {
        return;
    }
    document.getElementById('log-modal').classList.remove('active');
}

// Download Excel Report
function downloadReport() {
    if (!state.activeJobId) {
        alert('No active evaluation job found to download.');
        return;
    }
    window.location.href = `/api/reports/${state.activeJobId}/download`;
}

function escapeHtml(text) {
    if (!text) return '';
    return String(text)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}
