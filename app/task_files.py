"""电脑版任务的临时文件清单。只有写入时登记的文件才允许取消清理。"""
import contextlib
import os
import re
import stat
import threading
import uuid


from .config import FILENAME_TEMPLATES


_publish_lock = threading.Lock()


def _move_new(source, dest):
    if os.name == 'nt':
        os.rename(source, dest)  # Windows 不覆盖
    else:
        os.link(source, dest)
        os.unlink(source)


def name_suffixes(auto_rename):
    """先试原名。关闭自动另存时，手动重新下载仍用旧版的括号编号。"""
    yield ''
    for i in range(1, 10000):
        yield f'_{i}' if auto_rename else f' ({i + 1})'
    raise OSError('同名文件太多，请更换下载目录')


def _units(text):
    # NTFS 按 UTF-16 代码单元计数，常用汉字占 1，部分 emoji 和生僻字占 2。
    if os.name == 'nt':
        return len(text.encode('utf-16-le')) // 2
    return len(os.fsencode(text))


def _cut(text, limit):
    if os.name == 'nt':
        return text.encode('utf-16-le')[:2 * limit].decode('utf-16-le', errors='ignore')
    return text.encode('utf-8')[:limit].decode('utf-8', errors='ignore')


def stem_room(directory, tail):
    """Win32 的 260 包括结尾的 NUL。目录、分隔符和实际后缀都按最终路径计算。"""
    if os.name != 'nt':
        return 255 - _units(tail)
    prefix = os.path.join(os.path.abspath(directory), '')
    # 单个文件名连扩展名、重名编号共 200，给日后移动文件预留目录空间。
    return min(200, 259 - _units(prefix)) - _units(tail)


def fit_stem(stem, room, margins=(0, 0)):
    """margins 是标题两侧的字符数。只裁标题，不用分隔符猜作者名的位置。"""
    if room < 1:
        raise OSError('保存路径太长，请选择更短的下载目录')
    if _units(stem) <= room:
        return stem
    left, right = margins
    end = len(stem) - right
    before, title, after = stem[:left], stem[left:end], stem[end:]
    available = room - _units(before + after)
    if available <= 0:
        # 极端情况：目录太深，连作者本身都放不下。先省去分隔符。
        name = before.removesuffix(' - ') if before.endswith(' - ') else before.removesuffix('_')
        name = name or after.removeprefix('_')
        return _cut(name, room).rstrip(' .') or '_'
    return before + (_cut(title, available).rstrip(' .') or '_') + after


def fitted_path(target, suffix='', margins=(0, 0)):
    directory, name = os.path.split(target)
    stem, ext = os.path.splitext(name)
    tail = suffix + ext
    return os.path.join(directory, fit_stem(stem, stem_room(directory, tail), margins) + tail)


def publish_file(source, target, auto_rename, margins=(0, 0)):
    """单文件也在落盘时抢占名字，避免并发下载相互覆盖。"""
    for suffix in name_suffixes(auto_rename):
        path = fitted_path(target, suffix, margins)
        try:
            _move_new(source, path)
            return path
        except FileExistsError:
            continue


def output_template(task, s, now_name):
    """输出文件名模板（完整路径，yt-dlp 格式）：下载目录 [/平台[/作者]]/文件名模板"""
    tmpl = FILENAME_TEMPLATES[s.filename_template][1].replace('{quality}', task.tag.replace('%', '%%'))
    if task.live:
        # yt-dlp 会在标题后面加上现在的时间，但是只到分钟，标题太长时还会被截掉，再录一次就和上次的重名：自己加
        tmpl = tmpl.replace('%(title)s', f'%(vd_title)s {task.began or now_name()}')
    # 自动分文件夹：平台名是我们自己的中文名，作者交给 yt-dlp 模板（会自动去掉非法字符）
    platform_dir = re.sub(r'[\\/:*?"<>|]+', ' ', task.video.platform or '其它').strip().replace('%', '%%')
    if s.subfolder == 'platform':
        tmpl = os.path.join(platform_dir, tmpl)
    elif s.subfolder == 'platform_uploader':
        tmpl = os.path.join(platform_dir, '%(uploader,channel,creator|未知作者).40s', tmpl)
    return os.path.join(os.fspath(task.out_dir).replace('%', '%%'), tmpl)


def signature(path, directory=False):
    try:
        s = os.lstat(path)
        if not (stat.S_ISDIR if directory else stat.S_ISREG)(s.st_mode) or not s.st_ino:
            return None
        return [s.st_dev, s.st_ino] + ([] if directory else [s.st_size, s.st_mtime_ns])
    except (OSError, ValueError):
        return None


def output_paths(outputs, fallback):
    """旧记录只认明确的单文件，新记录按清单核对。目录不能当成文件清单。"""
    if outputs is None:
        stamp = signature(fallback) if fallback else None
        return [(fallback, stamp)] if stamp else []
    return [(f['path'], f['stamp']) for f in outputs if isinstance(f, dict) and f.get('stamp')
            and isinstance(f.get('path'), str) and signature(f['path']) == f['stamp']]


def batch_file_count(tasks):
    """文件变动、丢失或没有可用清单时，仍然统计本来应传的文件。"""
    return sum(max(1, len(t.get('outputs') or [])) for t in tasks if t.get('status') == 'completed')


def batch_paths(tasks):
    """引擎只交回选中的成品，文件编号同 queue.OutputFile。"""
    for task in tasks:
        base = task.get('filePath')
        if task.get('status') != 'completed' or not base:
            continue
        if 'outputs' not in task:
            yield from output_paths(None, base)
            continue
        for f in task.get('outputs') or []:
            rel = f.get('relative', '')
            path = os.path.join(base, rel) if rel else base
            if rel and (os.path.splitdrive(rel)[0] or os.path.isabs(rel) or '..' in rel.replace('\\', '/').split('/')
                        or os.path.realpath(path) != os.path.join(os.path.realpath(base), rel)):
                continue
            stamp = signature(path)
            if not stamp:
                continue
            # GetFileInformationByHandle 返回 32 位卷序列号，Python 的 st_dev 可能是 64 位。
            volume = stamp[0] & 0xffffffff if os.name == 'nt' else stamp[0]
            if f.get('id') == f'{volume:x}:{stamp[1]:x}' and stamp[2:] == [f.get('size'), f.get('modified')]:
                yield path, stamp


class TaskFiles:
    def __init__(self, root):
        self.root = os.path.realpath(root)
        self._lock = threading.RLock()
        self._dirs = {}
        self._files = {}
        self._gallery = {}
        self.margins = (0, 0)
        self._subdirs = {}
        self._sealed = set()
        self._streams = set()
        self._live = set()
        self._active = set()

    def _inside(self, path):
        try:
            return os.path.commonpath([self.root, os.path.realpath(path)]) == self.root
        except (ValueError, OSError):
            return False

    def output(self, path, kind, index=0, existing=False):
        stamp = signature(path) if path and self._inside(path) else None
        if stamp and (not existing or self._files.get(path) == stamp):
            return dict(path=path, kind=kind, index=index, ext=os.path.splitext(path)[1][1:].lower(), stamp=stamp)

    def set_template(self, ydl, template, info):
        # 先让 yt-dlp 按实际模板清理作者、清晰度、ID、录制时间等字段。
        name = os.path.basename(template).removesuffix('.%(ext)s')
        field = '%(vd_title)s' if '%(vd_title)s' in name else '%(title)s'
        before, _, after = name.partition(field)
        self.margins = tuple(len(ydl.evaluate_outtmpl(part, info, True)) if part else 0
                             for part in (before, after))

    @staticmethod
    def _work_name(target):
        # 临时目录、分片、续传状态和转码文件会追加后缀。只缩短工作名，最终名留到交付时确定。
        directory, name = os.path.split(os.path.abspath(target))
        overhead = '.vd-' + '0' * 16 + '/.part.vdstate.old-' + '0' * 32
        if _units(name) > stem_room(directory, overhead):
            return 'media' + os.path.splitext(name)[1]
        return name

    def temp(self, target):
        """yt-dlp 的 temp 和最终输出分开。同名的另一个任务不会复用这些分片。"""
        parent = os.path.dirname(os.path.abspath(target))
        name = self._work_name(target)
        with self._lock:
            for folder, (original, identity) in self._dirs.items():
                if not identity or original != target or signature(folder, True) != identity:
                    continue
                # 暂停期间被换过文件、有人放进同名文件，整组都不接管。
                if folder in self._active or all(
                        self._files.get(p) and self._files[p] == signature(p)
                        for p in (os.path.join(folder, x) for x in os.listdir(folder))
                        if not re.search(r'\.old-[0-9a-f]{32}$', p)):  # 留存的旧资源，既不复用也不删
                    self._active.add(folder)
                    self.stream(os.path.join(folder, name))
                    return os.path.join(folder, name)
            folder = os.path.join(parent, '.vd-' + uuid.uuid4().hex[:16])
            os.makedirs(folder)
            self._active.add(folder)
            self._dirs[folder] = [target, signature(folder, True)]
            path = os.path.join(folder, name)
            self.stream(path)
            return path

    def stream(self, path):
        with self._lock:
            self._streams.add(os.path.abspath(path))

    def watch(self, ydl, task):
        self._active.clear()
        self._sealed.clear()
        if task.live:
            # 直播直接写入下载目录，.ts 和转换后的 .mp4 必须使用同一个主名。
            if hasattr(ydl, 'get_output_path'):
                output = ydl.get_output_path

                def live_path(dir_type='', filename=None):
                    path = output(dir_type, filename)
                    if not filename:
                        return path
                    base, ext = os.path.splitext(path)
                    fitted = fitted_path(base + '.mp4', margins=self.margins)
                    return os.path.splitext(fitted)[0] + ext

                ydl.get_output_path = live_path
                task._expected_name = live_path(filename=task._expected_name)
            name = task._expected_name
            if name:
                self._live = {p for p in (name, os.path.splitext(name)[0] + '.ts') if not os.path.lexists(p)}
            return
        if not hasattr(ydl, 'get_output_path'):
            return
        output, download = ydl.get_output_path, ydl.dl
        covers = set()

        def path(dir_type='', filename=None):
            dest = output(dir_type, filename)
            # 最终文件也要隔离，否则下载器会先看到旁边的同名成品，直接返回「已下载」。
            return self.temp(dest) if filename and dir_type in ('', 'default', 'temp', 'thumbnail') else dest

        def dl(name, *args, **kwargs):
            self.stream(name)
            info = args[0] if args else kwargs.get('info')
            # 封面早于视频写完。中途取消时没有最终结果，只认下载器此刻交回的文件和签名。
            if ydl.params.get('writethumbnail') and info:
                for thumb in info.get('thumbnails') or ():
                    cover = thumb.get('filepath')
                    if not cover or cover in covers:
                        continue
                    folder = os.path.dirname(cover)
                    if folder in self._active and signature(folder, True) == self._dirs[folder][1]:
                        self.finished(cover, changed=True)
                        covers.add(cover)  # 双流只记一次。暂停恢复后会重新校验目录并重新下载封面。
            part = os.path.abspath(name) + '.part'
            state = part + '.vdstate'
            if os.path.lexists(state) or os.path.lexists(state + '.tmp'):
                from . import fastdl, fastfd
                # 多连接预分配的文件中间还有空洞。只保留本任务的旧进度，普通下载器从头开始。
                with self._lock:
                    for p in (part, state, state + '.tmp'):
                        if os.path.lexists(p) and (p not in self._files or self._files[p] != signature(p)):
                            raise fastdl.DownloadFailed('临时文件已变动，请检查保存目录')
                    if not fastfd.can_resume(info, ydl.params):
                        fastdl.park_partial(part, state)
            return download(name, *args, **kwargs)

        ydl.get_output_path, ydl.dl = path, dl
        return True

    def reopen(self, path, companions):
        # 只重新启用这一个目录，绝不把邻居或途中换入的文件登记为下载所得。
        with self._lock:
            folder = os.path.dirname(path)
            if (folder not in self._dirs or not self._inside(folder)
                    or signature(folder, True) != self._dirs[folder][1]):
                raise OSError('原任务目录已变动，已保留现有文件，请检查保存位置')
            for p in (path, *companions):
                parent = os.path.dirname(p)
                if (not self._files.get(p) or signature(p) != self._files[p] or not self._inside(p)
                        or parent != folder and (os.path.dirname(parent) != folder
                        or not self._subdirs.get(parent) or signature(parent, True) != self._subdirs[parent])):
                    raise OSError('原文件已变动，已保留现有文件，请检查保存位置')
            self._active = {folder}
            self._sealed.update((path, *companions))

    def check(self, path):
        """核对并返回本任务登记的文件签名。被替换的文件不能移动、覆盖、删除或上传。"""
        if not self._active:
            return None
        stamp = self._files.get(path)
        if not stamp or stamp != signature(path) or not self._inside(path):
            raise OSError('下载文件已变化，请重新下载')
        return stamp

    def finished(self, path, *, changed=False):
        """只在下载器刚交还文件，或本程序确实生成了新文件时登记。"""
        if not self._active:
            return
        with self._lock:
            folder = os.path.dirname(path)
            identity = self._dirs[folder][1] if folder in self._active else self._subdirs.get(folder)
            stamp = signature(path)
            if not stamp or not identity or signature(folder, True) != identity or not self._inside(path):
                raise OSError('下载文件位置已变化，请重新下载')
            if not changed and path in self._files and self._files[path] != stamp:
                raise OSError('下载文件已变化，请重新下载')
            self._files[path] = stamp
            self._sealed.add(path)

    def make_data_dir(self, folder):
        if not self._active:
            return
        with self._lock:
            if os.path.dirname(folder) not in self._active or not self._inside(folder):
                raise OSError('弹幕临时目录已变化，请重新下载')
            os.mkdir(folder)
            self._subdirs[folder] = signature(folder, True)

    def publish(self, task, original, auto_rename=True):
        """在同盘一次移出成品。同组视频、字幕、弹幕和封面共用一个空闲名字。"""
        folder, name = os.path.split(original)
        stem = os.path.splitext(name)[0]
        root = os.path.dirname(folder)
        if folder not in self._active or not self._inside(folder) or signature(folder, True) != self._dirs[folder][1]:
            raise OSError('下载临时目录已变化，请重新下载')
        parts = {}
        for p in (task.filepath, task.burned_path, task.danmaku_xml, *task.attachments):
            if not p or p in parts or not signature(p):
                continue  # 嵌入字幕后已删掉独立字幕
            parent, leaf = os.path.split(p)
            if not leaf.startswith(stem) or parent not in (folder, os.path.join(folder, '弹幕数据')):
                raise OSError('下载文件位置已变化，请重新下载')
            dest = root if parent == folder else os.path.join(root, '弹幕数据')
            if not self._inside(dest):
                raise OSError('保存目录已变化，请重新下载')
            if dest != root:
                os.makedirs(dest, exist_ok=True)
            self.check(p)
            parts[p] = (dest, leaf[len(stem):], self._files[p])
        if task.filepath not in parts:
            raise OSError('没有找到本次下载的成品')
        if task.option.convert == 'gif+mp4' and original not in parts:
            raise OSError('没有找到本次下载的原始 MP4，请重新下载')
        requested = self._dirs[folder][0]
        if os.path.splitext(self._work_name(requested))[0] == stem:
            stem = os.path.splitext(os.path.basename(requested))[0]
        room = min(stem_room(dest, ext) for dest, ext, _ in parts.values())
        with _publish_lock:
            for suffix in name_suffixes(auto_rename):
                base = fit_stem(stem, room - _units(suffix), self.margins) + suffix
                targets = {p: os.path.join(dest, base + ext) for p, (dest, ext, _) in parts.items()}
                if any(os.path.lexists(t) for t in targets.values()):
                    continue
                moved = []
                try:
                    for p, target in targets.items():
                        if signature(p) != parts[p][2]:
                            raise OSError('下载文件已变化，请重新下载')
                        _move_new(p, target)
                        moved.append(p)
                except OSError as e:
                    for p in reversed(moved):
                        if signature(targets[p]) == parts[p][2]:
                            _move_new(targets[p], p)
                    if isinstance(e, FileExistsError):
                        continue
                    raise
                break
        task.filepath = task._expected_name = targets[task.filepath]
        task.burned_path = targets.get(task.burned_path, '')
        task.danmaku_xml = targets.get(task.danmaku_xml, '')
        task.attachments = {targets[p]: k for p, k in task.attachments.items() if p in targets}
        self.cleanup()

    def gallery_file(self, requested):
        """图文续传只复用本任务已经保存的文件，含自动编号和纠正后的扩展名。"""
        path = self._gallery.get(requested)
        if path and self._files.get(path) and self._files[path] == signature(path):
            return path

    def remember(self, path, gallery_path=None):
        with self._lock:
            stamp = signature(path)
            if stamp and self._inside(path):
                self._files[path] = stamp
                if gallery_path:
                    self._gallery[gallery_path] = path

    def collect(self):
        """只在下载器交还文件时调用。取消、重开软件都不能重新认领。"""
        with self._lock:
            for path in self._live:
                self.remember(path)
            for folder, (original, identity) in self._dirs.items():
                if folder not in self._active or not identity or signature(folder, True) != identity:
                    continue
                base, ext = os.path.splitext(self._work_name(original))
                exact = {base + '.temp' + ext}
                for path in self._streams:
                    if os.path.dirname(path) == folder:
                        name = os.path.basename(path)
                        exact.update(name + x for x in ('', '.part', '.part.vdstate', '.part.vdstate.tmp', '.ytdl', '.ytdl.tmp'))
                with contextlib.suppress(OSError):
                    for name in os.listdir(folder):
                        if name in exact or re.sub(r'-Frag\d+(?:\.part)?$', '', name) in exact:
                            path = os.path.join(folder, name)
                            if path not in self._sealed:
                                self.remember(path)

    def cleanup(self, old=None):
        with self._lock:
            removed = 0
            for path, stamp in list(self._files.items()):
                folder = os.path.dirname(path)
                if old and self._dirs.get(folder, [None])[0] != old:
                    continue
                if not stamp or not self._inside(path) or signature(path) != stamp:
                    continue
                try:
                    os.remove(path)
                except OSError:
                    continue
                del self._files[path]
                removed += 1
            for folder, identity in list(self._subdirs.items()):
                if old and self._dirs.get(os.path.dirname(folder), [None])[0] != old:
                    continue
                if identity and self._inside(folder) and signature(folder, True) == identity:
                    with contextlib.suppress(OSError):
                        os.rmdir(folder)  # 只收回本任务建立的空目录
                        del self._subdirs[folder]
            for folder, (original, identity) in list(self._dirs.items()):
                if identity and (not old or old == original) and self._inside(folder) and signature(folder, True) == identity:
                    with contextlib.suppress(OSError):
                        os.rmdir(folder)
                        del self._dirs[folder]
            return removed

    def dump(self):
        with self._lock:
            return {'dirs': self._dirs.copy(), 'files': self._files.copy(), 'subdirs': self._subdirs.copy(),
                    'gallery': self._gallery.copy(), 'margins': self.margins}

    def restore(self, data):
        if not isinstance(data, dict):
            return
        for key in ('dirs', 'files', 'subdirs'):
            entries = data.get(key)
            if not isinstance(entries, dict):
                continue
            for path, value in entries.items():
                if not isinstance(path, str) or not isinstance(value, list) or not self._inside(path):
                    continue
                if key == 'dirs':
                    if (len(value) == 2 and isinstance(value[0], str) and value[1]
                            and re.fullmatch(r'\.vd-[a-f0-9]{16}', os.path.basename(path))
                            and signature(path, True) == value[1]):
                        self._dirs[path] = value
                elif key == 'subdirs':
                    if (os.path.dirname(path) in self._dirs and os.path.basename(path) == '弹幕数据'
                            and signature(path, True) == value):
                        self._subdirs[path] = value
                elif len(value) == 4 and signature(path) == value:
                    self._files[path] = value
        margins = data.get('margins')
        if isinstance(margins, (list, tuple)) and len(margins) == 2 and all(type(n) is int and n >= 0 for n in margins):
            self.margins = tuple(margins)
        gallery = data.get('gallery')
        if isinstance(gallery, dict):
            self._gallery = {k: v for k, v in gallery.items() if isinstance(v, str) and v in self._files}
