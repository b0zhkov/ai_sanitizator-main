let _originalText = '';
let _rewrittenText = '';
let _parts = [];

/* ---------- small UI helpers ---------- */

// Builds an element with text content, so nothing from the text being processed is ever parsed as HTML.
function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function show(id, visible) {
    document.getElementById(id).classList.toggle('hidden', !visible);
}

function showNotice(message) {
    document.getElementById('noticeText').textContent = message;
    show('notice', true);
}

function hideNotice() {
    show('notice', false);
}

function setBusy(on) {
    show('loading', on);
    document.getElementById('desk').classList.toggle('is-busy', on);
}

const STAGES = ['clean', 'analyze', 'rewrite', 'humanize', 'verify'];

// Marks everything before `current` as done; pass null when the whole run is finished.
function setStage(current) {
    const now = current === null ? STAGES.length : STAGES.indexOf(current);
    document.querySelectorAll('#stages li').forEach((li, i) => {
        li.classList.toggle('is-done', i < now);
        li.classList.toggle('is-now', i === now);
        if (i === now) li.setAttribute('aria-current', 'step');
        else li.removeAttribute('aria-current');
    });
}

function getChoice(name) {
    return document.querySelector(`input[name="${name}"]:checked`).value;
}

// The other options belong to the cloud model: the local one always keeps the facts and is never "humanized".
function applyEngine() {
    const local = getChoice('engine') === 'local';
    show('strengthControl', !local);
    show('factsControl', !local);
    document.querySelector('#stages [data-stage="humanize"]').classList.toggle('hidden', local);
}

document.getElementById('engineControl').addEventListener('change', applyEngine);

fetch('/api/engines').then(response => response.json()).then(engines => {
    if (!engines.local) return;
    show('engineControl', true);
    document.querySelector(`input[name="engine"][value="local"]`).checked = true;
    applyEngine();
}).catch(() => { /* without an answer the page works as before */ });

const fileInput = document.getElementById('fileInput');

fileInput.addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    hideNotice();
    setBusy(true);

    try {
        const response = await fetch('/api/upload', {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            const errorBody = await response.text();
            let errorMsg = 'Upload failed';
            try { const parsed = JSON.parse(errorBody); errorMsg = parsed.detail || errorMsg; } catch (_) { errorMsg = errorBody || errorMsg; }
            throw new Error(errorMsg);
        }

        const data = await response.json();
        document.getElementById('rawText').value = data.content;
        document.getElementById('rawText').dispatchEvent(new Event('input'));

    } catch (err) {
        showNotice('The file could not be read. ' + err.message);
    } finally {
        setBusy(false);
    }
});

async function processText(action) {
    const text = document.getElementById('rawText').value;
    if (!text) {
        showNotice('Paste or upload a text first.');
        document.getElementById('rawText').focus();
        return;
    }

    _originalText = text;

    hideNotice();
    setBusy(true);

    const formData = new FormData();
    formData.append('action', action);
    formData.append('text', text);
    formData.append('strength', getChoice('strength'));
    formData.append('facts', getChoice('facts'));
    formData.append('engine', getChoice('engine'));

    try {
        const response = await fetch('/api/process', {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            const errorBody = await response.text();
            let errorMsg = 'Processing failed';
            try { const parsed = JSON.parse(errorBody); errorMsg = parsed.detail || errorMsg; } catch (_) { errorMsg = errorBody || errorMsg; }
            throw new Error(errorMsg);
        }

        if (action === 'rewrite') {
            prepareRewriteView();

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            while (true) {
                const { value, done } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');

                buffer = lines.pop() || '';

                for (const line of lines) {
                    if (!line.trim()) continue;
                    try {
                        const msg = JSON.parse(line);
                        handleStreamEvent(msg);
                        // the server keeps sending events after an error, ending in an empty result
                        if (msg.type === 'error') {
                            await reader.cancel();
                            return;
                        }
                    } catch (e) {
                        console.error('Error parsing stream line', e);
                    }
                }
            }

            if (buffer.trim()) {
                try {
                    const msg = JSON.parse(buffer);
                    handleStreamEvent(msg);
                } catch (e) {
                    console.error('Error parsing final stream line', e);
                }
            }

        } else {
            const data = await response.json();
            History.addSessionEntry(action, text, data.clean_text);
            showResults(data, action);
        }

    } catch (err) {
        showNotice('The text could not be processed. ' + err.message);
        if (action === 'rewrite') showInput();
    } finally {
        setBusy(false);
    }
}

function showInput() {
    show('results-panel', false);
    show('input-panel', true);
}

// Clears whatever the previous run left behind before the stream starts.
function prepareRewriteView() {
    show('results-panel', true);
    show('input-panel', false);
    show('stages', true);
    show('aiScore', false);
    show('detectorsPanel', false);
    show('metricsPanel', false);
    show('factsPanel', false);
    show('paraAnalysisPanel', false);
    switchTab('text');
    setStage('clean');

    document.getElementById('sourceTitle').textContent = 'Cleaned original';
    document.getElementById('cleanResult').value = '';
    document.getElementById('finalResult').value = '';
    document.getElementById('diffView').replaceChildren(el('p', 'note', 'The comparison appears when the rewrite is finished.'));
    document.getElementById('changesLog').replaceChildren(el('p', 'note', 'Listed when the rewrite is finished.'));
    window.scrollTo(0, 0);
}

function handleStreamEvent(msg) {
    if (msg.type === 'error') {
        showNotice(msg.data);
        showInput();
        return;
    }

    if (msg.type === 'stage') {
        if (msg.data.step === 'clean') {
            document.getElementById('cleanResult').value = msg.data.clean_text;
            setStage('analyze');
        } else if (msg.data.step === 'analyzed') {
            setStage('rewrite');
        } else if (msg.data.step === 'humanizing') {
            setStage('humanize');
        } else if (msg.data.step === 'verifying') {
            setStage('verify');
        }
    } else if (msg.type === 'chunk') {
        const finalResult = document.getElementById('finalResult');
        finalResult.value += msg.data;
        finalResult.scrollTop = finalResult.scrollHeight;
    } else if (msg.type === 'part') {
        _parts = msg.data.number === 1 ? [msg.data] : [..._parts, msg.data];
        renderDetectors(null, _parts);
    } else if (msg.type === 'done') {
        const data = msg.data;
        setStage(null);
        History.addSessionEntry('rewrite', _originalText, data.rewritten_text || data.clean_text);
        showResults(data, 'rewrite');
    } else if (msg.type === 'ai_score') {
        // Late event: the score arrives after the results are already shown
        renderScore(msg.data.score, msg.data.critique);
    }
}

function showResults(data, action) {
    show('results-panel', true);
    show('input-panel', false);

    if (action === 'rewrite') {
        _rewrittenText = data.rewritten_text;
        document.getElementById('cleanResult').value = data.clean_text;
        document.getElementById('finalResult').value = data.rewritten_text;

        if (data.detectors) {
            renderDetectors(data.detectors, data.parts);
        } else {
            // the score itself arrives with the ai_score event
            document.getElementById('aiScore').replaceChildren(
                el('h2', '', 'AI score of the original'),
                el('p', 'note', 'Still being estimated…')
            );
            show('aiScore', true);
        }

        renderFacts(data.facts);
        if (data.rewritten_metrics) {
            renderMetrics(data.rewritten_metrics);
            renderParaAnalysis(data.rewritten_text, data.rewritten_metrics);
        }

        buildDiffView(data.clean_text, data.rewritten_text, 'Cleaned original', 'Rewritten');
    } else {
        document.getElementById('sourceTitle').textContent = 'Original';
        document.getElementById('cleanResult').value = _originalText;
        document.getElementById('finalResult').value = data.clean_text;
        show('stages', false);
        show('aiScore', false);
        show('detectorsPanel', false);
        show('metricsPanel', false);
        show('factsPanel', false);
        show('paraAnalysisPanel', false);
        buildDiffView(_originalText, data.clean_text, 'Original', 'Sanitized');
        window.scrollTo(0, 0);
    }

    renderChanges(data.changes || []);
}

/* ---------- report ---------- */

// The server names each step; these are the ones that read better in other words.
const STEP_NAMES = {
    'Stripped HTML Tags': 'Stripped HTML tags',
    'Stripped Markdown Syntax': 'Stripped Markdown',
    'Fixed Text Encoding': 'Repaired text encoding',
    'Removed Hidden Characters': 'Removed hidden characters',
    'Normalized Letters and Spaces': 'Replaced styled letters and unusual spaces',
    'Restored Lookalike Letters': 'Replaced lookalike letters from another alphabet',
    'Removed Inline Styles': 'Removed inline styles',
    'Trimmed Trailing Whitespace': 'Trimmed trailing whitespace',
    'Redacted PII (Emails, URLs, IPs)': 'Masked emails, links or IP addresses',
    'Removed Emojis': 'Removed emoji',
    'Redacted Profanity': 'Masked profanity',
    'Replaced Em Dashes': 'Replaced em dashes with hyphens',
    'Replaced En Dashes': 'Replaced en dashes with hyphens',
    'Straightened Double Quotes': 'Straightened double quotes',
    'Straightened Apostrophes': 'Straightened apostrophes',
    'Replaced Ellipsis Characters': 'Replaced ellipsis characters',
    'Replaced Fraction Slashes': 'Replaced fraction slashes',
    'Collapsed Excessive Whitespace': 'Collapsed extra whitespace',
    'Applied AI Rewriting (Clean + Rewrite)': 'Rewrote the text',
    'Rewritten on this computer': 'Rewrote the text on this computer',
    'Restored Cyrillic Letters': 'Restored Cyrillic letters read as Western European',
};

function describeChange(description) {
    const match = /^(.*?)(?: \((\d+) occurrences\))?$/.exec(description.trim());
    return { label: STEP_NAMES[match[1]] || match[1], count: match[2] ? Number(match[2]) : null };
}

function renderChanges(changes) {
    const log = document.getElementById('changesLog');
    log.replaceChildren();

    if (changes.length === 0) {
        log.appendChild(el('p', 'note', 'Nothing needed cleaning.'));
        return;
    }

    changes.forEach(change => {
        const { label, count } = describeChange(change.description);
        const li = el('li');
        li.appendChild(el('span', '', label));
        if (count !== null) li.appendChild(el('span', 'times', `${count}×`));
        log.appendChild(li);
    });
}

function renderScore(score, critique) {
    const panel = document.getElementById('aiScore');
    panel.replaceChildren(el('h2', '', 'AI score of the original'));

    // the backend sends 0 when the model gave no usable answer; the real scale starts at 1
    const value = Number(score);
    if (!value || (critique && critique.error)) {
        panel.appendChild(el('p', 'note', 'No score this time. The language model did not return a usable estimate.'));
        return;
    }

    const reading = el('div', 'score-value');
    reading.append(el('strong', '', String(score)), el('span', '', 'out of 10'));

    const scale = el('div', 'scale');
    scale.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 9; i++) scale.appendChild(el('i'));
    const mark = el('span', 'scale-mark');
    mark.style.left = `${Math.min(Math.max((value - 1) / 9, 0), 1) * 100}%`;
    scale.appendChild(mark);

    const ends = el('div', 'scale-ends');
    ends.append(el('span', '', '1, human'), el('span', '', '10, machine'));

    panel.append(reading, scale, ends);

    const issues = critique && Array.isArray(critique.stylistic_issues) ? critique.stylistic_issues : [];
    if (issues.length > 0) {
        panel.appendChild(el('h3', '', 'What the model noticed'));
        const list = el('ul', 'plain');
        issues.forEach(issue => list.appendChild(el('li', '', typeof issue === 'string' ? issue : JSON.stringify(issue))));
        panel.appendChild(list);
    }
}

const DETECTOR_NAMES = { classifier: 'Style of machine texts', curvature: 'Predictable words', both: 'Both together' };

// `result` is null while the parts are still coming in
function renderDetectors(result, parts) {
    const panel = document.getElementById('detectorsPanel');
    show('detectorsPanel', true);
    const percent = share => `${Math.round(share * 100)}%`;
    const row = (label, before, after) => {
        const tr = el('tr');
        tr.append(el('th', '', label), el('td', '', percent(before)), el('td', '', percent(after)));
        return tr;
    };
    const table = (first, rows) => {
        const node = el('table', 'table compare');
        const head = el('tr');
        head.append(el('th', '', first), el('th', '', 'Before'), el('th', '', 'After'));
        node.append(head, ...rows);
        return node;
    };

    panel.replaceChildren(el('h2', '', 'Detectors on this computer'));
    if (result) {
        panel.append(
            el('p', 'note', `The share of texts by people that look less like a machine’s. Above ${percent(result.limit)} a detector would call the text machine-written.`),
            table('Detector', Object.keys(result.before).map(name => row(DETECTOR_NAMES[name] || name, result.before[name], result.after[name])))
        );
    } else {
        const last = parts[parts.length - 1];
        panel.append(el('p', 'note', `${last.number} of ${last.of} parts are ready.`));
    }
    if (parts.length > 1) {
        panel.append(el('h3', '', 'Part by part'), table('Part', parts.map(p => row(`${p.number}, ${p.words} words`, p.before.both, p.after.both))));
    }
    if (result) {
        panel.append(
            el('p', 'note', 'Other detectors, such as the paid ones, can decide differently.'),
            el('p', 'note', 'The text is still written by a language model. If your school, employer or publisher asks, say so.')
        );
    }
}

function renderFacts(report) {
    const panel = document.getElementById('factsPanel');
    show('factsPanel', Boolean(report));
    if (!report) return;

    const { total, kept, missing, added } = report;
    panel.replaceChildren(
        el('h2', '', 'Facts after the rewrite'),
        el('p', 'note', total === 0
            ? 'The original has no numbers, names or long quotations to compare.'
            : `${kept} of ${total} numbers, names and quotations are still there.`)
    );

    [['Lost', missing], ['Not in the original', added]].forEach(([title, facts]) => {
        if (facts.length === 0) return;
        const list = el('ul', 'plain');
        facts.forEach(fact => list.appendChild(el('li', '', fact.text)));
        panel.append(el('h3', '', title), list);
    });
}

function renderMetrics(metrics) {
    const grid = document.getElementById('metricsGrid');
    grid.replaceChildren();
    show('metricsPanel', true);

    const items = [];
    const grade = (good, ok) => good ? 'good' : (ok ? 'warn' : 'bad');
    const percent = n => `${Number(n).toFixed(1)}%`;

    const sv = metrics.sentence_variance || {};
    if (sv.signal) {
        const level = { 'Likely human': 'good', 'Neutral': 'warn', 'Likely AI': 'bad' }[sv.signal];
        items.push({ label: 'Sentence length variety', value: sv.score, level, found: [sv.judgment] });
    }

    const ap = metrics.ai_phrases || {};
    if (ap.count !== undefined) {
        items.push({ label: 'AI phrases', value: ap.count, level: grade(ap.count === 0, ap.count <= 2), found: ap.phrases });
    }

    // both densities arrive as percentages
    const hd = metrics.hedging || {};
    if (hd.filler_density !== undefined) {
        items.push({ label: 'Filler words', value: percent(hd.filler_density), level: grade(hd.filler_density < 2, hd.filler_density < 4), found: hd.detected_fillers });
    }

    const vf = metrics.verb_frequency || {};
    if (vf.ai_verb_density_percentage !== undefined) {
        const density = vf.ai_verb_density_percentage;
        items.push({ label: 'AI-favoured verbs', value: percent(density), level: grade(density < 10, density < 20), found: vf.detected_ai_verbs });
    }

    const rep = metrics.repetition || {};
    if (rep.count !== undefined) {
        items.push({ label: 'Repeated phrases', value: rep.count, level: grade(rep.count === 0, rep.count <= 2), found: rep.samples });
    }

    const pp = metrics.punctuation_profile || {};
    if (pp.structure_ratio !== undefined) {
        items.push({ label: 'Formal punctuation share', value: percent(pp.structure_ratio * 100), level: grade(pp.structure_ratio < 0.7, pp.structure_ratio < 0.85) });
    }

    const VERDICTS = { good: 'Fine', warn: 'Watch', bad: 'Stands out' };
    items.forEach(item => {
        const row = el('tr');
        const name = el('th', '', item.label);
        name.scope = 'row';

        const found = [...new Set(item.found || [])];
        if (found.length > 0) {
            const extra = found.length > 8 ? ` and ${found.length - 8} more` : '';
            name.appendChild(el('span', 'found', found.slice(0, 8).join(', ') + extra));
        }

        row.append(name, el('td', '', String(item.value)), el('td', `verdict ${item.level}`, VERDICTS[item.level]));
        grid.appendChild(row);
    });
}

function renderParaAnalysis(rewrittenText, metrics) {
    const grid = document.getElementById('paraAnalysisGrid');
    grid.replaceChildren();

    const paragraphs = rewrittenText.split(/\n\n+/).filter(p => p.trim().length > 0);
    show('paraAnalysisPanel', paragraphs.length > 1);
    if (paragraphs.length <= 1) return;

    paragraphs.forEach(para => {
        const wordCount = para.trim().split(/\s+/).length;
        const sentences = para.split(/(?<=[.!?])\s+/).filter(s => s.trim());
        const avgSentLen = sentences.length > 0 ? Math.round(wordCount / sentences.length) : wordCount;

        const hasAiPhrase = (metrics.ai_phrases?.phrases || []).some(p => para.toLowerCase().includes(p));
        const sentLengths = sentences.map(s => s.split(/\s+/).length);
        const variance = sentLengths.length > 1 ?
            Math.round(sentLengths.reduce((sum, len) => sum + Math.pow(len - avgSentLen, 2), 0) / sentLengths.length) : 0;

        let verdict = ['good', 'Natural'];
        if (hasAiPhrase) verdict = ['bad', 'AI phrase'];
        else if (variance < 5 && sentences.length > 2) verdict = ['warn', 'Uniform'];
        else if (avgSentLen > 25) verdict = ['warn', 'Long sentences'];

        const row = el('tr');
        const excerpt = el('th');
        excerpt.scope = 'row';
        excerpt.append(
            el('span', 'excerpt', para.length > 80 ? para.substring(0, 80) + '…' : para),
            el('span', 'found', `${wordCount} words, ${sentences.length} sentences, ${avgSentLen} words per sentence`)
        );
        row.append(excerpt, el('td', `verdict ${verdict[0]}`, verdict[1]));
        grid.appendChild(row);
    });
}

/* ---------- differences ---------- */

const HIDDEN_CHARS = {
    '\u200B': 'zero-width space', '\u200C': 'zero-width non-joiner', '\u200D': 'zero-width joiner',
    '\uFEFF': 'byte-order mark', '\u2060': 'word joiner', '\u00AD': 'soft hyphen',
    '\u200E': 'left-to-right mark', '\u200F': 'right-to-left mark',
    '\u202A': 'direction mark', '\u202B': 'direction mark', '\u202C': 'direction mark',
    '\u202D': 'direction mark', '\u202E': 'direction mark',
};
const HIDDEN_CHAR_SPLIT = /([\u200B-\u200F\u202A-\u202E\u2060\u00AD\uFEFF])/;

// Appends a word, swapping any hidden character for a visible label.
function appendWithTraces(parent, word) {
    word.split(HIDDEN_CHAR_SPLIT).forEach(part => {
        if (!part) return;
        parent.append(HIDDEN_CHARS[part] ? el('span', 'trace-char', HIDDEN_CHARS[part]) : part);
    });
}

function buildDiffView(original, rewritten, originalLabel, rewrittenLabel) {
    const origWords = original.split(/([^\S\uFEFF]+)/);
    const newWords = rewritten.split(/([^\S\uFEFF]+)/);
    const origSet = new Set(origWords);
    const newSet = new Set(newWords);

    const column = (label, words, otherSet, tag, className) => {
        const section = el('section');
        section.appendChild(el('h3', '', label));
        const body = el('div');
        words.forEach(word => {
            if (!word.trim() || otherSet.has(word)) {
                appendWithTraces(body, word);
            } else {
                const change = el(tag, className);
                appendWithTraces(change, word);
                body.appendChild(change);
            }
        });
        section.appendChild(body);
        return section;
    };

    document.getElementById('diffView').replaceChildren(
        column(originalLabel, origWords, newSet, 'del', 'diff-removed'),
        column(rewrittenLabel, newWords, origSet, 'ins', 'diff-added')
    );
}

// Tab Switching
function switchTab(tab) {
    const isText = tab === 'text';
    show('finalResult', isText);
    show('diffView', !isText);

    [['tabText', isText], ['tabDiff', !isText]].forEach(([id, active]) => {
        const button = document.getElementById(id);
        button.classList.toggle('tab-active', active);
        button.classList.toggle('tab-inactive', !active);
        button.setAttribute('aria-selected', String(active));
    });
}

function reset() {
    showInput();
    hideNotice();
    document.getElementById('rawText').value = '';
    document.getElementById('rawText').dispatchEvent(new Event('input'));
    document.getElementById('fileInput').value = '';
    switchTab('text');
    _originalText = '';
    _rewrittenText = '';
    if (typeof OCR !== 'undefined') OCR.clearPreview();
}

function clearText() {
    document.getElementById('rawText').value = '';
    document.getElementById('rawText').dispatchEvent(new Event('input'));
    if (typeof OCR !== 'undefined') OCR.clearPreview();
}

async function copyResult() {
    const text = document.getElementById('finalResult').value;
    if (!text) return;

    try {
        await navigator.clipboard.writeText(text);
        const btn = document.getElementById('copyBtn');
        if (btn.dataset.busy) return;
        btn.dataset.busy = '1';
        const originalHTML = btn.innerHTML;
        btn.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-check" /></svg>Copied';
        setTimeout(() => { btn.innerHTML = originalHTML; delete btn.dataset.busy; }, 2000);
    } catch (err) {
        console.error('Failed to copy:', err);
        showNotice('Copying was blocked by the browser. Select the text and copy it yourself.');
    }
}

// Close the download menu after a choice or a click elsewhere
document.addEventListener('click', (e) => {
    const menu = document.getElementById('downloadMenu');
    if (menu.open && !e.target.closest('summary')) menu.open = false;
});
