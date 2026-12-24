"""只接收本机油猴脚本发送的 X 帖子，交给主窗口的解析列表。"""
import logging
import re
import threading
from concurrent.futures import Future, TimeoutError
from http.client import HTTPMessage
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import BinaryIO, TYPE_CHECKING

if TYPE_CHECKING:
    from .gui import MainWindow


ADDRESS = ('127.0.0.1', 48537)
_POST = re.compile(rb'https://x\.com/(?:[A-Za-z0-9_]{1,15}|i/web)/status/[1-9][0-9]{0,19}')
log = logging.getLogger('app')


class _Server(HTTPServer):
    allow_reuse_address = False
    window: 'MainWindow'


class _Handler(BaseHTTPRequestHandler):
    # 请求字段由 BaseHTTPRequestHandler 在分派 do_POST 前填入。
    server: _Server
    path: str
    headers: HTTPMessage
    rfile: BinaryIO
    wfile: BinaryIO
    timeout = 3

    def log_message(self, *args):
        pass  # 不记录帖子链接

    def reply(self, status, body=b''):
        self.send_response(status)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # 不开放跨域预检。普通网页的表单不能设置这个自定义请求头。
        if (self.path != '/x-post' or self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}'
                or self.headers.get('X-LinkDownloader') != 'x-post-v1'):
            return self.reply(403)
        length = self.headers.get('Content-Length', '')
        if not re.fullmatch('[1-9][0-9]?', length) or 'Transfer-Encoding' in self.headers:
            return self.reply(400)
        data = self.rfile.read(int(length))
        if len(data) != int(length) or not _POST.fullmatch(data):
            return self.reply(400)

        window = self.server.window
        result = Future()

        def submit():
            if not result.set_running_or_notify_cancel():
                return
            try:
                if getattr(window, '_shutting_down', False):
                    result.set_result(None)
                    return
                added = window._submit_x_post(data.decode('ascii'))
                result.set_result(b'added' if added else b'duplicate')
            except Exception as exc:
                result.set_exception(exc)

        try:
            window.bridge.ui_call.emit(submit)
            status = result.result(timeout=3)
        except TimeoutError:
            result.cancel()
            return self.reply(503)
        except Exception:
            log.exception('无法将 X 帖子加入解析列表')
            return self.reply(503)
        if status is None:
            return self.reply(503)
        self.reply(200, status)


def start(window, address=ADDRESS):
    try:
        server = _Server(address, _Handler)
    except OSError as exc:
        log.warning('X 帖子接收服务启动失败：%s', exc)
        return None
    server.window = window
    threading.Thread(target=server.serve_forever, args=(0.1,), name='x-post', daemon=True).start()
    return server
