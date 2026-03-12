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
                .then(function(r) { return r.json(); })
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
    document.body.addEventListener('htmx:afterRequest', function(e) {
        var trigger = e.detail.xhr && e.detail.xhr.getResponseHeader('HX-Trigger');
        if (trigger) {
            try {
                var parsed = JSON.parse(trigger);
                if (parsed.showToast) showToast(parsed.showToast.message, parsed.showToast.type);
            } catch(ex) {}
        }
    });
    /* HTMX error feedback */
    document.body.addEventListener('htmx:responseError', function(e) {
        var status = e.detail.xhr ? e.detail.xhr.status : 0;
        if (status === 429) {
            showToast('Rate limit exceeded. Please wait and try again.', 'error');
        } else if (status === 403) {
            showToast('Session expired. Please refresh the page.', 'error');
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
    /* Add tabindex and role to sortable headers on load */
    document.querySelectorAll('th[data-sort]').forEach(function(th) {
        th.setAttribute('tabindex', '0');
        th.setAttribute('role', 'columnheader button');
        th.setAttribute('aria-sort', 'none');
    });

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
        row.className = 'form-row hc-endpoint-row';
        row.innerHTML = '<div class="form-group"><input type="text" name="ep_hostname" placeholder="Hostname"></div>' +
            '<div class="form-group"><input type="url" name="ep_url" placeholder="http://10.1.0.3/api/ready/"></div>' +
            '<div class="form-group" style="max-width:100px;"><input type="number" name="ep_status" value="200" placeholder="200"></div>' +
            '<button type="button" class="btn btn-danger" data-action="remove-closest" data-target=".hc-endpoint-row" style="align-self:center;">&times;</button>';
        container.appendChild(row);
    }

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
