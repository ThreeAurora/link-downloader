// ==UserScript==
// @name         X 帖子发送到链接解析下载器
// @namespace    https://github.com/ThreeAurora/link-downloader
// @version      1.0.3
// @updateURL    https://raw.githubusercontent.com/ThreeAurora/link-downloader/main/userscripts/x-to-link-downloader.user.js
// @downloadURL  https://raw.githubusercontent.com/ThreeAurora/link-downloader/main/userscripts/x-to-link-downloader.user.js
// @description  Alt + 左键点击 X 帖子，将链接发送给本机链接解析下载器，自动下载由电脑版设置控制。
// @match        https://x.com/*
// @match        https://www.x.com/*
// @match        https://mobile.x.com/*
// @match        https://twitter.com/*
// @match        https://www.twitter.com/*
// @match        https://mobile.twitter.com/*
// @run-at       document-start
// @noframes
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// @license      GPL-3.0
// ==/UserScript==

(() => {
    'use strict';

    const articleSelector = 'article, [data-testid="tweet"]';
    const pending = new Set();
    let toast;
    let hideTimer;

    function notify(message, kind = 'info') {
        if (!toast || !toast.isConnected) {
            toast = document.createElement('div');
            toast.setAttribute('role', 'status');
            toast.setAttribute('aria-live', 'polite');
            toast.style.cssText = [
                'position:fixed', 'right:20px', 'bottom:24px', 'z-index:2147483647',
                'max-width:calc(100vw - 40px)', 'box-sizing:border-box', 'padding:12px 18px',
                'font:500 15px/1.5 system-ui,sans-serif', 'color:white',
                'border-radius:12px', 'box-shadow:0 5px 24px #0003', 'pointer-events:none',
            ].join(';');
            document.documentElement.append(toast);
        }
        toast.style.backgroundColor = kind === 'error' ? '#c62828' : '#1264ce';
        toast.textContent = message;
        clearTimeout(hideTimer);
        hideTimer = setTimeout(() => toast.remove(), 2600);
    }

    function postUrl(href) {
        if (!href) return null;
        let url;
        try {
            url = new URL(href, location.href);
        } catch {
            return null;
        }
        if (!/^(?:(?:www|mobile)\.)?(?:x|twitter)\.com$/i.test(url.hostname)) return null;
        const match = url.pathname.match(/^\/(\w{1,15}|i\/web)\/status\/([1-9]\d{0,19})(?:\/|$)/);
        return match ? 'https://x.com/' + match[1] + '/status/' + match[2] : null;
    }

    function articleAt(target, y) {
        const article = target.closest(articleSelector);
        if (article) return article;
        // 竖图两边的空白可能属于外层列表行，按点击高度找同一行里的帖子。
        if (target.closest('aside, nav, header, [data-testid="sidebarColumn"], [role="dialog"], button, [role="button"]')) return null;
        const cell = target.closest('[data-testid="cellInnerDiv"]');
        const area = cell || target.closest('[data-testid="primaryColumn"]');
        if (!area) return null;
        for (const post of area.querySelectorAll(articleSelector)) {
            const rect = post.getBoundingClientRect();
            if (rect.width && rect.top <= y && y < rect.bottom) return post;
        }
        return null;
    }

    function findPost(target, article) {
        const direct = postUrl(target.closest('a[href]')?.href);
        if (!article) {
            if (direct) return direct;
            if (target.closest('[role="dialog"]') && target.closest('img, video, [data-testid="videoPlayer"]')) {
                return postUrl(location.href);
            }
            return null;
        }
        // 点中引用帖时先找它的时间链接。点击外层留白时跳过引用帖。
        const quote = target.closest('div[role="link"]');
        const scopes = quote && article.contains(quote) ? [quote, article] : [article];
        for (const scope of scopes) {
            for (const time of scope.querySelectorAll('time')) {
                const anchor = time.closest('a[href]');
                if (anchor?.closest(articleSelector) !== article) continue;
                const nested = time.closest('div[role="link"]');
                if (nested && nested !== scope && scope.contains(nested)) continue;
                const url = postUrl(anchor.href);
                if (url) return url;
            }
        }
        if (direct) return direct;
        // 有些时间链接用普通文字代替 time。只接受正文和引用区以外唯一的帖子地址。
        const permalinks = new Set();
        for (const anchor of article.querySelectorAll('a[href*="/status/"]')) {
            if (anchor.closest(articleSelector) !== article) continue;
            const nested = anchor.closest('div[role="link"]');
            if (nested && article.contains(nested) && !nested.contains(target)) continue;
            if (anchor.closest('[data-testid="tweetText"], [data-testid="card.wrapper"]')) continue;
            const url = postUrl(anchor.href);
            if (!url) continue;
            if (/\/(?:photo|video|analytics)(?:\/|$)/.test(anchor.pathname)) return url;
            if (/\/status\/\d+\/?$/.test(anchor.pathname)) permalinks.add(url);
        }
        if (permalinks.size === 1) return permalinks.values().next().value;
        // 详情主帖的发布时间有时是纯文本。此时用地址栏，避免把其他回复当作主帖。
        const current = postUrl(location.href);
        const column = article.closest('[data-testid="primaryColumn"]') || article.closest('main');
        if (current && column && (article.matches('[tabindex="-1"]') || column.querySelector(articleSelector) === article)) {
            return current;
        }
        return null;
    }

    function send(url) {
        if (pending.has(url)) return;
        pending.add(url);
        const finish = (message, kind) => {
            pending.delete(url);
            notify(message, kind);
        };
        const unavailable = () => finish('连接失败，请先打开链接解析下载器', 'error');
        try {
            GM_xmlhttpRequest({
                method: 'POST',
                url: 'http://127.0.0.1:48537/x-post',
                headers: { 'Content-Type': 'text/plain', 'X-LinkDownloader': 'x-post-v1' },
                data: url,
                anonymous: true,
                timeout: 5000,
                onload(response) {
                    if (response.status === 200 && response.responseText === 'added') {
                        finish('帖子链接已发送到下载器');
                    } else if (response.status === 200 && response.responseText === 'duplicate') {
                        finish('帖子已在解析列表中');
                    } else {
                        finish('下载器未确认接收，请重试', 'error');
                    }
                },
                onerror: unavailable,
                onabort: unavailable,
                ontimeout: () => finish('下载器响应超时，请检查解析列表', 'error'),
            });
        } catch {
            unavailable();
        }
    }

    window.addEventListener('click', event => {
        if (!event.isTrusted || !event.altKey || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
        const target = event.target;
        if (!(target instanceof Element) || target.closest('input, textarea, [contenteditable="true"]')) return;
        const article = articleAt(target, event.clientY);
        const url = findPost(target, article);
        if (!url && !article) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        if (url) send(url);
        else notify('未识别到帖子链接，请 Alt 点击发布时间', 'error');
    }, true);
})();
