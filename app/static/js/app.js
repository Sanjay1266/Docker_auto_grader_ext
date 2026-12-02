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

document.addEventListener('DOMContentLoaded', async () => {
    // Check backend health
    checkBackendHealth();
    updateRubricTotal();

    // Restore previous roster badge only if it still exists on the server
    if (state.currentRosterId && state.currentRosterFilename) {
        try {
            const res = await API.getRoster(state.currentRosterId);
            if (res.ok) {
                showRosterBadge(state.currentRosterFilename, state.currentStudentCount);
            } else if (res.status === 404) {
                clearRoster();
            }
        } catch (e) {
            showRosterBadge(state.currentRosterFilename, state.currentStudentCount);
        }
    }

    // Restore active job if present
    if (state.activeJobId) {
        startPolling(state.activeJobId);
    }
});

// API Base
const API = {
    health: () => fetch('/api/health').then(r => r.json()),
    uploadRoster: (formData) => fetch('/api/roster/upload', { method: 'POST', body: formData }),
    getRoster: (rosterId) => fetch(`/api/roster/${encodeURIComponent(rosterId)}`),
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
    jobStatus: (jobId) => fetch(`/api/jobs/${encodeURIComponent(jobId)}/status`),
    jobLogs: (jobId, roll) => fetch(`/api/jobs/${encodeURIComponent(jobId)}/logs?roll_number=${encodeURIComponent(roll || '')}`).then(r => r.json())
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
        const colSummary = data.columns && data.columns.length
            ? `${data.columns.length} columns: ${data.columns.join(', ')}`
            : '';

        localStorage.setItem('grader_roster_id', data.roster_id);
        localStorage.setItem('grader_roster_name', data.filename);
        localStorage.setItem('grader_student_count', data.student_count.toString());
        localStorage.setItem('grader_roster_cols', colSummary);

        showRosterBadge(data.filename, data.student_count, colSummary);
    } catch (err) {
        alert(`Error uploading file: ${err.message}`);
    }
}

function showRosterBadge(filename, count, colSummary = '') {
    const meta = document.getElementById('roster-meta');
    document.getElementById('meta-filename').textContent = filename;
    const savedCols = colSummary || localStorage.getItem('grader_roster_cols') || '';
    document.getElementById('meta-count').textContent = savedCols
        ? `${count} students loaded • ${savedCols}`
        : `${count} students loaded`;
    meta.classList.remove('hidden');
}

function clearRoster() {
    state.currentRosterId = null;
    state.currentRosterFilename = null;
    state.currentStudentCount = 0;
    localStorage.removeItem('grader_roster_id');
    localStorage.removeItem('grader_roster_name');
    localStorage.removeItem('grader_student_count');
    localStorage.removeItem('grader_roster_cols');
    document.getElementById('roster-meta').classList.add('hidden');
    document.getElementById('file-input').value = '';
}

function _parseNonNegInput(id) {
    const el = document.getElementById(id);
    if (!el || el.value === '') return 0;
    const val = parseFloat(el.value);
    if (isNaN(val) || val < 0) {
        el.value = '0';
        return 0;
    }
    return val;
}

function getRubricValues() {
    return {
        hub_or_pull_marks: _parseNonNegInput('rubric-pull'),
        on_time_marks: _parseNonNegInput('rubric-ontime'),
        container_start_marks: _parseNonNegInput('rubric-start'),
        functional_test_marks: _parseNonNegInput('rubric-tests')
    };
}

function updateRubricTotal(changedInput = null) {
    const ids = ['rubric-pull', 'rubric-ontime', 'rubric-start', 'rubric-tests'];
    let r = getRubricValues();
    let total = Math.round((r.hub_or_pull_marks + r.on_time_marks + r.container_start_marks + r.functional_test_marks) * 100) / 100;

    // Strictly enforce the 100-point cap as the evaluator types
    if (total > 100 && changedInput && ids.includes(changedInput.id)) {
        const currentVal = _parseNonNegInput(changedInput.id);
        const othersSum = Math.round((total - currentVal) * 100) / 100;
        const maxAllowed = Math.max(0, Math.round((100 - othersSum) * 100) / 100);
        changedInput.value = String(maxAllowed);
        r = getRubricValues();
        total = Math.round((r.hub_or_pull_marks + r.on_time_marks + r.container_start_marks + r.functional_test_marks) * 100) / 100;
    }

    const badge = document.getElementById('rubric-total-badge');
    const hint = document.getElementById('rubric-hint');
    const btnFull = document.getElementById('btn-start-full');
    const btnPre = document.getElementById('btn-start-preflight');

    if (btnFull) btnFull.disabled = (total > 100 || total <= 0);
    if (btnPre) btnPre.disabled = (total > 100 || total <= 0);

    if (!badge) return total;

    badge.textContent = `Total: ${total} / 100`;
    badge.className = 'pill';
    if (total > 100 || total <= 0) {
        badge.classList.add('pill-fail');
        if (hint) hint.textContent = total > 100
            ? 'Total cannot exceed 100! Please reduce one or more weights.'
            : 'Total rubric marks must be greater than 0.';
    } else if (total === 100) {
        badge.classList.add('pill-pass');
        if (hint) hint.textContent = 'Assign marks per stage. Total score is strictly capped at 100.';
    } else {
        badge.classList.add('pill-late');
        if (hint) hint.textContent = `Configured max score is ${total} / 100 (click "Balance 100" to fill Functional Tests).`;
    }
    return total;
}

function balanceRubricTo100() {
    const pull = _parseNonNegInput('rubric-pull');
    const onTime = _parseNonNegInput('rubric-ontime');
    const start = _parseNonNegInput('rubric-start');
    const used = Math.round((pull + onTime + start) * 100) / 100;
    const testsEl = document.getElementById('rubric-tests');
    if (testsEl) {
        testsEl.value = String(Math.max(0, Math.round((100 - used) * 100) / 100));
    }
    updateRubricTotal(testsEl);
}

// Start Evaluation
async function startEvaluation(runContainerTests) {
    const assignmentType = document.getElementById('assignment-type').value;
    const repoPatternInput = document.getElementById('repo-pattern-input');
    const repoPattern = repoPatternInput ? repoPatternInput.value.trim() : '';
    const deadlineVal = document.getElementById('deadline-input').value;
    const deadline = deadlineVal ? deadlineVal : null;

    const rubric = getRubricValues();
    const rubricTotal = updateRubricTotal();
    if (rubricTotal > 100) {
        alert(`Total scoring rubric marks (${rubricTotal}) cannot exceed 100. Please adjust the weights.`);
        return;
    }

    let payload = {
        assignment_type: assignmentType,
        repo_pattern: repoPattern ? repoPattern : null,
        deadline: deadline,
        run_container_tests: runContainerTests,
        scoring_rubric: rubric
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
            if (res.status === 404 && state.intakeMode === 'roster') {
                clearRoster();
                alert('Your previously uploaded roster expired (server restarted). Please re-upload the Excel file.');
                return;
            }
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

async function startPolling(jobId) {
    if (state.pollingInterval) {
        clearInterval(state.pollingInterval);
        state.pollingInterval = null;
    }

    const shouldContinue = await fetchJobStatus(jobId);
    if (!shouldContinue || state.activeJobId !== jobId) {
        return;
    }

    state.pollingInterval = setInterval(async () => {
        const keepGoing = await fetchJobStatus(jobId);
        if (!keepGoing && state.pollingInterval) {
            clearInterval(state.pollingInterval);
            state.pollingInterval = null;
        }
    }, 2000);
}

function clearActiveJob() {
    clearInterval(state.pollingInterval);
    clearInterval(state.timerInterval);
    state.pollingInterval = null;
    state.timerInterval = null;
    state.activeJobId = null;
    state.jobData = null;
    localStorage.removeItem('grader_active_job_id');
}

async function fetchJobStatus(jobId) {
    try {
        const res = await API.jobStatus(jobId);
        if (res.status === 404) {
            console.info(`Job ${jobId} no longer exists on server; clearing stale job state.`);
            clearActiveJob();
            return false;
        }
        if (!res.ok) {
            console.error(`Error fetching job status: HTTP ${res.status}`);
            return false;
        }

        const data = await res.json();
        state.jobData = data;
        renderJobProgress(data);
        filterResults();

        if (data.status === 'COMPLETED' || data.status === 'FAILED') {
            clearInterval(state.pollingInterval);
            clearInterval(state.timerInterval);
            state.pollingInterval = null;
            state.timerInterval = null;
            document.getElementById('btn-export-excel').disabled = false;
            return false;
        }
        return true;
    } catch (e) {
        console.error('Error fetching job status:', e);
        return false;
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
    const theadRow = document.getElementById('results-thead-row');

    const sourceCols = Array.isArray(state.jobData.source_columns) ? state.jobData.source_columns : [];
    if (theadRow) {
        const extraHeaders = sourceCols.map(c => `<th>${escapeHtml(c)}</th>`).join('');
        theadRow.innerHTML = `
            <th>Roll Number</th>
            <th>Student Name</th>
            <th>Docker Image</th>
            <th>Hub Status</th>
            <th>Lateness</th>
            <th>Verdict</th>
            <th>Score</th>
            ${extraHeaders}
            <th>Diagnostics</th>
        `;
    }

    const filtered = state.jobData.results.filter(r => {
        const extraText = r.extra_columns ? Object.values(r.extra_columns).join(' ').toLowerCase() : '';
        const matchesQuery = (
            r.roll_number.toLowerCase().includes(query) ||
            (r.name && r.name.toLowerCase().includes(query)) ||
            (r.image_name && r.image_name.toLowerCase().includes(query)) ||
            (r.docker_username && r.docker_username.toLowerCase().includes(query)) ||
            extraText.includes(query)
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

    const totalColCount = 8 + sourceCols.length;
    if (filtered.length === 0) {
        tbody.innerHTML = `<tr class="empty-row"><td colspan="${totalColCount}">No matching submissions found.</td></tr>`;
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

        const bd = r.score_breakdown || {};
        const hasBd = Object.keys(bd).length > 0;
        const bdHtml = hasBd
            ? `<div class="score-breakdown-mini">P:${bd.hub_or_pull ?? 0} | T:${bd.on_time ?? 0} | S:${bd.container_start ?? 0} | F:${bd.functional_tests ?? 0}</div>`
            : '';

        const extraCells = sourceCols.map(c => {
            const val = (r.extra_columns && r.extra_columns[c] !== undefined) ? r.extra_columns[c] : '';
            return `<td>${escapeHtml(String(val || '-'))}</td>`;
        }).join('');

        return `
            <tr>
                <td><strong>${safeRoll}</strong></td>
                <td>${escapeHtml(r.name || 'N/A')}</td>
                <td>${imageDisplay}</td>
                <td>${hubStatus}</td>
                <td>${latenessBadge}</td>
                <td><span class="pill ${verdictClass}">${escapeHtml(r.verdict)}</span></td>
                <td><strong>${r.final_score}</strong>${bdHtml}</td>
                ${extraCells}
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
    document.getElementById('modal-subtitle').textContent = `Student: ${student.name || 'N/A'} | Image: ${student.image_name || 'N/A'} | Score: ${student.final_score}/100`;

    const excelRowEl = document.getElementById('modal-excel-row');
    const excelRowSection = document.getElementById('modal-excel-row-section');
    if (excelRowEl && excelRowSection) {
        const entries = Object.entries(student.extra_columns || {});
        if (entries.length > 0) {
            excelRowSection.style.display = 'block';
            excelRowEl.innerHTML = entries.map(([col, val]) => `
                <div class="assertion-item">
                    <strong>${escapeHtml(col)}:</strong>
                    <span>${escapeHtml(String(val || '-'))}</span>
                </div>
            `).join('');
        } else {
            excelRowSection.style.display = 'none';
        }
    }

    const cmdInfoEl = document.getElementById('modal-cmd-info');
    const execCmdsEl = document.getElementById('modal-exec-cmds');
    const assertionsList = document.getElementById('modal-assertions');
    const test = student.test_result;

    if (cmdInfoEl) {
        const infoLines = [];
        if (test && test.container_cmd) infoLines.push(`Startup Cmd: ${test.container_cmd}`);
        if (test && test.assigned_ports && Object.keys(test.assigned_ports).length > 0) {
            const pList = Object.entries(test.assigned_ports).map(([k, v]) => `${k} -> localhost:${v}`).join(', ');
            infoLines.push(`Port Bindings: ${pList}`);
        }
        cmdInfoEl.textContent = infoLines.length > 0 ? infoLines.join('\n') : 'No container runtime info recorded.';
    }

    if (execCmdsEl) {
        if (test && test.commands_executed && test.commands_executed.length > 0) {
            execCmdsEl.textContent = test.commands_executed.map(c =>
                `$ ${c.command}  [exit=${c.exit_code}]${c.output ? '\n' + c.output : ''}`
            ).join('\n\n');
        } else {
            execCmdsEl.textContent = 'No in-container exec commands recorded.';
        }
    }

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
