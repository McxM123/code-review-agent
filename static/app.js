(function () {
    'use strict';

    const App = {
        state: {
            currentPage: 'dashboard',
            currentReviewId: null,
            currentFixContext: null,
            currentExportData: null,
            theme: localStorage.getItem('theme') || 'dark',
            token: localStorage.getItem('cr_token') || null,
            username: localStorage.getItem('cr_username') || null,
            pollingTimers: {},
            activeRequests: 0,
            historyPage: 1,
            historyStatus: '',
            historySearch: '',
        },

        init() {
            this.applyTheme(this.state.theme);
            this.bindThemeToggle();
            this.bindNavigation();
            this.bindMobileMenu();
            this.bindReviewForm();
            this.bindScanForm();
            this.bindDiffForm();
            this.bindAuth();
            this.bindHistory();
            this.bindRules();
            this.bindKeyboardShortcuts();
            this.bindLineNumbers();
            this.bindDragDrop();
            this.bindPasteExample();
            this.bindFilePathDetection();
            this.updateAuthUI();
            this.handleRoute();
            window.addEventListener('hashchange', () => this.handleRoute());
            this.loadDashboard();
        },

        // ── Utilities ──────────────────────────────────────
        escapeHtml(str) {
            if (!str) return '';
            const div = document.createElement('div');
            div.textContent = str;
            return div.innerHTML;
        },

        debounce(fn, ms) {
            let timer;
            return function (...args) {
                clearTimeout(timer);
                timer = setTimeout(() => fn.apply(this, args), ms);
            };
        },

        $(sel) { return document.querySelector(sel); },
        $$(sel) { return document.querySelectorAll(sel); },

        // ── API Layer ──────────────────────────────────────
        async api(url, options = {}) {
            const controller = new AbortController();
            const timeout = setTimeout(() => controller.abort(), options.timeout || 60000);
            const retries = options.retries || 0;

            const headers = { ...(options.headers || {}) };
            if (this.state.token) {
                headers['Authorization'] = 'Bearer ' + this.state.token;
            }

            const doFetch = async (attempt) => {
                this.showProgress();
                try {
                    const res = await fetch(url, {
                        ...options,
                        headers,
                        signal: controller.signal,
                    });

                    if (res.status === 401) {
                        this.state.token = null;
                        this.state.username = null;
                        localStorage.removeItem('cr_token');
                        localStorage.removeItem('cr_username');
                        this.updateAuthUI();
                        Toast.error('认证失败，请重新登录');
                        this.openAuthModal();
                        throw new Error('Unauthorized');
                    }

                    if (res.status === 429) {
                        Toast.warning('请求过于频繁，请稍后重试');
                        throw new Error('Rate limited');
                    }

                    if (!res.ok) {
                        const err = await res.json().catch(() => ({}));
                        throw new Error(err.detail || `HTTP ${res.status}`);
                    }

                    return await res.json();
                } catch (err) {
                    if (err.name === 'AbortError') {
                        Toast.error('请求超时，请重试');
                        throw err;
                    }
                    if (attempt < retries && !['Unauthorized', 'Rate limited'].includes(err.message)) {
                        await new Promise(r => setTimeout(r, 1000 * (attempt + 1)));
                        return doFetch(attempt + 1);
                    }
                    throw err;
                } finally {
                    clearTimeout(timeout);
                    this.hideProgress();
                }
            };

            return doFetch(0);
        },

        showProgress() {
            this.state.activeRequests++;
            this.$('#global-progress').classList.add('active');
        },

        hideProgress() {
            this.state.activeRequests = Math.max(0, this.state.activeRequests - 1);
            if (this.state.activeRequests === 0) {
                this.$('#global-progress').classList.remove('active');
            }
        },

        // ── Theme ──────────────────────────────────────────
        applyTheme(theme) {
            document.documentElement.setAttribute('data-theme', theme);
            this.state.theme = theme;
            localStorage.setItem('theme', theme);
        },

        bindThemeToggle() {
            this.$('#theme-toggle').addEventListener('click', () => {
                const next = this.state.theme === 'dark' ? 'light' : 'dark';
                this.applyTheme(next);
                Toast.info(next === 'dark' ? '已切换为暗色主题' : '已切换为亮色主题');
            });
        },

        // ── Routing ────────────────────────────────────────
        handleRoute() {
            const hash = location.hash.replace('#', '') || 'dashboard';
            const [page, ...params] = hash.split('/');
            const validPages = ['dashboard', 'review', 'history', 'rule-scan', 'diff-analysis', 'rules', 'agents', 'models'];
            const target = validPages.includes(page) ? page : 'dashboard';
            this.navigateTo(target, false);

            if (target === 'review' && params[0]) {
                this.state.currentReviewId = params[0];
            }
        },

        navigateTo(page, pushState = true) {
            this.$$('.page').forEach(p => p.classList.remove('active'));
            this.$$('.nav-links li').forEach(li => li.classList.remove('active'));

            const pageEl = this.$('#page-' + page);
            const navEl = this.$(`.nav-links li[data-page="${page}"]`);
            if (pageEl) pageEl.classList.add('active');
            if (navEl) navEl.classList.add('active');

            const titles = {
                dashboard: '仪表盘',
                review: '代码审查',
                history: '审查记录',
                'rule-scan': '规则扫描',
                'diff-analysis': 'Diff 分析',
                rules: '规则管理',
                agents: '代理状态',
                models: '模型管理',
            };
            this.$('#page-title').textContent = titles[page] || '仪表盘';
            this.state.currentPage = page;

            if (pushState) {
                history.pushState(null, '', '#' + page);
            }

            this.closeMobileMenu();
            this.onPageEnter(page);
        },

        onPageEnter(page) {
            switch (page) {
                case 'dashboard': this.loadDashboard(); break;
                case 'history': this.loadHistory(); break;
                case 'rules': this.loadRules(); break;
                case 'agents': this.loadAgents(); break;
                case 'models': this.loadModels(); break;
            }
        },

        // ── Navigation ─────────────────────────────────────
        bindNavigation() {
            this.$$('.nav-links li').forEach(li => {
                li.addEventListener('click', () => {
                    const page = li.getAttribute('data-page');
                    if (page) this.navigateTo(page);
                });
                li.addEventListener('keydown', (e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        li.click();
                    }
                });
            });
        },

        // ── Mobile Menu ────────────────────────────────────
        bindMobileMenu() {
            const btn = this.$('#mobile-menu-btn');
            const overlay = this.$('#sidebar-overlay');
            btn.addEventListener('click', () => this.toggleMobileMenu());
            overlay.addEventListener('click', () => this.closeMobileMenu());
        },

        toggleMobileMenu() {
            this.$('.sidebar').classList.toggle('open');
            this.$('#sidebar-overlay').classList.toggle('visible');
        },

        closeMobileMenu() {
            this.$('.sidebar').classList.remove('open');
            this.$('#sidebar-overlay').classList.remove('visible');
        },

        // ── Auth ───────────────────────────────────────────
        bindAuth() {
            this.$('#user-btn').addEventListener('click', () => {
                if (this.state.token) {
                    this.showUserMenu();
                } else {
                    this.openAuthModal();
                }
            });

            this.$$('#auth-modal .modal-tab').forEach(tab => {
                tab.addEventListener('click', () => {
                    this.$$('#auth-modal .modal-tab').forEach(t => {
                        t.classList.remove('active');
                        t.setAttribute('aria-selected', 'false');
                    });
                    tab.classList.add('active');
                    tab.setAttribute('aria-selected', 'true');
                    const target = tab.getAttribute('data-tab');
                    this.$('#login-form').style.display = target === 'login' ? 'flex' : 'none';
                    this.$('#register-form').style.display = target === 'register' ? 'flex' : 'none';
                    this.$('#auth-modal-title').textContent = target === 'login' ? '登录' : '注册';
                });
            });

            this.$('#login-form').addEventListener('submit', async (e) => {
                e.preventDefault();
                const username = this.$('#login-username').value.trim();
                const apiKey = this.$('#login-api-key').value.trim();
                if (!username) return Toast.warning('请输入用户名');

                try {
                    if (apiKey) {
                        const data = await this.api('/api/auth/verify', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json', 'X-API-Key': apiKey },
                        });
                        if (data.valid) {
                            this.state.token = apiKey;
                            this.state.username = data.user.username || username;
                            localStorage.setItem('cr_token', apiKey);
                            localStorage.setItem('cr_username', this.state.username);
                            this.updateAuthUI();
                            this.closeAuthModal();
                            Toast.success('登录成功');
                        } else {
                            Toast.error('API Key 无效');
                        }
                    } else {
                        this.state.username = username;
                        localStorage.setItem('cr_username', username);
                        this.updateAuthUI();
                        this.closeAuthModal();
                        Toast.success('已设置用户名（无认证模式）');
                    }
                } catch (err) {
                    Toast.error('登录失败: ' + err.message);
                }
            });

            this.$('#register-form').addEventListener('submit', async (e) => {
                e.preventDefault();
                const username = this.$('#reg-username').value.trim();
                const email = this.$('#reg-email').value.trim();
                const role = this.$('#reg-role').value;
                if (!username || !email) return Toast.warning('请填写完整信息');

                try {
                    const data = await this.api('/api/auth/register', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ username, email, role }),
                    });
                    this.$('#apikey-value').textContent = data.api_key;
                    this.$('#apikey-modal').style.display = 'flex';
                    this.state.token = data.api_key;
                    this.state.username = data.user.username;
                    localStorage.setItem('cr_token', data.api_key);
                    localStorage.setItem('cr_username', data.user.username);
                    this.updateAuthUI();
                    this.closeAuthModal();
                    Toast.success('注册成功');
                } catch (err) {
                    Toast.error('注册失败: ' + err.message);
                }
            });
        },

        openAuthModal() {
            this.$('#auth-modal').style.display = 'flex';
            this.$('#login-username').focus();
        },

        closeAuthModal() {
            this.$('#auth-modal').style.display = 'none';
        },

        showUserMenu() {
            if (confirm('是否退出登录？')) {
                this.state.token = null;
                this.state.username = null;
                localStorage.removeItem('cr_token');
                localStorage.removeItem('cr_username');
                this.updateAuthUI();
                Toast.info('已退出登录');
            }
        },

        updateAuthUI() {
            const nameEl = this.$('#user-btn-name');
            if (this.state.username) {
                nameEl.textContent = this.state.username;
            } else {
                nameEl.textContent = '';
            }
        },

        copyApiKey() {
            const key = this.$('#apikey-value').textContent;
            navigator.clipboard.writeText(key).then(() => Toast.success('已复制到剪贴板'));
        },

        // ── Keyboard Shortcuts ─────────────────────────────
        bindKeyboardShortcuts() {
            document.addEventListener('keydown', (e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                    if (this.state.currentPage === 'review') {
                        e.preventDefault();
                        this.$('#review-form').dispatchEvent(new Event('submit'));
                    }
                }
                if (e.key === 'Escape') {
                    this.closeAuthModal();
                    this.closeExportModal();
                    this.$('#apikey-modal').style.display = 'none';
                    this.closeMobileMenu();
                }
            });
        },

        // ── Code Editor Enhancements ───────────────────────
        bindLineNumbers() {
            const textarea = this.$('#code-input');
            const lineNums = this.$('#line-numbers');

            const update = () => {
                const lines = textarea.value.split('\n').length;
                lineNums.textContent = Array.from({ length: lines }, (_, i) => i + 1).join('\n');
            };

            textarea.addEventListener('input', update);
            textarea.addEventListener('scroll', () => {
                lineNums.scrollTop = textarea.scrollTop;
            });

            textarea.addEventListener('keydown', (e) => {
                if (e.key === 'Tab') {
                    e.preventDefault();
                    const start = textarea.selectionStart;
                    const end = textarea.selectionEnd;
                    textarea.value = textarea.value.substring(0, start) + '    ' + textarea.value.substring(end);
                    textarea.selectionStart = textarea.selectionEnd = start + 4;
                    update();
                }
            });

            update();
        },

        bindDragDrop() {
            const wrap = this.$('#code-editor-wrap');
            const textarea = this.$('#code-input');

            ['dragenter', 'dragover'].forEach(evt => {
                wrap.addEventListener(evt, (e) => {
                    e.preventDefault();
                    wrap.classList.add('drag-over');
                });
            });

            ['dragleave', 'drop'].forEach(evt => {
                wrap.addEventListener(evt, (e) => {
                    e.preventDefault();
                    wrap.classList.remove('drag-over');
                });
            });

            wrap.addEventListener('drop', (e) => {
                const file = e.dataTransfer.files[0];
                if (!file) return;
                const reader = new FileReader();
                reader.onload = (ev) => {
                    textarea.value = ev.target.result;
                    textarea.dispatchEvent(new Event('input'));
                    this.$('#file-path').value = file.name;
                    this.autoDetectLanguage(file.name);
                    Toast.success('文件已加载: ' + file.name);
                };
                reader.readAsText(file);
            });
        },

        bindPasteExample() {
            this.$('#paste-example-btn').addEventListener('click', () => {
                const examples = [
                    { lang: 'python', code: 'import os\nimport subprocess\n\ndef read_file(path):\n    with open(path, "r") as f:\n        return f.read()\n\ndef run_command(cmd):\n    result = subprocess.call(cmd, shell=True)\n    return result\n\npassword = "admin123"\n\ndef get_user_input():\n    user_input = input("Enter command: ")\n    os.system(user_input)' },
                    { lang: 'javascript', code: 'const express = require("express");\nconst app = express();\n\napp.get("/user/:id", (req, res) => {\n    const userId = req.params.id;\n    const query = `SELECT * FROM users WHERE id = ${userId}`;\n    db.query(query, (err, results) => {\n        res.json(results);\n    });\n});\n\nconst API_KEY = "sk-1234567890abcdef";\n\ndocument.getElementById("output").innerHTML = userInput;' },
                ];
                const example = examples[Math.floor(Math.random() * examples.length)];
                this.$('#code-input').value = example.code;
                this.$('#code-input').dispatchEvent(new Event('input'));
                this.$('#language').value = example.lang;
                Toast.info('已粘贴示例代码');
            });
        },

        bindFilePathDetection() {
            this.$('#file-path').addEventListener('input', this.debounce((e) => {
                this.autoDetectLanguage(e.target.value);
            }, 300));
        },

        autoDetectLanguage(path) {
            if (!path) return;
            const ext = path.split('.').pop().toLowerCase();
            const map = {
                py: 'python', js: 'javascript', ts: 'typescript', tsx: 'typescript',
                java: 'java', go: 'go', rs: 'rust', cpp: 'cpp', cc: 'cpp', cxx: 'cpp',
                c: 'c', h: 'c',
            };
            if (map[ext]) {
                this.$('#language').value = map[ext];
                if (this.$('#scan-language')) this.$('#scan-language').value = map[ext];
            }
        },

        // ── Dashboard ──────────────────────────────────────
        async loadDashboard() {
            try {
                const stats = await this.api('/api/stats', { retries: 1 });
                this.$('#stat-total').textContent = stats.total_reviews;
                this.$('#stat-pending').textContent = stats.pending_reviews;
                this.$('#stat-completed').textContent = stats.completed_reviews;
                this.$('#stat-findings').textContent = stats.total_findings;

                this.renderSeverityChart(stats.by_severity);
                this.renderTypeChart(stats.by_type);
            } catch (err) {
                console.error('Dashboard stats error:', err);
            }

            try {
                const reviews = await this.api('/api/reviews?limit=5', { retries: 1 });
                this.renderRecentReviews(reviews);
            } catch (err) {
                console.error('Recent reviews error:', err);
            }
        },

        renderSeverityChart(bySeverity) {
            const el = this.$('#severity-chart');
            if (!bySeverity || Object.keys(bySeverity).length === 0) {
                el.innerHTML = '<div class="empty-state"><svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3"><circle cx="12" cy="12" r="10"/></svg><p>暂无数据</p></div>';
                return;
            }
            const max = Math.max(...Object.values(bySeverity));
            const order = ['critical', 'high', 'medium', 'low', 'info'];
            el.innerHTML = order
                .filter(k => bySeverity[k] > 0)
                .map(k => {
                    const count = bySeverity[k];
                    const pct = Math.max(10, (count / max) * 100);
                    return `<div class="severity-row">
                        <span class="severity-label">${k}</span>
                        <div class="severity-bar-bg">
                            <div class="severity-bar ${k}" style="width:${pct}%">${count}</div>
                        </div>
                    </div>`;
                }).join('');
        },

        renderTypeChart(byType) {
            const el = this.$('#type-chart');
            if (!byType || Object.keys(byType).length === 0) {
                el.innerHTML = '<div class="empty-state"><svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3"><circle cx="12" cy="12" r="10"/></svg><p>暂无数据</p></div>';
                return;
            }
            const max = Math.max(...Object.values(byType));
            el.innerHTML = Object.entries(byType)
                .filter(([, v]) => v > 0)
                .map(([k, count]) => {
                    const pct = Math.max(10, (count / max) * 100);
                    return `<div class="type-row">
                        <span class="type-label">${this.escapeHtml(k)}</span>
                        <div class="type-bar-bg">
                            <div class="type-bar ${k}" style="width:${pct}%">${count}</div>
                        </div>
                    </div>`;
                }).join('');
        },

        renderRecentReviews(reviews) {
            const el = this.$('#recent-reviews');
            if (!reviews || reviews.length === 0) {
                el.innerHTML = '<div class="empty-state"><svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg><p>暂无审查记录</p><button class="btn btn-primary btn-sm" onclick="App.navigateTo(\'review\')">开始你的第一次审查 →</button></div>';
                return;
            }
            el.innerHTML = reviews.map(r => `
                <div class="history-item" onclick="App.navigateTo('history')">
                    <div class="history-info">
                        <div class="history-title">${this.escapeHtml(r.title)}</div>
                        <div class="history-meta">${this.escapeHtml(r.language || '')} · ${this.escapeHtml(r.file_path || '')}</div>
                    </div>
                    <span class="history-status status-${r.status}">${r.status}</span>
                </div>
            `).join('');
        },

        // ── Code Review ────────────────────────────────────
        bindReviewForm() {
            this.$('#review-form').addEventListener('submit', async (e) => {
                e.preventDefault();
                const code = this.$('#code-input').value.trim();
                if (!code) return Toast.warning('请输入代码');

                const btn = this.$('#submit-btn');
                btn.disabled = true;
                btn.querySelector('.btn-text').style.display = 'none';
                btn.querySelector('.btn-loading').style.display = 'inline-flex';

                try {
                    const data = await this.api('/api/review', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            code,
                            file_path: this.$('#file-path').value || undefined,
                            language: this.$('#language').value || undefined,
                        }),
                        timeout: 120000,
                    });

                    this.state.currentReviewId = data.id;
                    this.state.currentFixContext = { code, findings: data.findings || [] };
                    this.renderReviewResult(data);
                    Toast.success('审查完成');
                } catch (err) {
                    Toast.error('审查失败: ' + err.message);
                } finally {
                    btn.disabled = false;
                    btn.querySelector('.btn-text').style.display = '';
                    btn.querySelector('.btn-loading').style.display = 'none';
                }
            });

            this.$('#auto-fix-btn').addEventListener('click', () => this.generateFix());
            this.$('#export-result-btn').addEventListener('click', () => this.openExportModal());
        },

        renderReviewResult(data) {
            const container = this.$('#review-result');
            container.style.display = 'block';

            const findings = data.findings || [];
            const crit = findings.filter(f => f.severity === 'critical').length;
            const high = findings.filter(f => f.severity === 'high').length;
            const med = findings.filter(f => f.severity === 'medium').length;
            const low = findings.filter(f => f.severity === 'low').length;
            const info = findings.filter(f => !f.severity || f.severity === 'info').length;
            const total = findings.length;

            const score = Math.max(0, Math.min(100, 100 - crit * 20 - high * 10 - med * 4 - low * 1));
            const circumference = 2 * Math.PI * 52;
            const offset = circumference - (score / 100) * circumference;
            const scoreColor = score >= 90 ? '#22c55e' : score >= 70 ? '#3b82f6' : score >= 50 ? '#f59e0b' : '#ef4444';
            const gradeLabel = score >= 90 ? '优秀' : score >= 70 ? '良好' : score >= 50 ? '一般' : '较差';
            const gradeClass = score >= 90 ? 'excellent' : score >= 70 ? 'good' : score >= 50 ? 'fair' : 'poor';

            const maxSev = Math.max(crit, high, med, low, info, 1);

            const byType = {};
            findings.forEach(f => {
                const t = f.type || 'other';
                byType[t] = (byType[t] || 0) + 1;
            });
            const typeIcons = { security: '🛡️', performance: '⚡', bug: '🐛', style: '🎨', maintainability: '🔧', complexity: '🧩', documentation: '📝', other: '📌' };
            const topTypes = Object.entries(byType).sort((a, b) => b[1] - a[1]).slice(0, 6);

            const scorePanel = this.$('#result-score-panel');
            scorePanel.innerHTML = `
                <div class="score-ring-wrap">
                    <div class="score-ring">
                        <svg width="120" height="120" viewBox="0 0 120 120">
                            <circle class="score-ring-bg" cx="60" cy="60" r="52"/>
                            <circle class="score-ring-fill" cx="60" cy="60" r="52"
                                stroke="${scoreColor}"
                                stroke-dasharray="${circumference}"
                                stroke-dashoffset="${circumference}"
                                style="stroke-dashoffset: ${offset}"/>
                        </svg>
                        <div class="score-ring-text">
                            <span class="score-ring-value" style="color:${scoreColor}">${score}</span>
                            <span class="score-ring-label">质量评分</span>
                        </div>
                    </div>
                    <span class="score-grade ${gradeClass}">${gradeLabel}</span>
                </div>
                <div class="score-details">
                    <div class="score-detail-row">
                        <div class="score-detail-header">
                            <span class="score-detail-label">🔴 严重 (Critical)</span>
                            <span class="score-detail-value">${crit}</span>
                        </div>
                        <div class="score-bar-track"><div class="score-bar-fill critical" style="width:${(crit/maxSev)*100}%"></div></div>
                    </div>
                    <div class="score-detail-row">
                        <div class="score-detail-header">
                            <span class="score-detail-label">🟠 高 (High)</span>
                            <span class="score-detail-value">${high}</span>
                        </div>
                        <div class="score-bar-track"><div class="score-bar-fill high" style="width:${(high/maxSev)*100}%"></div></div>
                    </div>
                    <div class="score-detail-row">
                        <div class="score-detail-header">
                            <span class="score-detail-label">🟡 中 (Medium)</span>
                            <span class="score-detail-value">${med}</span>
                        </div>
                        <div class="score-bar-track"><div class="score-bar-fill medium" style="width:${(med/maxSev)*100}%"></div></div>
                    </div>
                    <div class="score-detail-row">
                        <div class="score-detail-header">
                            <span class="score-detail-label">🔵 低 (Low)</span>
                            <span class="score-detail-value">${low}</span>
                        </div>
                        <div class="score-bar-track"><div class="score-bar-fill low" style="width:${(low/maxSev)*100}%"></div></div>
                    </div>
                    <div class="score-stats-grid">
                        ${topTypes.map(([t, c]) => `
                            <div class="score-stat-item">
                                <span class="score-stat-icon">${typeIcons[t] || '📌'}</span>
                                <span class="score-stat-count">${c}</span>
                                <span class="score-stat-label">${this.escapeHtml(t)}</span>
                            </div>
                        `).join('')}
                    </div>
                </div>
            `;

            const sevTotal = crit + high + med + low || 1;
            this.$('#result-summary').innerHTML = `
                <div class="summary-box">
                    <strong>共发现 ${total} 个问题</strong>
                    ${data.summary ? `<br><span style="color:var(--text-dim);font-size:13px;line-height:1.7">${this.escapeHtml(data.summary)}</span>` : ''}
                    <div class="severity-bar">
                        ${crit > 0 ? `<div class="severity-bar-segment critical" style="width:${(crit/sevTotal)*100}%"></div>` : ''}
                        ${high > 0 ? `<div class="severity-bar-segment high" style="width:${(high/sevTotal)*100}%"></div>` : ''}
                        ${med > 0 ? `<div class="severity-bar-segment medium" style="width:${(med/sevTotal)*100}%"></div>` : ''}
                        ${low > 0 ? `<div class="severity-bar-segment low" style="width:${(low/sevTotal)*100}%"></div>` : ''}
                    </div>
                    <div style="display:flex;gap:16px;flex-wrap:wrap;font-size:12px;margin-top:4px">
                        <span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#ef4444;margin-right:4px"></span>严重 ${crit}</span>
                        <span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#f97316;margin-right:4px"></span>高 ${high}</span>
                        <span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#f59e0b;margin-right:4px"></span>中 ${med}</span>
                        <span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#3b82f6;margin-right:4px"></span>低 ${low}</span>
                    </div>
                </div>
            `;

            if (findings.length > 0) {
                const types = [...new Set(findings.map(f => f.type || 'other'))];
                this.$('#result-filter').style.display = 'flex';
                this.$('#result-filter').innerHTML =
                    `<button class="filter-chip active" data-type="" onclick="App.filterFindings('')">全部 ${total}</button>` +
                    types.map(t => `<button class="filter-chip" data-type="${this.escapeHtml(t)}" onclick="App.filterFindings('${this.escapeHtml(t)}')">${this.escapeHtml(t)} ${byType[t] || 0}</button>`).join('');
            } else {
                this.$('#result-filter').style.display = 'none';
            }

            this.renderFindings(findings, '');
        },

        filterFindings(type) {
            this.$$('#result-filter .filter-chip').forEach(c => c.classList.remove('active'));
            this.$(`#result-filter .filter-chip[data-type="${type}"]`).classList.add('active');
            const reviewId = this.state.currentReviewId;
            this.api(`/api/reviews/${reviewId}`).then(data => {
                this.renderFindings(data.findings || [], type);
            });
        },

        renderFindings(findings, filterType) {
            const el = this.$('#result-findings');
            const filtered = filterType ? findings.filter(f => (f.type || 'other') === filterType) : findings;
            if (filtered.length === 0) {
                el.innerHTML = '<div class="empty-state"><p>没有发现任何问题 🎉</p></div>';
                return;
            }
            const sevIcons = { critical: '🔴', high: '🟠', medium: '🟡', low: '🔵', info: 'ℹ️' };
            el.innerHTML = filtered.map(f => `
                <div class="finding-item" data-severity="${this.escapeHtml(f.severity || 'info')}" onclick="this.classList.toggle('expanded')">
                    <div class="finding-header">
                        <span class="finding-title">${sevIcons[f.severity] || 'ℹ️'} ${this.escapeHtml(f.title)}</span>
                        <div class="finding-meta">
                            <span class="badge badge-${this.escapeHtml(f.severity || 'info')}">${this.escapeHtml((f.severity || 'info').toUpperCase())}</span>
                            <span class="badge badge-info">${this.escapeHtml(f.type || 'other')}</span>
                        </div>
                        <span class="finding-toggle-icon" aria-hidden="true">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="6 9 12 15 18 9"/></svg>
                        </span>
                    </div>
                    <div class="finding-body">
                        <div class="finding-desc">${this.escapeHtml(f.description)}</div>
                        ${f.file_path ? `<div class="finding-file">${this.escapeHtml(f.file_path)}${f.line_number ? ':' + f.line_number : ''}</div>` : ''}
                        ${f.code_snippet ? `<div class="code-snippet">${this.escapeHtml(f.code_snippet)}</div>` : ''}
                        ${f.suggestion ? `<div class="finding-suggestion"><strong>💡 建议:</strong> ${this.escapeHtml(f.suggestion)}</div>` : ''}
                    </div>
                </div>
            `).join('');
        },

        async generateFix() {
            const reviewId = this.state.currentReviewId;
            if (!reviewId) return Toast.warning('没有可修复的审查结果');
            const fixBtn = this.$('#auto-fix-btn');
            fixBtn.disabled = true;
            try {
                const data = await this.api('/api/fix/generate', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ review_id: reviewId }),
                    timeout: 120000,
                });
                this.renderAutoFix(data);
                Toast.success('修复建议已生成');
            } catch (err) {
                Toast.error('生成修复失败: ' + err.message);
            } finally {
                fixBtn.disabled = false;
            }
        },

        renderAutoFix(data) {
            const container = this.$('#auto-fix-result');
            container.style.display = 'block';
            const fixes = data.fixes || [];
            if (fixes.length === 0) {
                this.$('#auto-fix-content').innerHTML = '<div class="empty-state"><p>没有可自动修复的问题</p></div>';
                return;
            }
            this.$('#auto-fix-content').innerHTML = fixes.map(fix => `
                <div class="auto-fix-item">
                    <div class="auto-fix-title">${this.escapeHtml(fix.description)}</div>
                    ${fix.explanation ? `<div class="auto-fix-desc">${this.escapeHtml(fix.explanation)}</div>` : ''}
                    ${fix.fixed_code ? `<div class="auto-fix-code">${this.escapeHtml(fix.fixed_code)}</div>` : ''}
                    ${fix.can_auto_apply ? `<button class="btn btn-primary btn-sm" onclick="App.applyFix('${this.escapeHtml(fix.finding_id)}')">应用修复</button>` : ''}
                </div>
            `).join('');
        },

        async applyFix(findingId) {
            const reviewId = this.state.currentReviewId;
            if (!reviewId) return;
            try {
                await this.api('/api/fix/apply', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ review_id: reviewId, finding_id: findingId }),
                });
                Toast.success('修复已应用');
            } catch (err) {
                Toast.error('应用修复失败: ' + err.message);
            }
        },

        // ── Export ─────────────────────────────────────────
        openExportModal() {
            this.$('#export-modal').style.display = 'flex';
        },

        closeExportModal() {
            this.$('#export-modal').style.display = 'none';
        },

        async exportAs(format) {
            const reviewId = this.state.currentReviewId;
            if (!reviewId) return Toast.warning('没有可导出的审查结果');
            this.closeExportModal();
            try {
                const data = await this.api(`/api/reviews/${reviewId}/export?format=${format}`);
                const blob = new Blob([data.content], { type: data.content_type });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = data.filename;
                a.click();
                URL.revokeObjectURL(url);
                Toast.success('导出成功');
            } catch (err) {
                Toast.error('导出失败: ' + err.message);
            }
        },

        // ── Rule Scan ──────────────────────────────────────
        bindScanForm() {
            this.$('#scan-form').addEventListener('submit', async (e) => {
                e.preventDefault();
                const code = this.$('#scan-code-input').value.trim();
                if (!code) return Toast.warning('请输入代码');

                const categories = [...this.$$('#scan-categories input:checked')].map(cb => cb.value);

                const btn = this.$('#scan-btn');
                btn.disabled = true;
                btn.querySelector('.btn-text').style.display = 'none';
                btn.querySelector('.btn-loading').style.display = 'inline-flex';

                try {
                    const data = await this.api('/api/scan', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            code,
                            file_path: this.$('#scan-file-path').value || undefined,
                            language: this.$('#scan-language').value || undefined,
                            categories: categories.length > 0 ? categories : undefined,
                        }),
                    });

                    this.renderScanResult(data);
                    Toast.success('扫描完成');
                } catch (err) {
                    Toast.error('扫描失败: ' + err.message);
                } finally {
                    btn.disabled = false;
                    btn.querySelector('.btn-text').style.display = '';
                    btn.querySelector('.btn-loading').style.display = 'none';
                }
            });
        },

        renderScanResult(data) {
            const container = this.$('#scan-result');
            container.style.display = 'block';
            const findings = data.findings || [];
            this.$('#scan-result-count').textContent = `${findings.length} 个问题`;

            this.$('#scan-result-summary').innerHTML = `
                <div class="summary-box">
                    <strong>扫描结果:</strong> 共发现 <strong>${findings.length}</strong> 个问题 ·
                    严重 ${data.summary?.critical || 0} ·
                    高 ${data.summary?.high || 0} ·
                    中 ${data.summary?.medium || 0} ·
                    低 ${data.summary?.low || 0}
                    ${data.language_detected ? ` · 检测语言: <strong>${this.escapeHtml(data.language_detected)}</strong>` : ''}
                </div>
            `;

            if (findings.length === 0) {
                this.$('#scan-result-findings').innerHTML = '<div class="empty-state"><p>没有发现问题，代码质量良好 🎉</p></div>';
                return;
            }

            this.$('#scan-result-findings').innerHTML = findings.map(f => `
                <div class="finding-item" onclick="this.classList.toggle('expanded')">
                    <div class="finding-header">
                        <span class="finding-title">${this.escapeHtml(f.title)}</span>
                        <div class="finding-meta">
                            <span class="badge badge-${this.escapeHtml(f.severity || 'info')}">${this.escapeHtml((f.severity || 'info').toUpperCase())}</span>
                            <span class="badge badge-info">${this.escapeHtml(f.type || 'other')}</span>
                        </div>
                        <span class="finding-toggle-icon" aria-hidden="true">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="6 9 12 15 18 9"/></svg>
                        </span>
                    </div>
                    <div class="finding-body">
                        <div class="finding-desc">${this.escapeHtml(f.description)}</div>
                        ${f.file_path ? `<div class="finding-file">${this.escapeHtml(f.file_path)}${f.line_number ? ':' + f.line_number : ''}</div>` : ''}
                        ${f.code_snippet ? `<div class="code-snippet">${this.escapeHtml(f.code_snippet)}</div>` : ''}
                    </div>
                </div>
            `).join('');
        },

        // ── Diff Analysis ──────────────────────────────────
        bindDiffForm() {
            this.$('#diff-form').addEventListener('submit', async (e) => {
                e.preventDefault();
                const diff = this.$('#diff-input').value.trim();
                if (!diff) return Toast.warning('请输入 Diff 内容');

                const btn = this.$('#diff-btn');
                btn.disabled = true;
                btn.querySelector('.btn-text').style.display = 'none';
                btn.querySelector('.btn-loading').style.display = 'inline-flex';

                try {
                    const data = await this.api('/api/diff/analyze', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ diff_content: diff }),
                    });

                    this.renderDiffResult(data);
                    Toast.success('Diff 分析完成');
                } catch (err) {
                    Toast.error('分析失败: ' + err.message);
                } finally {
                    btn.disabled = false;
                    btn.querySelector('.btn-text').style.display = '';
                    btn.querySelector('.btn-loading').style.display = 'none';
                }
            });
        },

        renderDiffResult(data) {
            const container = this.$('#diff-result');
            container.style.display = 'block';

            const stats = data.stats || {};
            const files = data.files_changed || [];

            this.$('#diff-result-content').innerHTML = `
                <div class="diff-stats">
                    <div class="diff-stat">
                        <div class="diff-stat-value">${files.length}</div>
                        <div class="diff-stat-label">文件</div>
                    </div>
                    <div class="diff-stat">
                        <div class="diff-stat-value additions">+${stats.total_additions || 0}</div>
                        <div class="diff-stat-label">新增</div>
                    </div>
                    <div class="diff-stat">
                        <div class="diff-stat-value deletions">-${stats.total_deletions || 0}</div>
                        <div class="diff-stat-label">删除</div>
                    </div>
                </div>
                ${data.languages_detected ? `<div class="lang-tags">${data.languages_detected.map(l => `<span class="lang-tag">${this.escapeHtml(l)}</span>`).join('')}</div>` : ''}
                <div class="diff-file-list" style="margin-top:16px">
                    ${files.map(f => `
                        <div class="diff-file-item">
                            <span class="diff-file-path">${this.escapeHtml(f.file_path)}</span>
                            <div class="diff-file-stats">
                                <span class="add">+${f.additions || 0}</span>
                                <span class="del">-${f.deletions || 0}</span>
                            </div>
                        </div>
                    `).join('')}
                </div>
            `;
        },

        // ── History ────────────────────────────────────────
        bindHistory() {
            this.$('#history-search').addEventListener('input', this.debounce(() => {
                this.state.historySearch = this.$('#history-search').value;
                this.state.historyPage = 1;
                this.loadHistory();
            }, 300));

            this.$$('#history-status-tabs .status-tab').forEach(tab => {
                tab.addEventListener('click', () => {
                    this.$$('#history-status-tabs .status-tab').forEach(t => {
                        t.classList.remove('active');
                        t.setAttribute('aria-selected', 'false');
                    });
                    tab.classList.add('active');
                    tab.setAttribute('aria-selected', 'true');
                    this.state.historyStatus = tab.getAttribute('data-status');
                    this.state.historyPage = 1;
                    this.loadHistory();
                });
            });

            this.$('#history-prev').addEventListener('click', () => {
                if (this.state.historyPage > 1) {
                    this.state.historyPage--;
                    this.loadHistory();
                }
            });

            this.$('#history-next').addEventListener('click', () => {
                this.state.historyPage++;
                this.loadHistory();
            });

            this.$('#export-detail-btn').addEventListener('click', () => {
                if (this.state.currentReviewId) {
                    this.openExportModal();
                }
            });
        },

        async loadHistory() {
            const limit = 20;
            const offset = (this.state.historyPage - 1) * limit;
            let url = `/api/reviews?limit=${limit}&offset=${offset}`;
            if (this.state.historyStatus) url += `&status=${this.state.historyStatus}`;

            try {
                const reviews = await this.api(url);
                const el = this.$('#history-list');

                const filtered = this.state.historySearch
                    ? reviews.filter(r =>
                        r.title.toLowerCase().includes(this.state.historySearch.toLowerCase()) ||
                        (r.file_path || '').toLowerCase().includes(this.state.historySearch.toLowerCase()) ||
                        (r.language || '').toLowerCase().includes(this.state.historySearch.toLowerCase())
                    )
                    : reviews;

                if (filtered.length === 0) {
                    el.innerHTML = '<div class="empty-state"><svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg><p>暂无审查记录</p></div>';
                } else {
                    el.innerHTML = filtered.map(r => `
                        <div class="history-item" onclick="App.loadReviewDetail('${r.id}')">
                            <div class="history-info">
                                <div class="history-title">${this.escapeHtml(r.title)}</div>
                                <div class="history-meta">${this.escapeHtml(r.language || '')} · ${this.escapeHtml(r.file_path || '')} · ${r.findings_count || 0} 个问题</div>
                            </div>
                            <span class="history-status status-${r.status}">${r.status}</span>
                        </div>
                    `).join('');
                }

                const pag = this.$('#history-pagination');
                if (reviews.length >= limit || this.state.historyPage > 1) {
                    pag.style.display = 'flex';
                    this.$('#history-page-info').textContent = `第 ${this.state.historyPage} 页`;
                    this.$('#history-prev').disabled = this.state.historyPage <= 1;
                    this.$('#history-next').disabled = reviews.length < limit;
                } else {
                    pag.style.display = 'none';
                }
            } catch (err) {
                console.error('History load error:', err);
            }
        },

        async loadReviewDetail(reviewId) {
            try {
                const data = await this.api(`/api/reviews/${reviewId}`);
                this.state.currentReviewId = reviewId;
                const container = this.$('#review-detail');
                container.style.display = 'block';

                const findings = data.findings || [];
                this.$('#detail-content').innerHTML = `
                    <div class="summary-box">
                        <strong>${this.escapeHtml(data.title)}</strong><br>
                        ${this.escapeHtml(data.language || '')} · ${this.escapeHtml(data.file_path || '')} · ${findings.length} 个问题
                        ${data.summary ? `<pre>${this.escapeHtml(data.summary)}</pre>` : ''}
                    </div>
                    ${findings.map(f => `
                        <div class="finding-item" onclick="this.classList.toggle('expanded')">
                            <div class="finding-header">
                                <span class="finding-title">${this.escapeHtml(f.title)}</span>
                                <div class="finding-meta">
                                    <span class="badge badge-${this.escapeHtml(f.severity || 'info')}">${this.escapeHtml((f.severity || 'info').toUpperCase())}</span>
                                    <span class="badge badge-info">${this.escapeHtml(f.type || 'other')}</span>
                                </div>
                                <span class="finding-toggle-icon" aria-hidden="true">
                                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="6 9 12 15 18 9"/></svg>
                                </span>
                            </div>
                            <div class="finding-body">
                                <div class="finding-desc">${this.escapeHtml(f.description)}</div>
                                ${f.file_path ? `<div class="finding-file">${this.escapeHtml(f.file_path)}${f.line_number ? ':' + f.line_number : ''}</div>` : ''}
                                ${f.code_snippet ? `<div class="code-snippet">${this.escapeHtml(f.code_snippet)}</div>` : ''}
                            </div>
                        </div>
                    `).join('')}
                `;

                container.scrollIntoView({ behavior: 'smooth', block: 'start' });
            } catch (err) {
                Toast.error('加载详情失败: ' + err.message);
            }
        },

        closeDetail() {
            this.$('#review-detail').style.display = 'none';
        },

        // ── Rules Management ───────────────────────────────
        bindRules() {
            this.$('#rules-search').addEventListener('input', this.debounce(() => this.loadRules(), 300));
            this.$('#rules-filter-category').addEventListener('change', () => this.loadRules());
            this.$('#rules-filter-language').addEventListener('change', () => this.loadRules());
        },

        async loadRules() {
            try {
                const stats = await this.api('/api/rules/stats');
                this.$('#rules-stats').innerHTML = `
                    <div class="rule-stat-chip">总数 <span class="count">${stats.total_rules}</span></div>
                    <div class="rule-stat-chip">已启用 <span class="count">${stats.enabled_rules}</span></div>
                    <div class="rule-stat-chip">已禁用 <span class="count">${stats.disabled_rules}</span></div>
                `;
            } catch (err) {
                console.error('Rules stats error:', err);
            }

            let url = '/api/rules?limit=100';
            const category = this.$('#rules-filter-category').value;
            const language = this.$('#rules-filter-language').value;
            if (category) url += `&category=${category}`;
            if (language) url += `&language=${language}`;

            try {
                const rules = await this.api(url);
                const search = this.$('#rules-search').value.toLowerCase();
                const filtered = search
                    ? rules.filter(r =>
                        r.name.toLowerCase().includes(search) ||
                        (r.description || '').toLowerCase().includes(search)
                    )
                    : rules;

                const el = this.$('#rules-list');
                if (filtered.length === 0) {
                    el.innerHTML = '<div class="empty-state"><p>没有匹配的规则</p></div>';
                    return;
                }

                el.innerHTML = filtered.map(r => `
                    <div class="rule-item">
                        <div class="rule-info">
                            <div class="rule-name">${this.escapeHtml(r.name)}</div>
                            <div class="rule-desc">${this.escapeHtml(r.description || '')}</div>
                            <div class="rule-meta">
                                <span class="badge badge-info">${this.escapeHtml(r.category || '')}</span>
                                <span class="badge badge-${r.severity === 'critical' ? 'critical' : r.severity === 'high' ? 'high' : r.severity === 'medium' ? 'medium' : 'low'}">${this.escapeHtml(r.severity || '')}</span>
                                ${(r.languages || []).map(l => `<span class="badge badge-info">${this.escapeHtml(l)}</span>`).join('')}
                            </div>
                        </div>
                        <label class="rule-toggle" title="${r.enabled ? '点击禁用' : '点击启用'}">
                            <input type="checkbox" ${r.enabled ? 'checked' : ''} onchange="App.toggleRule('${r.id}', this.checked)" aria-label="切换规则 ${this.escapeHtml(r.name)}">
                            <span class="rule-toggle-slider"></span>
                        </label>
                    </div>
                `).join('');
            } catch (err) {
                console.error('Rules load error:', err);
            }
        },

        async toggleRule(ruleId, enabled) {
            try {
                await this.api(`/api/rules/${ruleId}/toggle`, {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ enabled }),
                });
                Toast.success(enabled ? '规则已启用' : '规则已禁用');
            } catch (err) {
                Toast.error('操作失败: ' + err.message);
                this.loadRules();
            }
        },

        // ── Agents ─────────────────────────────────────────
        async loadAgents() {
            try {
                const agents = await this.api('/api/agents/status');
                const el = this.$('#agent-status-list');
                if (agents.length === 0) {
                    el.innerHTML = '<div class="empty-state"><p>暂无代理</p></div>';
                } else {
                    el.innerHTML = agents.map(a => `
                        <div class="agent-card">
                            <div>
                                <div class="agent-name">${this.escapeHtml(a.name)}</div>
                                <div class="agent-type">${this.escapeHtml(a.agent_type || '')} · ${this.escapeHtml(a.model || '')}</div>
                            </div>
                            <div class="agent-status-dot ${a.enabled ? 'active' : 'inactive'}"></div>
                        </div>
                    `).join('');
                }
            } catch (err) {
                console.error('Agents load error:', err);
            }

            try {
                const listener = await this.api('/api/listener/status');
                this.$('#listener-status').innerHTML = `
                    <div class="summary-box">
                        <strong>状态:</strong> ${listener.status || '未知'}<br>
                        <strong>最后检查:</strong> ${listener.last_check || '未知'}
                    </div>
                `;
            } catch (err) {
                this.$('#listener-status').innerHTML = '<div class="empty-state"><p>无法获取监听器状态</p></div>';
            }
        },

        // ── Models Management ─────────────────────────────
        _providerIcons: {
            anthropic: 'A',
            openai: 'G',
            deepseek: 'D',
        },

        _refreshIcon: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>',
        _eyeIcon: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>',
        _eyeOffIcon: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>',
        _saveIcon: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg>',
        _testIcon: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>',
        _keyIcon: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>',
        _linkIcon: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>',
        _cpuIcon: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/><line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/><line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/></svg>',
        _slidersIcon: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/></svg>',

        async loadModels() {
            try {
                const data = await this.api('/api/models');
                const primary = await this.api('/api/models/primary');
                const primaryProvider = primary.provider;

                const el = this.$('#models-list');
                el.innerHTML = Object.entries(data).map(([provider, cfg]) => {
                    const isPrimary = provider === primaryProvider;
                    const hasKey = cfg.has_api_key;
                    const isEnabled = cfg.enabled !== false;
                    const iconChar = this._providerIcons[provider] || provider[0].toUpperCase();

                    return `
                    <div class="model-card ${isPrimary ? 'is-primary' : ''} ${!isEnabled ? 'is-disabled' : ''}" data-provider="${this.escapeHtml(provider)}">
                        <div class="model-card-header">
                            <div class="provider-header-left">
                                <div class="provider-icon ${this.escapeHtml(provider)}">${iconChar}</div>
                                <div class="provider-info">
                                    <div class="provider-name-row">
                                        <span class="provider-name">${this.escapeHtml(cfg.name)}</span>
                                        ${isPrimary ? '<span class="primary-tag">默认</span>' : ''}
                                    </div>
                                    <span class="provider-desc">${this.escapeHtml(cfg.description || '')}</span>
                                </div>
                            </div>
                            <div class="provider-header-right">
                                <button class="set-primary-btn" onclick="App.setPrimaryProvider('${this.escapeHtml(provider)}')" title="设为默认供应商">设为默认</button>
                                <label class="toggle-switch" title="${isEnabled ? '点击禁用' : '点击启用'}">
                                    <input type="checkbox" ${isEnabled ? 'checked' : ''} onchange="App.toggleProvider('${this.escapeHtml(provider)}', this.checked)">
                                    <span class="toggle-track"></span>
                                    <span class="toggle-thumb"></span>
                                </label>
                            </div>
                        </div>
                        <div class="model-card-body">
                            <div class="model-form-section">
                                <div class="model-form-section-title">${this._keyIcon} 接入配置</div>
                                <div class="model-form-row">
                                    <div class="model-form-group">
                                        <label class="model-form-label">API Key <span class="required">*</span></label>
                                        <div class="api-key-input-wrap">
                                            <input type="password"
                                                class="model-form-input mono"
                                                data-field="api_key"
                                                placeholder="${hasKey ? cfg.api_key_masked : 'sk-...'}"
                                                value=""
                                                autocomplete="off"
                                                spellcheck="false">
                                            <button type="button" class="api-key-toggle" onclick="App.toggleKeyVisibility(this)" title="显示/隐藏">
                                                ${this._eyeIcon}
                                            </button>
                                        </div>
                                        <span class="api-key-status ${hasKey ? 'has-key' : 'no-key'}">
                                            ${hasKey ? '✓ 已配置 (' + this.escapeHtml(cfg.api_key_masked) + ')' : '⚠ 未配置 API Key'}
                                        </span>
                                    </div>
                                    <div class="model-form-group">
                                        <label class="model-form-label">接入地址 (Base URL)</label>
                                        <input type="text"
                                            class="model-form-input mono"
                                            data-field="base_url"
                                            value="${this.escapeHtml(cfg.base_url || '')}"
                                            placeholder="${this.escapeHtml(cfg.base_url || '')}"
                                            spellcheck="false">
                                    </div>
                                </div>
                            </div>
                            <div class="model-form-section">
                                <div class="model-form-section-title">${this._cpuIcon} 模型与参数</div>
                                <div class="model-form-row">
                                    <div class="model-form-group">
                                        <label class="model-form-label">模型名称 <span class="hint-text">可手动输入</span></label>
                                        <input type="text"
                                            class="model-form-input"
                                            data-field="model"
                                            value="${this.escapeHtml(cfg.model || '')}"
                                            list="models-list-${this.escapeHtml(provider)}"
                                            placeholder="选择或输入模型名称">
                                        <datalist id="models-list-${this.escapeHtml(provider)}">
                                            ${cfg.available_models.map(m =>
                                                `<option value="${this.escapeHtml(m)}">`
                                            ).join('')}
                                        </datalist>
                                    </div>
                                    <div class="model-form-group">
                                        <label class="model-form-label">${this._slidersIcon} 参数设置</label>
                                        <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px">
                                            <div class="model-form-group">
                                                <label class="model-form-label">Max Tokens</label>
                                                <input type="number" class="model-form-input" data-field="max_tokens" min="256" max="128000" value="${cfg.max_tokens || 4096}">
                                            </div>
                                            <div class="model-form-group">
                                                <label class="model-form-label">Temperature</label>
                                                <input type="number" class="model-form-input" data-field="temperature" min="0" max="2" step="0.1" value="${cfg.temperature || 0.3}">
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            </div>
                            <div class="model-test-result" data-test-provider="${this.escapeHtml(provider)}"></div>
                        </div>
                        <div class="model-card-footer">
                            <div class="model-card-actions">
                                <button class="btn-save-model" onclick="App.saveModelConfig('${this.escapeHtml(provider)}')">
                                    ${this._saveIcon} 保存配置
                                </button>
                                <button class="btn-test-model" onclick="App.testModelConnection('${this.escapeHtml(provider)}')">
                                    ${this._testIcon} 测试连接
                                </button>
                            </div>
                        </div>
                    </div>`;
                }).join('');
            } catch (err) {
                console.error('Models load error:', err);
                Toast.error('加载模型配置失败: ' + err.message);
            }

            try {
                const agentsCfg = await this.api('/api/models/agents');
                this.$('#cfg-max-concurrent').value = agentsCfg.max_concurrent || 5;
                this.$('#cfg-timeout').value = agentsCfg.timeout_seconds || 300;
                this.$('#cfg-retry').value = agentsCfg.retry_attempts || 3;
            } catch (err) {
                console.error('Agents config load error:', err);
            }

            this.bindAgentsConfigForm();
        },

        bindAgentsConfigForm() {
            const form = this.$('#agents-config-form');
            if (form._bound) return;
            form._bound = true;
            form.addEventListener('submit', async (e) => {
                e.preventDefault();
                try {
                    await this.api('/api/models/agents', {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            max_concurrent: parseInt(this.$('#cfg-max-concurrent').value) || 5,
                            timeout_seconds: parseInt(this.$('#cfg-timeout').value) || 300,
                            retry_attempts: parseInt(this.$('#cfg-retry').value) || 3,
                        }),
                    });
                    Toast.success('运行参数已保存');
                } catch (err) {
                    Toast.error('保存失败: ' + err.message);
                }
            });
        },

        toggleKeyVisibility(btn) {
            const input = btn.parentElement.querySelector('input');
            if (input.type === 'password') {
                input.type = 'text';
                btn.innerHTML = this._eyeOffIcon;
            } else {
                input.type = 'password';
                btn.innerHTML = this._eyeIcon;
            }
        },

        async toggleProvider(provider, enabled) {
            try {
                await this.api(`/api/models/${provider}`, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ enabled }),
                });
                const card = this.$(`.model-card[data-provider="${provider}"]`);
                if (card) {
                    card.classList.toggle('is-disabled', !enabled);
                }
                Toast.success(`${provider} 已${enabled ? '启用' : '禁用'}`);
            } catch (err) {
                Toast.error('操作失败: ' + err.message);
                this.loadModels();
            }
        },

        async saveModelConfig(provider) {
            const card = this.$(`.model-card[data-provider="${provider}"]`);
            if (!card) return;

            const saveBtn = card.querySelector('.btn-save-model');
            saveBtn.classList.add('saving');
            saveBtn.innerHTML = this._saveIcon + ' 保存中...';

            const apiKeyInput = card.querySelector('[data-field="api_key"]');
            const baseUrlInput = card.querySelector('[data-field="base_url"]');
            const modelSelect = card.querySelector('[data-field="model"]');
            const maxTokensInput = card.querySelector('[data-field="max_tokens"]');
            const tempInput = card.querySelector('[data-field="temperature"]');

            const body = {
                model: modelSelect.value,
                max_tokens: parseInt(maxTokensInput.value) || 4096,
                temperature: parseFloat(tempInput.value) || 0.3,
                base_url: baseUrlInput.value.trim() || undefined,
            };

            if (apiKeyInput.value.trim()) {
                body.api_key = apiKeyInput.value.trim();
            }

            try {
                await this.api(`/api/models/${provider}`, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body),
                });
                Toast.success(`${provider} 配置已保存到 config.yaml`);
                apiKeyInput.value = '';
                this.loadModels();
            } catch (err) {
                Toast.error('保存失败: ' + err.message);
            } finally {
                saveBtn.classList.remove('saving');
                saveBtn.innerHTML = this._saveIcon + ' 保存配置';
            }
        },

        async setPrimaryProvider(provider) {
            try {
                await this.api('/api/models/primary', {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ provider }),
                });
                Toast.success(`默认供应商已切换为 ${provider}`);
                this.loadModels();
            } catch (err) {
                Toast.error('切换失败: ' + err.message);
            }
        },

        async testModelConnection(provider) {
            const resultEl = this.$(`[data-test-provider="${provider}"]`);
            const testBtn = this.$(`.model-card[data-provider="${provider}"] .btn-test-model`);
            if (!resultEl) return;

            if (testBtn) {
                testBtn.classList.add('testing');
                testBtn.innerHTML = this._testIcon + ' 测试中...';
            }

            resultEl.className = 'model-test-result show testing';
            resultEl.innerHTML = '<span class="test-result-icon">' + this._refreshIcon + '</span> 正在测试连接...';

            try {
                const data = await this.api(`/api/models/${provider}/test`, {
                    method: 'POST',
                    timeout: 30000,
                });
                if (data.available) {
                    resultEl.className = 'model-test-result show success';
                    resultEl.innerHTML = `<strong>✓ 连接成功</strong> — 模型: ${this.escapeHtml(data.model)} | 响应: "${this.escapeHtml(data.response_preview || '')}"`;
                } else {
                    resultEl.className = 'model-test-result show error';
                    resultEl.innerHTML = `<strong>✗ 连接失败</strong> — ${this.escapeHtml(data.reason)}`;
                }
            } catch (err) {
                resultEl.className = 'model-test-result show error';
                resultEl.innerHTML = `<strong>✗ 测试出错</strong> — ${this.escapeHtml(err.message)}`;
            } finally {
                if (testBtn) {
                    testBtn.classList.remove('testing');
                    testBtn.innerHTML = this._testIcon + ' 测试连接';
                }
            }
        },
    };

    // ── Toast ──────────────────────────────────────────
    const Toast = {
        _icons: {
            success: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
            error: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>',
            warning: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
            info: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>',
        },

        _show(type, message, duration = 3000) {
            const container = document.getElementById('toast-container');
            const toast = document.createElement('div');
            toast.className = `toast ${type}`;
            toast.innerHTML = `
                <span class="toast-icon">${this._icons[type] || this._icons.info}</span>
                <span class="toast-message">${App.escapeHtml(message)}</span>
                <button class="toast-close" aria-label="关闭">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
                </button>
            `;

            toast.querySelector('.toast-close').addEventListener('click', () => this._remove(toast));
            container.appendChild(toast);

            setTimeout(() => this._remove(toast), duration);
        },

        _remove(toast) {
            if (!toast.parentNode) return;
            toast.classList.add('removing');
            setTimeout(() => toast.remove(), 300);
        },

        success(msg) { this._show('success', msg); },
        error(msg) { this._show('error', msg, 5000); },
        warning(msg) { this._show('warning', msg, 4000); },
        info(msg) { this._show('info', msg); },
    };

    window.App = App;
    window.Toast = Toast;
    window.closeAuthModal = () => App.closeAuthModal();
    window.closeExportModal = () => App.closeExportModal();
    window.closeDetail = () => App.closeDetail();
    window.copyApiKey = () => App.copyApiKey();
    window.loadDashboard = () => App.loadDashboard();
    window.loadHistory = () => App.loadHistory();
    window.loadAgents = () => App.loadAgents();
    window.loadRules = () => App.loadRules();
    window.exportAs = (fmt) => App.exportAs(fmt);

    document.addEventListener('DOMContentLoaded', () => App.init());
})();
