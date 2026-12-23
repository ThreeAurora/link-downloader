// ==UserScript==
// @name         X 帖子发送到链接解析下载器
// @namespace    https://github.com/ThreeAurora/link-downloader
// @version      1.0.0
// @description  Alt + 左键点击 X 帖子，将链接加入本机链接解析下载器的解析列表，下载由你手动选择。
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

    const articleSelector = 'article[data-testid="tweet"], article[role="article"], [data-testid="tweet"]';
    const pending = new Set();
    let toast;
    let hideTimer;

    function notify(message) {
        if (!toast || !toast.isConnected) {
            toast = document.createElement('div');
            toast.setAttribute('role', 'status');
            toast.setAttribute('aria-live', 'polite');
            toast.style.cssText = [
                'position:fixed', 'right:20px', 'bottom:24px', 'z-index:2147483647',
                'max-width:calc(100vw - 40px)', 'box-sizing:border-box', 'padding:12px 18px',
                'font:500 15px/1.5 system-ui,sans-serif', 'color:white', 'background:#1264ce',
                'border-radius:12px', 'box-shadow:0 5px 24px #0003', 'pointer-events:none',
            ].join(';');
            document.documentElement.append(toast);
        }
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

    function findPost(target) {
        const link = target.closest('a[href]');
        const direct = postUrl(link?.href);
        const article = target.closest(articleSelector);
        if (!article) {
            if (direct) return direct;
            if (target.closest('[role="dialog"]') && target.closest('img, video, [data-testid="videoPlayer"]')) {
                return postUrl(location.href);
            }
            return null;
        }
        // 从点击处向外查找，引用帖优先使用自己的时间链接。
        let scope = target;
        while (scope) {
            if (scope === article || scope.matches('[role="link"]')) {
                for (const time of scope.querySelectorAll('time')) {
                    const anchor = time.closest('a[href]');
                    if (anchor?.closest(articleSelector) !== article) continue;
                    const url = postUrl(anchor.href);
                    if (url) return url;
                }
            }
            if (scope === article) break;
            scope = scope.parentElement;
        }
        if (direct) return direct;
        for (const anchor of article.querySelectorAll('a[href*="/status/"]')) {
            if (anchor.closest(articleSelector) !== article) continue;
            if (!/\/(?:photo|video|analytics)(?:\/|$)/.test(anchor.pathname)) continue;
            const url = postUrl(anchor.href);
            if (url) return url;
        }
        return null;
    }

    function send(url) {
        if (pending.has(url)) return;
        pending.add(url);
        const finish = message => {
            pending.delete(url);
            notify(message);
        };
        const unavailable = () => finish('连接失败，请先打开链接解析下载器');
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
                        finish('下载器未确认接收，请重试');
                    }
                },
                onerror: unavailable,
                onabort: unavailable,
                ontimeout: () => finish('下载器响应超时，请检查解析列表'),
            });
        } catch {
            unavailable();
        }
    }

    window.addEventListener('click', event => {
        if (!event.isTrusted || !event.altKey || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
        const target = event.target;
        if (!(target instanceof Element) || target.closest('input, textarea, [contenteditable="true"]')) return;
        const url = findPost(target);
        if (!url && !target.closest(articleSelector)) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        if (url) send(url);
        else notify('未识别到帖子链接，请 Alt 点击发布时间');
    }, true);
})();
