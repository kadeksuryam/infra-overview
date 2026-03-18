    /* === Theme toggle (dark/light) === */
    (function() {
        var btn = document.getElementById('theme-toggle');
        if (!btn) return;
        // Sun icon = currently dark, click to switch to light
        var sunSvg = '<svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor"><path d="M8 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm0 1.5a5.5 5.5 0 1 1 0-11 5.5 5.5 0 0 1 0 11ZM8 0a.75.75 0 0 1 .75.75v1.5a.75.75 0 0 1-1.5 0V.75A.75.75 0 0 1 8 0Zm0 13a.75.75 0 0 1 .75.75v1.5a.75.75 0 0 1-1.5 0v-1.5A.75.75 0 0 1 8 13ZM2.343 2.343a.75.75 0 0 1 1.061 0l1.06 1.06a.75.75 0 0 1-1.06 1.06l-1.06-1.06a.75.75 0 0 1 0-1.06Zm9.193 9.193a.75.75 0 0 1 1.06 0l1.06 1.06a.75.75 0 0 1-1.06 1.06l-1.06-1.06a.75.75 0 0 1 0-1.06ZM0 8a.75.75 0 0 1 .75-.75h1.5a.75.75 0 0 1 0 1.5H.75A.75.75 0 0 1 0 8Zm13 0a.75.75 0 0 1 .75-.75h1.5a.75.75 0 0 1 0 1.5h-1.5A.75.75 0 0 1 13 8ZM2.343 13.657a.75.75 0 0 1 0-1.06l1.06-1.06a.75.75 0 1 1 1.06 1.06l-1.06 1.06a.75.75 0 0 1-1.06 0Zm9.193-9.193a.75.75 0 0 1 0-1.06l1.06-1.06a.75.75 0 1 1 1.06 1.06l-1.06 1.06a.75.75 0 0 1-1.06 0Z"/></svg>';
        // Moon icon = currently light, click to switch to dark
        var moonSvg = '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M12.1 22c-5.5 0-10-4.5-10-10 0-4.8 3.4-8.8 8.1-9.8.4-.1.8 0 1.1.3.3.3.3.7.2 1.1-.5 1.2-.7 2.5-.7 3.9 0 5.2 4.3 9.5 9.5 9.5.6 0 1.2-.1 1.8-.2.4-.1.9.1 1.1.4.2.4.2.8-.1 1.1C21.2 20.4 16.9 22 12.1 22z"/></svg>';
        function updateIcon() {
            var theme = document.documentElement.getAttribute('data-theme');
            btn.innerHTML = theme === 'light' ? moonSvg : sunSvg;
            btn.title = theme === 'light' ? 'Switch to dark mode' : 'Switch to light mode';
        }
        updateIcon();
        btn.addEventListener('click', function() {
            var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', next);
            localStorage.setItem('theme', next);
            updateIcon();
        });
    })();

    /* === CSRF token for HTMX requests === */
    document.body.addEventListener('htmx:configRequest', function(event) {
        var meta = document.querySelector('meta[name="csrf-token"]');
        if (meta && meta.content) {
            event.detail.headers['X-CSRF-Token'] = meta.content;
        }
    });

    /* === Command Palette === */
    var cmdPalette = document.getElementById('cmd-palette');
    var cmdInput = document.getElementById('cmd-input');
    var cmdResults = document.getElementById('cmd-results');
    var cmdSelectedIdx = -1;
    var cmdItems = [];

    function openCmdPalette() {
        cmdPalette.classList.add('open');
        cmdInput.value = '';
        cmdResults.innerHTML = '<div class="cmd-empty">Type to search across your infrastructure...</div>';
        cmdSelectedIdx = -1;
        cmdItems = [];
        setTimeout(function() { cmdInput.focus(); }, 50);
    }
    function closeCmdPalette() {
        cmdPalette.classList.remove('open');
    }

    document.addEventListener('keydown', function(e) {
        if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
            e.preventDefault();
            if (cmdPalette.classList.contains('open')) closeCmdPalette();
            else openCmdPalette();
        }
        if (e.key === 'Escape' && cmdPalette.classList.contains('open')) {
            closeCmdPalette();
        }
    });

    cmdPalette.addEventListener('click', function(e) {
        if (e.target === cmdPalette) closeCmdPalette();
    });

    function escapeHtml(str) {
        var div = document.createElement('div');
        div.appendChild(document.createTextNode(str));
        return div.innerHTML;
    }

    function buildCmdResult(r, i) {
        var a = document.createElement('a');
        a.href = r.url;
        a.className = 'cmd-result';
        a.setAttribute('data-idx', i);

        var iconSpan = document.createElement('span');
        iconSpan.className = 'cmd-result-icon';
        iconSpan.textContent = r.type === 'server' ? '\u2B22' : '\u25C9';
        a.appendChild(iconSpan);

        var nameSpan = document.createElement('span');
        nameSpan.className = 'cmd-result-name';
        nameSpan.textContent = r.name;
        if (r.status) {
            var dot = document.createElement('span');
            dot.className = 'dot dot-' + r.status.replace(/[^a-z_-]/g, '');
            nameSpan.appendChild(document.createTextNode(' '));
            nameSpan.appendChild(dot);
        }
        a.appendChild(nameSpan);

        if (r.detail) {
            var detailSpan = document.createElement('span');
            detailSpan.className = 'cmd-result-detail';
            detailSpan.textContent = r.detail;
            a.appendChild(detailSpan);
        }
        return a;
    }

    var searchTimeout;
    cmdInput.addEventListener('input', function() {
        clearTimeout(searchTimeout);
        var q = cmdInput.value.trim();
        if (q.length < 2) {
            cmdResults.innerHTML = '';
            var empty = document.createElement('div');
            empty.className = 'cmd-empty';
            empty.textContent = 'Type to search across your infrastructure...';
            cmdResults.appendChild(empty);
            cmdItems = [];
            cmdSelectedIdx = -1;
            return;
        }
        searchTimeout = setTimeout(function() {
            fetch('/api/v1/search?q=' + encodeURIComponent(q))
                .then(function(r) {
                    if (!r.ok) throw new Error('HTTP ' + r.status);
                    return r.json();
                })
                .then(function(data) {
                    cmdResults.innerHTML = '';
                    if (!data.length) {
                        var empty = document.createElement('div');
                        empty.className = 'cmd-empty';
                        empty.textContent = 'No results for \u201c' + q + '\u201d';
                        cmdResults.appendChild(empty);
                        cmdItems = [];
                        cmdSelectedIdx = -1;
                        return;
                    }
                    data.forEach(function(r, i) {
                        cmdResults.appendChild(buildCmdResult(r, i));
                    });
                    cmdItems = cmdResults.querySelectorAll('.cmd-result');
                    cmdSelectedIdx = -1;
                })
                .catch(function() {
                    cmdResults.innerHTML = '';
                    var err = document.createElement('div');
                    err.className = 'cmd-empty';
                    err.textContent = 'Search failed. Check your connection.';
                    cmdResults.appendChild(err);
                    cmdItems = [];
                    cmdSelectedIdx = -1;
                });
        }, 150);
    });

    cmdInput.addEventListener('keydown', function(e) {
        if (!cmdItems.length) return;
        if (e.key === 'ArrowDown') {
            e.preventDefault();
            cmdSelectedIdx = Math.min(cmdSelectedIdx + 1, cmdItems.length - 1);
            updateCmdSelection();
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            cmdSelectedIdx = Math.max(cmdSelectedIdx - 1, 0);
            updateCmdSelection();
        } else if (e.key === 'Enter' && cmdSelectedIdx >= 0) {
            e.preventDefault();
            window.location.href = cmdItems[cmdSelectedIdx].getAttribute('href');
        }
    });

    function updateCmdSelection() {
        cmdItems.forEach(function(el, i) {
            el.classList.toggle('selected', i === cmdSelectedIdx);
        });
        if (cmdSelectedIdx >= 0 && cmdItems[cmdSelectedIdx]) {
            cmdItems[cmdSelectedIdx].scrollIntoView({ block: 'nearest' });
        }
    }

    /* === Toast notifications === */
    function showToast(message, type) {
        type = type || 'info';
        var container = document.getElementById('toast-container');
        var toast = document.createElement('div');
        toast.className = 'toast toast-' + type;
        toast.textContent = message;
        container.appendChild(toast);
        setTimeout(function() { toast.remove(); }, 3500);
    }
    document.body.addEventListener('showToast', function(e) {
        var detail = e.detail || {};
        showToast(detail.message || 'Done', detail.type || 'success');
    });
    /* HX-Trigger showToast is handled automatically by HTMX via the showToast event listener above */
    /* HTMX error feedback */
    document.body.addEventListener('htmx:responseError', function(e) {
        var status = e.detail.xhr ? e.detail.xhr.status : 0;
        /* Auto-recover from CSRF token expiry: server sends a fresh token in the header */
        var newCsrf = e.detail.xhr && e.detail.xhr.getResponseHeader('X-New-CSRF-Token');
        if (status === 403 && newCsrf) {
            var meta = document.querySelector('meta[name="csrf-token"]');
            if (meta) meta.content = newCsrf;
            showToast('Security token refreshed. Please try again.', 'error');
            return;
        }
        if (status === 429) {
            showToast('Rate limit exceeded. Please wait and try again.', 'error');
        } else if (status === 403) {
            showToast('Access denied. Please refresh the page.', 'error');
        } else if (status >= 500) {
            showToast('Server error. Please try again later.', 'error');
        } else if (status > 0) {
            showToast('Request failed (HTTP ' + status + ').', 'error');
        }
    });
    document.body.addEventListener('htmx:sendError', function() {
        showToast('Network error. Check your connection.', 'error');
    });

    /* === Column sorting === */
    function sortTable(th) {
        var table = th.closest('table');
        if (!table) return;
        var tbody = table.querySelector('tbody');
        if (!tbody) return;
        var idx = Array.from(th.parentNode.children).indexOf(th);
        var rows = Array.from(tbody.querySelectorAll('tr'));
        var asc = !th.classList.contains('sort-asc');
        th.parentNode.querySelectorAll('th').forEach(function(h) {
            h.classList.remove('sort-asc', 'sort-desc');
            h.setAttribute('aria-sort', 'none');
        });
        th.classList.add(asc ? 'sort-asc' : 'sort-desc');
        th.setAttribute('aria-sort', asc ? 'ascending' : 'descending');
        rows.sort(function(a, b) {
            var aVal = (a.children[idx] || {}).textContent || '';
            var bVal = (b.children[idx] || {}).textContent || '';
            var aNum = parseFloat(aVal.replace(/[^0-9.\-]/g, ''));
            var bNum = parseFloat(bVal.replace(/[^0-9.\-]/g, ''));
            if (!isNaN(aNum) && !isNaN(bNum)) return asc ? aNum - bNum : bNum - aNum;
            return asc ? aVal.localeCompare(bVal) : bVal.localeCompare(aVal);
        });
        rows.forEach(function(row) { tbody.appendChild(row); });
    }
    document.addEventListener('click', function(e) {
        var th = e.target.closest('th[data-sort]');
        if (!th) return;
        sortTable(th);
    });
    /* Keyboard support: Enter/Space to sort */
    document.addEventListener('keydown', function(e) {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        var th = e.target.closest('th[data-sort]');
        if (!th) return;
        e.preventDefault();
        sortTable(th);
    });
    /* Add tabindex and role to sortable headers */
    function initSortableHeaders() {
        document.querySelectorAll('th[data-sort]').forEach(function(th) {
            if (!th.hasAttribute('tabindex')) {
                th.setAttribute('tabindex', '0');
                th.setAttribute('role', 'columnheader');
                th.setAttribute('aria-sort', 'none');
            }
        });
    }
    initSortableHeaders();
    /* Re-apply after HTMX swaps inject new table headers */
    document.body.addEventListener('htmx:afterSwap', initSortableHeaders);

    /* === In-page search filtering === */
    document.addEventListener('input', function(e) {
        if (!e.target.matches('.search-input')) return;
        var query = e.target.value.toLowerCase();
        var target = e.target.getAttribute('data-search-target');
        /* Support both table rows and card links */
        var tableRows = document.querySelectorAll(target + ' tbody tr');
        var cards = document.querySelectorAll(target + ' .card-link');
        tableRows.forEach(function(row) {
            row.style.display = row.textContent.toLowerCase().indexOf(query) >= 0 ? '' : 'none';
        });
        cards.forEach(function(card) {
            card.style.display = card.textContent.toLowerCase().indexOf(query) >= 0 ? '' : 'none';
        });
    });

    /* === CSP-compliant event delegation for data-action handlers === */
    document.addEventListener('click', function(e) {
        var btn = e.target.closest('[data-action]');
        if (!btn) return;
        var action = btn.getAttribute('data-action');
        if (action === 'open-cmd-palette') {
            openCmdPalette();
        } else if (action === 'toggle-trends-view') {
            var simple = document.querySelector('.trends-simple');
            var detailed = document.querySelector('.trends-detailed');
            if (simple && detailed) {
                var showingSimple = simple.style.display !== 'none';
                simple.style.display = showingSimple ? 'none' : '';
                detailed.style.display = showingSimple ? '' : 'none';
                btn.textContent = showingSimple ? 'Show simple' : 'Show details';
            }
        } else if (action === 'clear-closest') {
            var target = btn.getAttribute('data-target');
            var el = btn.closest(target);
            if (el) el.innerHTML = '';
        } else if (action === 'remove-closest') {
            var target = btn.getAttribute('data-target');
            var el = btn.closest(target);
            if (el) el.remove();
        } else if (action === 'add-endpoint-row') {
            if (typeof addEndpointRow === 'function') addEndpointRow();
        }
    });
    document.addEventListener('change', function(e) {
        if (e.target.matches('[data-action="toggle-provider-fields"]')) {
            if (typeof toggleProviderFields === 'function') toggleProviderFields(e.target.value);
        }
    });
    document.addEventListener('input', function(e) {
        if (e.target.matches('[data-action="auto-slug"]')) {
            var targetId = e.target.getAttribute('data-slug-target');
            var target = document.getElementById(targetId);
            if (target) {
                target.value = e.target.value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
            }
        }
    });

    /* === Admin form helpers (provider + connector) === */
    function toggleProviderFields(type) {
        document.querySelectorAll('.cred-fields').forEach(function(el) { el.hidden = true; });
        var target = document.getElementById('cred-' + type.replace(/_/g, '-'));
        if (target) target.hidden = false;
    }

    function addEndpointRow() {
        var container = document.getElementById('hc-endpoints');
        if (!container) return;
        var row = document.createElement('div');
        row.className = 'hc-endpoint-row';
        row.style.cssText = 'border:1px solid var(--border);border-radius:6px;padding:0.5rem;margin-bottom:0.5rem;';
        row.innerHTML = '<div class="form-row">' +
            '<div class="form-group"><label class="text-xs text-muted">Target</label><input type="text" name="ep_target" placeholder="http://10.1.0.3/health or 10.1.0.3:5432"></div>' +
            '<div class="form-group" style="max-width:120px;"><label class="text-xs text-muted">Module</label><select name="ep_module"><option value="http_2xx">HTTP</option><option value="tcp_connect">TCP</option><option value="icmp">ICMP</option></select></div>' +
            '<button type="button" class="btn btn-danger" data-action="remove-closest" data-target=".hc-endpoint-row" style="align-self:flex-end;">&times;</button>' +
            '</div><div class="form-row">' +
            '<div class="form-group"><label class="text-xs text-muted">Hostname</label><input type="text" name="ep_hostname" placeholder="e.g., db-prod"></div>' +
            '<div class="form-group"><label class="text-xs text-muted">Project</label><input type="text" name="ep_project" placeholder="e.g., pv-site"></div>' +
            '<div class="form-group"><label class="text-xs text-muted">Environment</label><input type="text" name="ep_env" placeholder="e.g., prod"></div>' +
            '<div class="form-group"><label class="text-xs text-muted">Service</label><input type="text" name="ep_service" placeholder="e.g., postgres"></div>' +
            '</div>';
        container.appendChild(row);
    }

    /* === Data freshness indicator === */
    function updateFreshness() {
        var el = document.querySelector('.header-updated[data-timestamp]');
        if (!el) return;
        var ts = el.getAttribute('data-timestamp');
        if (!ts) return;
        var d = new Date(ts);
        if (isNaN(d.getTime())) return;
        var diffMs = Date.now() - d.getTime();
        var diffMin = Math.floor(diffMs / 60000);
        var label;
        if (diffMin < 1) label = 'just now';
        else if (diffMin < 60) label = diffMin + 'm ago';
        else if (diffMin < 1440) label = Math.floor(diffMin / 60) + 'h ago';
        else label = Math.floor(diffMin / 1440) + 'd ago';
        el.textContent = label;
        el.classList.remove('freshness-ok', 'freshness-warn', 'freshness-stale');
        if (diffMin < 5) el.classList.add('freshness-ok');
        else if (diffMin < 30) el.classList.add('freshness-warn');
        else el.classList.add('freshness-stale');
    }
    updateFreshness();
    setInterval(updateFreshness, 30000);

    /* === Sync status polling & auto-refresh === */
    var _syncPollTimer = null;
    var _knownLastUpdated = (function() {
        var el = document.querySelector('.header-updated[data-timestamp]');
        return el ? el.getAttribute('data-timestamp') : null;
    })();

    function setSyncBtn(syncing) {
        var btn = document.getElementById('sync-btn');
        if (btn) {
            if (syncing) btn.classList.add('syncing');
            else btn.classList.remove('syncing');
        }
    }

    function pollSyncStatus() {
        fetch('/api/v1/sync-status')
            .then(function(r) { return r.ok ? r.json() : null; })
            .then(function(data) {
                if (!data) { stopSyncPolling(); return; }
                setSyncBtn(data.syncing);
                if (!data.syncing) {
                    stopSyncPolling();
                    if (data.last_updated && data.last_updated !== _knownLastUpdated) {
                        _knownLastUpdated = data.last_updated;
                        var el = document.querySelector('.header-updated[data-timestamp]');
                        if (el) el.setAttribute('data-timestamp', data.last_updated);
                        updateFreshness();
                        var content = document.getElementById('content');
                        if (content) {
                            htmx.ajax('GET', window.location.href, {target: '#content', swap: 'innerHTML'});
                        }
                        showToast('Dashboard updated', 'success');
                    } else {
                        showToast('Sync complete', 'success');
                    }
                }
            })
            .catch(function() { stopSyncPolling(); });
    }

    function startSyncPolling() {
        if (_syncPollTimer) return;
        setSyncBtn(true);
        _syncPollTimer = setInterval(pollSyncStatus, 3000);
    }

    function stopSyncPolling() {
        setSyncBtn(false);
        if (_syncPollTimer) {
            clearInterval(_syncPollTimer);
            _syncPollTimer = null;
        }
    }

    // Start polling when admin saves trigger syncStarted, or sync button is clicked
    document.body.addEventListener('syncStarted', function() {
        showToast('Syncing...', 'info');
        startSyncPolling();
    });
    document.body.addEventListener('htmx:afterRequest', function(e) {
        if (e.detail.elt && e.detail.elt.id === 'sync-btn') {
            if (e.detail.successful) {
                showToast('Syncing...', 'info');
                startSyncPolling();
            } else {
                showToast('Sync failed (HTTP ' + (e.detail.xhr ? e.detail.xhr.status : '?') + ')', 'error');
            }
        }
    });

    /* === Background sync auto-refresh === */
    setInterval(function() {
        fetch('/api/v1/sync-status')
            .then(function(r) { return r.ok ? r.json() : null; })
            .then(function(data) {
                if (!data || data.syncing) return;
                if (data.last_updated && data.last_updated !== _knownLastUpdated) {
                    _knownLastUpdated = data.last_updated;
                    var el = document.querySelector('.header-updated[data-timestamp]');
                    if (el) el.setAttribute('data-timestamp', data.last_updated);
                    updateFreshness();
                    var content = document.getElementById('content');
                    if (content) {
                        htmx.ajax('GET', window.location.href, {target: '#content', swap: 'innerHTML'});
                    }
                }
            })
            .catch(function() {});
    }, 30000);

    /* === Filter chips === */
    document.addEventListener('click', function(e) {
        if (!e.target.matches('.filter-chip')) return;
        var group = e.target.closest('.filter-group');
        if (!group) return;
        group.querySelectorAll('.filter-chip').forEach(function(c) { c.classList.remove('active'); });
        e.target.classList.add('active');
        var filter = e.target.getAttribute('data-filter');
        var target = group.getAttribute('data-filter-target');
        var rows = document.querySelectorAll(target + ' tbody tr[data-status], ' + target + ' > [data-status]');
        rows.forEach(function(row) {
            if (!filter || filter === 'all') { row.style.display = ''; return; }
            var status = row.getAttribute('data-status') || '';
            row.style.display = status === filter ? '' : 'none';
        });
    });
