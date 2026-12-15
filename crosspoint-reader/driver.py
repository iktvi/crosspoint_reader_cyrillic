import os
import time
import urllib.error
import urllib.parse
import urllib.request

from calibre.devices.errors import ControlError
from calibre.devices.interface import DevicePlugin
from calibre.devices.usbms.deviceconfig import DeviceConfig
from calibre.devices.usbms.books import Book, BookList
from calibre.ebooks.metadata.book.base import Metadata

from . import ws_client
from .config import CrossPointConfigWidget, PREFS
from .log import add_log


class CrossPointDevice(DeviceConfig, DevicePlugin):
    name = 'CrossPoint Reader'
    gui_name = 'CrossPoint Reader'
    description = 'CrossPoint Reader wireless device'
    supported_platforms = ['windows', 'osx', 'linux']
    author = 'CrossPoint Reader'
    version = (0, 2, 10)

    # Fake USB IDs to prevent Calibre from scanning for a physical USB device.
    # CrossPoint Reader connects over WiFi, so we need Calibre to treat this
    # as a MANAGES_DEVICE_PRESENCE plugin and skip USB detection entirely.
    VENDOR_ID = [0xFFFF]
    PRODUCT_ID = [0xFFFF]
    BCD = [0xFFFF]

    FORMATS = ['epub']
    ALL_FORMATS = ['epub']
    SUPPORTS_SUB_DIRS = True
    MUST_READ_METADATA = False
    MANAGES_DEVICE_PRESENCE = True
    DEVICE_PLUGBOARD_NAME = 'CROSSPOINT_READER'
    SUPPORTS_DEVICE_DB = False
    # Disable Calibre's device cache so we always refresh from device.
    device_is_usb_mass_storage = False

    def __init__(self, path):
        super().__init__(path)
        self.is_connected = False
        self.device_host = None
        self.device_port = None
        self.device_model = None  # 'X3' | 'X4' | 'X4 Pro' | 'X4 Classic' from /api/status
        self.last_discovery = 0.0
        self.report_progress = lambda x, y: x
        self._debug_enabled = False

    def _log(self, message):
        add_log(message)
        if self._debug_enabled:
            try:
                self.report_progress(0.0, message)
            except Exception:
                pass

    # Device discovery / presence
    def _discover(self):
        now = time.time()
        if now - self.last_discovery < 2.0:
            return None, None
        self.last_discovery = now
        host, port = ws_client.discover_device(
            timeout=1.0,
            debug=PREFS['debug'],
            logger=self._log,
            extra_hosts=[PREFS['host']],
        )
        if host and port:
            return host, port
        return None, None

    def _ping(self):
        """Return True if the device is reachable via HTTP."""
        try:
            self._http_get_json('/api/status', timeout=3)
            return True
        except Exception:
            return False

    def detect_managed_devices(self, devices_on_system, force_refresh=False):
        debug = PREFS['debug']
        self._debug_enabled = debug
        if self.is_connected:
            if self._ping():
                return self
            self._log('[CrossPoint] device unreachable, disconnecting')
            self.is_connected = False
            self.device_host = None
            self.device_port = None
            self.device_model = None
            return None
        if debug:
            self._log('[CrossPoint] detect_managed_devices')
        host, port = self._discover()
        if host:
            if debug:
                self._log(f'[CrossPoint] discovered {host} {port}')
            self.device_host = host
            self.device_port = port
            self.is_connected = True
            self._detect_device_model()
            return self
        if debug:
            self._log('[CrossPoint] discovery failed')
        return None

    def _detect_device_model(self):
        """Query /api/status for the device model (X3/X4/X4 Pro/X4 Classic), like the web UI."""
        try:
            status = self._http_get_json('/api/status', timeout=4)
            model = (status or {}).get('device')
            key = self._normalize_model_key(model)
            if key:
                self.device_model = self._model_display_name(key)
                self._log(f'[CrossPoint] detected device model: {self.device_model}')
            else:
                self._log('[CrossPoint] /api/status returned no device model')
        except Exception as exc:
            self._log(f'[CrossPoint] device model detection failed: {exc}')
        return self.device_model

    @staticmethod
    def _normalize_model_key(model):
        """Map a firmware device token ('xteink_x4_pro', 'xteink_x4_classic', 'X4', ...) to a known profile key."""
        import re as _re
        compact = _re.sub(r'[^A-Za-z0-9]', '', str(model or '')).upper()
        if 'X4CLASSIC' in compact or 'X4C' in compact:
            return 'X4 CLASSIC'
        if 'X4PRO' in compact:
            return 'X4 PRO'
        for key in ('X3', 'X4'):
            if _re.sub(r'[^A-Za-z0-9]', '', key).upper() in compact:
                return key
        return

    @staticmethod
    def _model_display_name(key):
        if key == 'X4 PRO':
            return 'X4 Pro'
        if key == 'X4 CLASSIC':
            return 'X4 Classic'
        return key

    def open(self, connected_device, library_uuid):
        if not self.is_connected:
            raise ControlError(desc='Attempt to open a closed device')
        return True

    def get_device_information(self, end_session=True):
        host = self.device_host or PREFS['host']
        device_info = {
            'device_store_uuid': 'crosspoint-' + host.replace('.', '-'),
            'device_name': 'CrossPoint Reader',
            'device_version': '1',
        }
        return (self.gui_name, '1', '1', '', {'main': device_info})

    def reset(self, key='-1', log_packets=False, report_progress=None, detected_device=None):
        self.set_progress_reporter(report_progress)

    def set_progress_reporter(self, report_progress):
        if report_progress is None:
            self.report_progress = lambda x, y: x
        else:
            self.report_progress = report_progress

    def _http_base(self):
        host = self.device_host or PREFS['host']
        return f'http://{host}'

    def _device_id(self):
        """Stable id for the connected device, used to key the metadata cache."""
        host = self.device_host or PREFS['host']
        return 'crosspoint-' + host.replace('.', '-')

    def _http_get_json(self, path, params=None, timeout=5, safe_slash=True):
        url = self._http_base() + path
        if params:
            if safe_slash:
                query_parts = []
                for k, v in params.items():
                    if k == 'path':
                        val = urllib.parse.quote(str(v), safe='/')
                    else:
                        val = urllib.parse.quote(str(v))
                    query_parts.append(f"{k}={val}")
                url += '?' + '&'.join(query_parts)
            else:
                url += '?' + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                data = resp.read().decode('utf-8', 'ignore')
        except Exception as exc:
            # If it fails and we were using safe_slash, try without it
            if safe_slash:
                try:
                    url_no_safe = self._http_base() + path
                    if params:
                        url_no_safe += '?' + urllib.parse.urlencode(params)
                    with urllib.request.urlopen(url_no_safe, timeout=timeout) as resp:
                        data = resp.read().decode('utf-8', 'ignore')
                    return json.loads(data)
                except Exception:
                    raise ControlError(desc=f'HTTP request failed (tried both safe and unsafe slashes): {exc}')
            else:
                raise ControlError(desc=f'HTTP request failed: {exc}')
        try:
            import json
            return json.loads(data)
        except Exception as exc:
            raise ControlError(desc=f'Invalid JSON response: {exc}')

    def _http_post_form(self, path, data, timeout=5):
        url = self._http_base() + path
        # We must encode the 'path' parameter without encoding slashes as %2F.
        query_parts = []
        for k, v in data.items():
            if k == 'path':
                val = urllib.parse.quote(str(v), safe='/')
            else:
                val = urllib.parse.quote(str(v))
            query_parts.append(f"{k}={val}")
        body = '&'.join(query_parts).encode('utf-8')
        req = urllib.request.Request(url, data=body, method='POST',
                                     headers={'Content-Type': 'application/x-www-form-urlencoded'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read().decode('utf-8', 'ignore')
        except Exception as exc:
            raise ControlError(desc=f'HTTP request failed: {exc}')

    def config_widget(self):
        # Runs on the GUI thread; ensure the summary bridge exists (idempotent).
        try:
            from . import summary as summary_ui
            summary_ui.ensure_bridge()
        except Exception:
            pass
        return CrossPointConfigWidget()

    def save_settings(self, config_widget):
        config_widget.save()

    def _list_files_recursive(self, path='/'):
        """Return a flat list of (lpath, size) for all EPUB files on device."""
        results = []
        try:
            entries = self._http_get_json('/api/files', params={'path': path})
        except Exception as exc:
            self._log(f'[CrossPoint] listing {path} failed: {exc}')
            return results
        for entry in entries:
            name = entry.get('name', '')
            if not name:
                continue
            if path == '/':
                entry_path = '/' + name
            else:
                entry_path = path + '/' + name
            if entry.get('isDirectory'):
                results.extend(self._list_files_recursive(entry_path))
            elif entry.get('isEpub'):
                results.append((entry_path, entry.get('size', 0)))
        return results

    def books(self, oncard=None, end_session=True):
        if oncard is not None:
            return BookList(None, None, None)
        from . import metadata_cache as mc
        # Ensure the device is reachable before reading anything.
        if not self.is_connected or not self._ping():
            self._log('[CrossPoint] ensuring device connection')
            self.is_connected = False
            self.device_host = None
            self.device_port = None
            self.device_model = None
            self.last_discovery = 0.0
            host, port = self._discover()
            if not host:
                raise ControlError(desc='Device is not reachable')
            self.device_host = host
            self.device_port = port
            self.is_connected = True
            self._detect_device_model()
            if not self._ping():
                raise ControlError(desc='Device discovered but not responding to HTTP')
        file_list = self._list_files_recursive('/')
        bl = BookList(None, None, None)
        fetch_metadata = PREFS['fetch_metadata']
        device_id = self._device_id()
        library = self._build_library_index()
        seen = set()
        total = len(file_list)
        for i, (lpath, size) in enumerate(file_list):
            try:
                key = self._normalize_device_path(lpath)
                seen.add(key)
                if total:
                    self.report_progress(i / float(total), 'Reading books on device...')
                meta = None
                # Prefer the cache: a book sent from this machine is recognized
                # instantly (with its library uuid) so Calibre marks it on-device
                # without re-downloading. Size guards against a changed file.
                entry = mc.get_entry(device_id, key)
                if entry and entry.get('size') == size:
                    meta = Metadata(
                        entry.get('title') or os.path.splitext(os.path.basename(lpath))[0],
                        list(entry.get('authors') or []))
                    if entry.get('uuid'):
                        meta.uuid = entry['uuid']
                # Match the filename against the local library by title (no download).
                # A book can only be "on device" if it is in the library, so this
                # marks side-loaded books instantly when their name matches.
                if meta is None and library is not None:
                    m = self._match_from_library(library, lpath)
                    if m is not None:
                        meta = m
                        mc.put_many(device_id,
                                    [(key, mc.entry_from_metadata(size, m))])
                # Last resort, opt-in: download the EPUB to read its exact identity,
                # for library books whose on-device filename doesn't match the title.
                if meta is None and fetch_metadata:
                    m = self._fetch_epub_identity(lpath)
                    if m is not None:
                        meta = m
                        mc.put_many(device_id,
                                    [(key, mc.entry_from_metadata(size, m))])
                if meta is None:
                    meta = Metadata(os.path.splitext(os.path.basename(lpath))[0], [])
                book = Book('', lpath, size=size, other=meta)
                if getattr(meta, 'uuid', None):
                    book.uuid = meta.uuid
                bl.add_book(book, replace_metadata=True)
            except Exception as exc:
                self._log(f'[CrossPoint] could not process {lpath}: {exc}')
                try:
                    meta = Metadata(os.path.splitext(os.path.basename(lpath))[0], [])
                    book = Book('', lpath, size=size, other=meta)
                    bl.add_book(book, replace_metadata=True)
                except Exception:
                    pass
        if total:
            self.report_progress(1.0, 'Reading books on device...')
        # Forget files that are no longer on the device.
        mc.prune(device_id, seen)
        return bl

    def sync_booklists(self, booklists, end_session=True):
        # No on-device metadata sync supported.
        return None

    def card_prefix(self, end_session=True):
        return None, None

    def total_space(self, end_session=True):
        # Placeholder: the firmware does not report storage capacity.
        return 10 * 1024 * 1024 * 1024, 0, 0

    def free_space(self, end_session=True):
        # Placeholder: the firmware does not report storage capacity.
        return 10 * 1024 * 1024 * 1024, 0, 0

    @staticmethod
    def _sanitize_filename_component(name):
        """Make one filename component safe for the device filesystem.

        Preserves Unicode/Cyrillic while replacing characters that break
        Windows paths or the CrossPoint WebSocket protocol (colon is the
        field separator in the START message). Collapses repeated
        underscores and strips leading/trailing separators and dots.
        """
        import re
        s = re.sub(r'[\\/:*?"<>|]', '_', str(name or ''))
        s = re.sub(r'_+', '_', s).strip('_')
        s = re.sub(r'\s+', ' ', s).strip()
        return s.strip('. ')

    def _make_book_filename(self, mi, original_name):
        """Build the on-device filename: "First Author - Title.ext".

        Books always go to the device root, so the name carries the whole
        identity: only the FIRST author is used when a book has several,
        followed by the title. The result is sanitized for the device (and
        Windows) filesystem while keeping the original extension.
        """
        ext = os.path.splitext(original_name)[1] or '.epub'
        title = str(getattr(mi, 'title', '') or '').strip()
        authors = list(getattr(mi, 'authors', None) or [])
        author = str(authors[0]).strip() if authors else ''
        parts = []
        for part in (self._sanitize_filename_component(author),
                     self._sanitize_filename_component(title)):
            if part:
                parts.append(part)
        if not parts:
            # No usable metadata — fall back to the original file stem.
            stem = self._sanitize_filename_component(
                os.path.splitext(os.path.basename(original_name))[0])
            parts = [stem or 'book']
        stem = ' - '.join(parts)
        # Stay well below the 255-character filename limit of most filesystems.
        if len(stem) > 200:
            stem = stem[:200].rstrip('. ')
        return stem + ext

    def _delete_paths_on_device(self, paths):
        import json as _json
        norm_paths = [self._normalize_device_path(p) for p in paths]
        url = self._http_base() + '/delete'
        # Server expects form field 'paths' containing a JSON array string.
        body = urllib.parse.urlencode({'paths': _json.dumps(norm_paths)}).encode('utf-8')
        req = urllib.request.Request(url, data=body, method='POST',
                                     headers={'Content-Type': 'application/x-www-form-urlencoded'})
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
            return resp.status

    def _delete_upload_path_on_device(self, lpath):
        """Best-effort cleanup for a possibly partial upload."""
        self._delete_paths_on_device([lpath])

    def _file_exists_on_device(self, filename, path):
        """Return the on-device size of `filename` inside `path`, or None.

        Used to detect a duplicate before uploading so the old copy can be
        overwritten (the firmware refuses to overwrite an existing file).
        """
        try:
            entries = self._http_get_json('/api/files', params={'path': path})
        except Exception:
            return None
        for entry in entries:
            if not entry.get('isDirectory') and entry.get('name') == filename:
                return entry.get('size', 0)
        return None

    def upload_books(self, files, names, on_card=None, end_session=True, metadata=None):
        host = self.device_host or PREFS['host']
        port = self.device_port or PREFS['port']
        chunk_size = PREFS['chunk_size']
        if chunk_size > 10240:
            self._log(f'[CrossPoint] chunk_size capped to 10240 (was {chunk_size})')
            chunk_size = 10240
        debug = PREFS['debug']
        upload_retries = max(0, int(PREFS['upload_retries']))
        retry_delay = max(0, int(PREFS['retry_delay']))
        book_cooldown = max(0, int(PREFS['book_cooldown']))
        socket_timeout = max(5, int(PREFS['socket_timeout']))
        max_attempts = upload_retries + 1

        # Books always go to the device root: no folders are created on the
        # reader, every book is a flat file named "First Author - Title".
        target_dir = '/'

        optimize_enabled = bool(PREFS['optimize'])
        opt_profile = None
        summary_ui = None
        if optimize_enabled:
            from .optimizer import resolve_profile
            _, opt_profile = resolve_profile(PREFS['device_target'], self.device_model)
            # Open the live optimizer dialog up-front so the user sees steps stream.
            try:
                from . import summary as summary_ui
                summary_ui.begin('Optimizing %d book(s) for %s…' % (
                    len(files), opt_profile['label']))
            except Exception as exc:
                summary_ui = None
                self._log(f'[CrossPoint] could not open optimizer dialog: {exc}')

        paths = []
        summaries = []
        total = len(files)
        for i, (infile, name) in enumerate(zip(files, names)):
            if hasattr(infile, 'read'):
                filepath = getattr(infile, 'name', None)
                if not filepath:
                    raise ControlError(desc='In-memory uploads are not supported')
            else:
                filepath = infile
            filename = os.path.basename(name)
            if metadata and i < len(metadata):
                # Flat root-level file named "First Author - Title"; never
                # uses a template and never creates subfolders.
                filename = self._make_book_filename(metadata[i], filename)

            lpath = target_dir + filename

            # Handle a file that is already on the device. The firmware rejects
            # an upload over an existing file, so re-sending it would otherwise
            # error out and abort the whole batch. By default we just skip the
            # transfer and record it so it stays marked on-device; when the user
            # opts into overwriting, we delete the old copy first and re-upload.
            existing_size = self._file_exists_on_device(filename, target_dir)
            if existing_size is not None:
                if not PREFS['overwrite_existing']:
                    self._log(f'[CrossPoint] {filename} already on device; skipping')
                    paths.append((lpath, existing_size))
                    continue
                self._log(f'[CrossPoint] {filename} already on device; overwriting')
                try:
                    self._delete_paths_on_device([lpath])
                except Exception as exc:
                    self._log(f'[CrossPoint] pre-overwrite delete failed for {lpath}: {exc}')

            # Optionally optimize the EPUB to a temp file before uploading.
            send_path = filepath
            opt_temp = None
            if optimize_enabled and filepath.lower().endswith('.epub'):
                step_cb = summary_ui.step if summary_ui is not None else None
                opt_temp, summary = self._optimize_book(filepath, opt_profile,
                                                        step_cb=step_cb)
                if opt_temp is not None:
                    send_path = opt_temp
                if summary is not None:
                    summaries.append(summary)
                if summary_ui is not None:
                    summary_ui.step('SEND', 'Uploading %s …' % filename)

            def _progress(sent, size):
                if size > 0:
                    self.report_progress((i + sent / float(size)) / float(total),
                                         'Transferring books to device...')

            try:
                last_error = None
                for attempt in range(1, max_attempts + 1):
                    try:
                        if attempt > 1:
                            self.report_progress(i / float(total),
                                                 'Retrying transfer to device...')
                        ws_client.upload_file(
                            host,
                            port,
                            target_dir,
                            filename,
                            send_path,
                            chunk_size=chunk_size,
                            debug=debug,
                            progress_cb=_progress,
                            logger=self._log,
                            timeout=socket_timeout,
                        )
                        last_error = None
                        break
                    except ws_client.UploadError as exc:
                        last_error = exc
                        self._log(f'[CrossPoint] upload failed for {filename} '
                                  f'attempt {attempt}/{max_attempts}: {exc}')
                        if exc.upload_started:
                            try:
                                self._delete_upload_path_on_device(lpath)
                            except Exception as cleanup_exc:
                                self._log(f'[CrossPoint] partial upload cleanup ignored '
                                          f'for {lpath}: {cleanup_exc}')
                        if attempt >= max_attempts:
                            break
                        if retry_delay > 0:
                            time.sleep(retry_delay)
                    except (ws_client.WebSocketError, OSError) as exc:
                        last_error = exc
                        self._log(f'[CrossPoint] upload failed for {filename} '
                                  f'attempt {attempt}/{max_attempts}: {exc}')
                        if attempt >= max_attempts:
                            break
                        if retry_delay > 0:
                            time.sleep(retry_delay)

                if last_error is not None:
                    # A duplicate rejection (the pre-overwrite delete didn't
                    # take effect, or a race left the file present) should not
                    # abort the batch: record the file so it is still marked
                    # on-device and move on to the next book.
                    if 'exist' in str(last_error).lower():
                        self._log(f'[CrossPoint] {filename} already on device; '
                                  f'recording without re-upload')
                        paths.append((lpath, existing_size if existing_size is not None
                                      else os.path.getsize(send_path)))
                    else:
                        raise ControlError(desc=f'Upload failed for {filename} after '
                                          f'{max_attempts} attempt(s): {last_error}')
                else:
                    paths.append((lpath, os.path.getsize(send_path)))
                if book_cooldown > 0 and i + 1 < total:
                    time.sleep(book_cooldown)
            finally:
                if opt_temp is not None:
                    try:
                        os.remove(opt_temp)
                    except OSError:
                        pass

        self.report_progress(1.0, 'Transferring books to device...')

        if summary_ui is not None:
            try:
                summary_ui.finish({
                    'profile': opt_profile['label'] if opt_profile else '?',
                    'books': summaries,
                })
            except Exception as exc:
                self._log(f'[CrossPoint] could not finalize optimizer dialog: {exc}')

        # Post-upload verification: check that sent files actually exist on device.
        # On some firmware versions a mid-transfer connection abort can corrupt the
        # entire file index, causing ALL books (not just the one being uploaded)
        # to disappear from the device.
        if paths:
            self._verify_upload(paths)

        return paths

    def _verify_upload(self, expected_paths):
        """Check that uploaded files are present on the device after transfer."""
        try:
            device_files = set()
            # Recursively list all files on the device (not just root).
            for lpath, _ in self._list_files_recursive('/'):
                norm = self._normalize_device_path(lpath)
                device_files.add(norm)
            missing = []
            for lpath, size in expected_paths:
                norm = self._normalize_device_path(lpath)
                if norm not in device_files:
                    missing.append(norm)
            if missing:
                self._log(f'[CrossPoint] WARNING: {len(missing)} file(s) missing after upload: {missing}')
                self._log('[CrossPoint] The device firmware may have lost its file index due to a connection error.')
                self._log('[CrossPoint] Try re-uploading the books, or check the device storage manually.')
            else:
                self._log(f'[CrossPoint] verified: all {len(expected_paths)} file(s) present on device')
        except Exception as exc:
            self._log(f'[CrossPoint] post-upload verification failed: {exc}')

    def _optimize_book(self, filepath, profile, step_cb=None):
        """Optimize an EPUB to a temp file. Returns (temp_path_or_None, summary_or_None).

        ``step_cb(tag, message)`` (optional) streams each step to the live dialog.
        On any failure the original file is used (temp_path is None) so a transfer
        is never blocked by optimization.
        """
        from calibre.ptempfile import PersistentTemporaryFile
        from .optimizer import optimize_epub, Options

        opts = Options(
            quality=PREFS['optimize_quality'],
            grayscale=PREFS['optimize_grayscale'],
            auto_crop=PREFS['optimize_auto_crop'],
            split_text=PREFS['optimize_split'],
        )

        def _step(tag, message):
            # In non-debug mode, log only summary-level events (skip per-image details).
            if PREFS['debug'] or tag in ('INFO', 'DONE', 'IMG-ERR'):
                self._log(f'[CrossPoint][opt] {tag}: {message}')
            if step_cb is not None:
                try:
                    step_cb(tag, message)
                except Exception:
                    pass

        out_path = None
        try:
            tf = PersistentTemporaryFile(suffix='.epub')
            out_path = tf.name
            tf.close()
            summary = optimize_epub(filepath, out_path, profile, opts, log_fn=_step)
            return out_path, summary
        except Exception as exc:
            self._log(f'[CrossPoint] optimization failed for {os.path.basename(filepath)}: '
                      f'{exc} (sending original)')
            if out_path:
                try:
                    os.remove(out_path)
                except OSError:
                    pass
            return None, None

    def add_books_to_metadata(self, locations, metadata, booklists):
        from . import metadata_cache as mc
        self._log(f'[CrossPoint] add_books_to_metadata: {len(locations)} locations, '
                  f'{len(booklists)} booklists')
        device_id = self._device_id()
        cache_entries = []
        metadata = iter(metadata)
        for location in locations:
            info = next(metadata)
            lpath = location[0]
            length = location[1]
            book = Book('', lpath, size=length, other=info)
            # Carry the library uuid so Calibre marks the book on-device
            # immediately (matching books(), which sets it explicitly).
            if getattr(info, 'uuid', None):
                book.uuid = info.uuid
            if booklists:
                booklists[0].add_book(book, replace_metadata=True)
                self._log(f'[CrossPoint] added to booklist: {lpath}')
            else:
                self._log(f'[CrossPoint] WARNING: booklists empty, could not add {lpath}')
            # Remember this book's identity so it is recognized (and marked
            # on-device) on the next connect without re-reading the EPUB.
            cache_entries.append((self._normalize_device_path(lpath),
                                  mc.entry_from_metadata(length, info)))
        mc.put_many(device_id, cache_entries)


    @staticmethod
    def _normalize_device_path(p):
        """Normalize a path to the device's forward-slash, leading-slash form.

        Calibre stores device book paths using the local os.sep, so on Windows a
        freshly-sent book's path arrives here with backslashes (e.g.
        ``/\\Author\\Title.epub``). The device only knows forward-slash paths, so
        convert separators, collapse any resulting ``//``, and ensure a leading
        slash before talking to it.

        Path traversal components (``..``) are stripped to prevent escaping the
        intended upload directory.
        """
        if not p:
            return ''
        p = p.replace('\\', '/')
        while '//' in p:
            p = p.replace('//', '/')
        # Strip path traversal components.
        parts = [s for s in p.split('/') if s and s != '..']
        p = '/'.join(parts)
        if not p.startswith('/'):
            p = '/' + p
        return p

    def delete_books(self, paths, end_session=True):
        from . import metadata_cache as mc
        norm_paths = [self._normalize_device_path(p) for p in paths]
        self._log(f'[CrossPoint] deleting {len(norm_paths)} books')
        try:
            status = self._delete_paths_on_device(norm_paths)
            self._log(f'[CrossPoint] batch delete OK: {status}')
        except urllib.error.HTTPError as exc:
            # Server answered with an error status — report it, no point retrying.
            err_body = exc.read().decode('utf-8', 'ignore') if exc.fp else ''
            self._log(f'[CrossPoint] delete error {exc.code}: {err_body}')
            raise ControlError(desc=f'Delete failed: {exc.code} {err_body}')
        except (urllib.error.URLError, OSError) as exc:
            # Device dropped connection — delete in small batches with delay.
            # (HTTPError is a URLError subclass, so it must be caught above.)
            self._log(f'[CrossPoint] batch delete failed ({exc}), trying in batches of 5')
            batch_size = 5
            for i in range(0, len(norm_paths), batch_size):
                batch = norm_paths[i:i + batch_size]
                try:
                    self._delete_paths_on_device(batch)
                    self._log(f'[CrossPoint] deleted batch {i // batch_size + 1}: {len(batch)} book(s)')
                except Exception as del_exc:
                    self._log(f'[CrossPoint] WARNING: batch delete failed ({del_exc}), trying one-by-one')
                    for p in batch:
                        try:
                            self._delete_paths_on_device([p])
                        except Exception as e:
                            self._log(f'[CrossPoint] WARNING: failed to delete {p}: {e}')
                        time.sleep(0.1)
                if i + batch_size < len(norm_paths):
                    time.sleep(0.2)
        except Exception as exc:
            raise ControlError(desc=f'Delete failed: {exc}')
        self._prune_empty_dirs(norm_paths)
        # Remove deleted books from metadata cache immediately.
        mc.remove_many(self._device_id(), norm_paths)

    def _prune_empty_dirs(self, deleted_paths):
        """Best-effort removal of directories left empty after a delete.

        Template uploads create per-author/per-series folders; without this,
        deleting the books strands empty folders that later confuse users and
        clutter the device. Walks every ancestor of each deleted book, deepest
        first, and deletes those whose listing comes back empty. The root is
        never removed. Failures are logged and
        ignored — the books themselves are already gone.
        """
        # Uploads are root-only now, so any folder left above a deleted
        # book is a leftover from earlier folder-based uploads; prune it if
        # it has become empty. The root itself is never removed.
        base = '/'

        candidates = set()
        for p in deleted_paths:
            d = p.rsplit('/', 1)[0]
            while d and d != '/' and d != base:
                candidates.add(d)
                d = d.rsplit('/', 1)[0]

        for d in sorted(candidates, key=lambda x: x.count('/'), reverse=True):
            try:
                entries = self._http_get_json('/api/files', params={'path': d})
            except Exception as exc:
                self._log(f'[CrossPoint] prune: listing {d} failed, skipping: {exc}')
                continue
            if entries:
                continue
            try:
                self._delete_paths_on_device([d])
                self._log(f'[CrossPoint] pruned empty folder: {d}')
            except Exception as exc:
                self._log(f'[CrossPoint] prune: could not delete {d}: {exc}')

    def remove_books_from_metadata(self, paths, booklists):
        from . import metadata_cache as mc
        norm = self._normalize_device_path
        deleted = set(norm(p) for p in paths)
        self._log(f'[CrossPoint] deleted paths: {sorted(deleted)}')

        removed = 0
        for bl in booklists:
            for book in tuple(bl):
                bpath = norm(getattr(book, 'path', ''))
                blpath = norm(getattr(book, 'lpath', ''))
                if bpath in deleted or blpath in deleted:
                    bl.remove_book(book)
                    removed += 1
        mc.remove_many(self._device_id(), deleted)
        self._log(f'[CrossPoint] removed {removed} items from device list')

        # Force Calibre to refresh the device book list after deletion.
        try:
            from calibre.gui2.ui import get_gui
            gui = get_gui()
            if gui is not None:
                # Refresh the device book list so the on-device markers update.
                gui.iactions['connect_to_device'].refresh_booklist()
        except Exception as exc:
            self._log(f'[CrossPoint] could not refresh booklist: {exc}')

    def get_file(self, path, outfile, end_session=True, this_book=None, total_books=None):
        # Normalize path to ensure forward slashes and consistent formatting
        normalized_path = self._normalize_device_path(path)
        self._log(f'[CrossPoint] downloading file: {normalized_path}')
        
        base_url = self._http_base() + '/download'
        
        # We use quote with safe='/' to ensure that slashes are NOT encoded as %2F.
        # Many embedded web servers fail to decode %2F back to / in the query string.
        encoded_path = urllib.parse.quote(normalized_path, safe='/')
        full_url = f"{base_url}?path={encoded_path}"
        
        self._log(f'[CrossPoint] request URL: {full_url}')
        
        try:
            with urllib.request.urlopen(full_url, timeout=60) as resp:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    outfile.write(chunk)
        except Exception as exc:
            self._log(f'[CrossPoint] download error for {normalized_path}: {exc}')
            raise ControlError(desc=f'Failed to download {normalized_path}: {exc}')

    def _download_temp(self, path):
        from calibre.ptempfile import PersistentTemporaryFile
        tf = PersistentTemporaryFile(suffix='.epub')
        self.get_file(path, tf)
        tf.flush()
        tf.seek(0)
        return tf

    def prepare_addable_books(self, paths):
        """Download device books to local temp files for the Adder.

        Calibre's "Add books to library" flow scans the paths returned here
        with os.access() and reads metadata from the files, so device paths
        cannot be returned as-is. Each path is downloaded to a temp file with
        the same extension; on failure the position in the returned list is a
        triple (original_path, exception, traceback).
        """
        import traceback
        from calibre.ptempfile import PersistentTemporaryFile

        result = []
        for path in paths:
            lpath = self._normalize_device_path(path)
            ext = os.path.splitext(lpath)[1]
            try:
                with PersistentTemporaryFile(suffix=ext) as tf:
                    self.get_file(lpath, tf)
                    name = tf.name
                result.append(name)
            except Exception as exc:
                self._log(f'[CrossPoint] could not prepare {lpath} for add: {exc}')
                result.append((path, exc, traceback.format_exc()))
        return result

    @staticmethod
    def _norm_title(text):
        return ' '.join((text or '').lower().split())

    def _build_library_index(self):
        """Index the current library as normalized-title -> [book_id].

        Lets ``books()`` match a device file to a library book by name without
        downloading anything. Returns ``(api, index)`` or None if the library
        isn't available (e.g. no GUI).
        """
        try:
            from calibre.gui2.ui import get_gui
            gui = get_gui()
            if gui is None:
                return None
            api = gui.current_db.new_api
            book_ids = api.all_book_ids()
            titles = api.all_field_for('title', book_ids)
            index = {}
            for bid, title in titles.items():
                key = self._norm_title(title)
                if key:
                    index.setdefault(key, []).append(bid)
            return (api, index)
        except Exception as exc:
            self._log(f'[CrossPoint] library index unavailable: {exc}')
            return None

    def _match_from_library(self, library, lpath):
        """Find the library book matching a device file name. Returns Metadata|None.

        Matches the filename stem (and, for ``Title - Author`` style names, the
        part before the last `` - ``) against library titles. When several books
        share a title, an author appearing in the device path disambiguates;
        if still ambiguous, returns None rather than risk a wrong mark.
        """
        api, index = library
        stem = os.path.splitext(os.path.basename(lpath))[0]
        candidates = list(index.get(self._norm_title(stem), ()))
        if not candidates and ' - ' in stem:
            # Format is "Author - Title": try the part after the last " - "
            candidates = list(index.get(self._norm_title(stem.rsplit(' - ', 1)[1]), ()))
            # Fallback: try the part before (in case it is "Title - Author")
            if not candidates:
                candidates = list(index.get(self._norm_title(stem.rsplit(' - ', 1)[0]), ()))
        if not candidates:
            return None
        if len(candidates) > 1:
            path_norm = self._norm_title(lpath)

            def author_in_path(bid):
                for a in (api.field_for('authors', bid) or ()):
                    # Match every word of the author name, order-independent, so
                    # "Emily Dickinson" matches an author-sort path "Dickinson, Emily".
                    tokens = self._norm_title(a).split()
                    if tokens and all(t in path_norm for t in tokens):
                        return True
                return False

            narrowed = [bid for bid in candidates if author_in_path(bid)]
            if len(narrowed) != 1:
                return None  # ambiguous — don't guess
            candidates = narrowed
        bid = candidates[0]
        mi = Metadata(api.field_for('title', bid) or stem,
                      list(api.field_for('authors', bid) or []))
        uuid = api.field_for('uuid', bid)
        if uuid:
            mi.uuid = uuid
        return mi

    def _fetch_epub_identity(self, lpath):
        """Read a remote EPUB's identity (title/authors/uuid) as a Metadata.

        Downloads the whole file then reads its metadata. A partial/early-abort
        read is not possible against the device: its HTTP server streams whole
        files synchronously on a single thread and does not support Range
        requests, so closing the connection early stalls the next request. The
        result is cached by the caller, so this is a one-time cost per file.
        """
        try:
            from calibre.customize.ui import quick_metadata
            from calibre.ebooks.metadata.meta import get_metadata
            with self._download_temp(lpath) as tf:
                with quick_metadata:
                    return get_metadata(tf, stream_type='epub', force_read_metadata=True)
        except Exception as exc:
            self._log(f'[CrossPoint] metadata read failed for {lpath}: {exc}')
            return None


    def eject(self):
        self.is_connected = False

    def is_dynamically_controllable(self):
        return 'crosspoint'

    def start_plugin(self):
        return None

    def stop_plugin(self):
        self.is_connected = False
