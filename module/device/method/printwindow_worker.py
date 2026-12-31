# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
"""Standalone restartable subprocess worker for Win32 PrintWindow capture.

PrintWindow(hwnd, hdc, PW_CLIENTONLY | PW_RENDERFULLCONTENT) can block
indefinitely when the target window stops pumping messages. Running it in a
dedicated child process in the same interactive session lets the parent kill
and reap a hung worker on timeout, genuinely cancelling the stuck Win32 call
while reusing healthy workers across frames.
"""
import atexit
import ctypes
import os
import queue
import struct
import subprocess
import sys
import threading
import weakref

_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
_PW_CLIENTONLY_RENDERFULLCONTENT = 3
_REQ_STRUCT = struct.Struct('<QII')   # hwnd, width, height
_RESP_STRUCT = struct.Struct('<BII')  # ok, crop_w, crop_h
_READY_BYTE = b'R'

DEFAULT_STARTUP_TIMEOUT = 3.0
DEFAULT_CAPTURE_TIMEOUT = 1.0


def _read_exact(stream, size: int):
    chunks = []
    remaining = size
    while remaining > 0:
        data = stream.read(remaining)
        if not data:
            return None
        chunks.append(data)
        remaining -= len(data)
    return b''.join(chunks)


def get_logical_client_size(hwnd: int, width: int, height: int):
    """Convert physical client-area corners to the target window's logical size.

    Must be called while the thread is in a Per-Monitor V2 DPI-aware context.
    Returns (0, 0) if the Win32 conversion fails or is unavailable.
    """
    try:
        import ctypes.wintypes as wt
        user32 = ctypes.windll.user32
        user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
        user32.ClientToScreen.restype = wt.BOOL
        user32.PhysicalToLogicalPointForPerMonitorDPI.argtypes = [
            wt.HWND, ctypes.POINTER(wt.POINT)
        ]
        user32.PhysicalToLogicalPointForPerMonitorDPI.restype = wt.BOOL

        pt0 = wt.POINT(0, 0)
        pt1 = wt.POINT(width, height)
        if not user32.ClientToScreen(hwnd, ctypes.byref(pt0)):
            return 0, 0
        if not user32.ClientToScreen(hwnd, ctypes.byref(pt1)):
            return 0, 0
        if not user32.PhysicalToLogicalPointForPerMonitorDPI(hwnd, ctypes.byref(pt0)):
            return 0, 0
        if not user32.PhysicalToLogicalPointForPerMonitorDPI(hwnd, ctypes.byref(pt1)):
            return 0, 0
        cand_w = int(pt1.x - pt0.x)
        cand_h = int(pt1.y - pt0.y)
        if cand_w <= 0 or cand_h <= 0:
            return 0, 0
        return cand_w, cand_h
    except Exception:
        return 0, 0


def should_crop_dpi_black_border(img_rgb, cand_w: int, cand_h: int, black_threshold: float = 5.0) -> bool:
    """Return True only when candidate logical size is smaller and right/bottom edges are black."""
    h, w = img_rgb.shape[:2]
    if not (0 < cand_w < w - 4 and 0 < cand_h < h - 4):
        return False
    right_strip = img_rgb[:cand_h, cand_w + 4:]
    bottom_strip = img_rgb[cand_h + 4:, :cand_w]
    if right_strip.size == 0 or bottom_strip.size == 0:
        return False
    return float(right_strip.mean()) < black_threshold and float(bottom_strip.mean()) < black_threshold


def _capture_printwindow_raw(hwnd: int, width: int, height: int):
    """Capture client area with PrintWindow inside the worker process."""
    from win32gui import GetDC, ReleaseDC, DeleteObject
    from win32ui import CreateDCFromHandle, CreateBitmap
    import ctypes.wintypes as wt

    hwnd_dc = GetDC(hwnd)
    if not hwnd_dc:
        return None, 0, 0
    try:
        mfc_dc = CreateDCFromHandle(hwnd_dc)
        save_dc = None
        save_bitmap = None
        old_bitmap = None
        try:
            save_dc = mfc_dc.CreateCompatibleDC()
            save_bitmap = CreateBitmap()
            save_bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
            old_bitmap = save_dc.SelectObject(save_bitmap)
            user32 = ctypes.windll.user32
            user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
            user32.PrintWindow.restype = wt.BOOL
            ok = bool(user32.PrintWindow(
                hwnd, save_dc.GetSafeHdc(), _PW_CLIENTONLY_RENDERFULLCONTENT
            ))
            if not ok:
                return None, 0, 0
            raw = save_bitmap.GetBitmapBits(True)
            cand_w, cand_h = get_logical_client_size(hwnd, width, height)
            return raw, cand_w, cand_h
        finally:
            if save_dc is not None and old_bitmap is not None:
                save_dc.SelectObject(old_bitmap)
            if save_bitmap is not None:
                bmp_handle = save_bitmap.GetHandle()
                if bmp_handle:
                    DeleteObject(bmp_handle)
            if save_dc is not None:
                save_dc.DeleteDC()
    finally:
        ReleaseDC(hwnd, hwnd_dc)


def _worker_main() -> None:
    user32 = ctypes.windll.user32
    try:
        user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
    except AttributeError:
        pass

    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    stdout.write(_READY_BYTE)
    stdout.flush()

    while True:
        req = _read_exact(stdin, _REQ_STRUCT.size)
        if req is None:
            break
        hwnd, width, height = _REQ_STRUCT.unpack(req)
        expected_len = width * height * 4
        if width <= 0 or height <= 0:
            stdout.write(_RESP_STRUCT.pack(0, 0, 0))
            stdout.flush()
            continue
        try:
            raw, cand_w, cand_h = _capture_printwindow_raw(hwnd, width, height)
        except Exception:
            raw, cand_w, cand_h = None, 0, 0
        if raw is None or len(raw) != expected_len:
            stdout.write(_RESP_STRUCT.pack(0, 0, 0))
            stdout.flush()
            continue
        stdout.write(_RESP_STRUCT.pack(1, cand_w, cand_h))
        stdout.write(raw)
        stdout.flush()


class PrintWindowClient:
    """Manages a reusable PrintWindow child process with hard kill-on-timeout."""

    def __init__(
        self,
        startup_timeout: float = DEFAULT_STARTUP_TIMEOUT,
        capture_timeout: float = DEFAULT_CAPTURE_TIMEOUT,
    ) -> None:
        self.startup_timeout = startup_timeout
        self.capture_timeout = capture_timeout
        self._lock = threading.Lock()
        self._proc = None
        ref = weakref.ref(self)

        def _cleanup():
            obj = ref()
            if obj is not None:
                obj.close()

        atexit.register(_cleanup)

    def _start_locked(self) -> bool:
        self._close_locked()
        creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        worker_path = os.path.abspath(__file__)
        try:
            proc = subprocess.Popen(
                [sys.executable, '-u', worker_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
                creationflags=creationflags,
            )
        except OSError:
            return False

        ready_q = queue.Queue(maxsize=1)

        def _wait_ready():
            try:
                ready_q.put(proc.stdout.read(1))
            except Exception:
                ready_q.put(b'')

        threading.Thread(target=_wait_ready, daemon=True).start()
        try:
            token = ready_q.get(timeout=self.startup_timeout)
        except queue.Empty:
            self._kill_proc(proc)
            return False
        if token != _READY_BYTE:
            self._kill_proc(proc)
            return False

        self._proc = proc
        return True

    @staticmethod
    def _kill_proc(proc) -> None:
        if proc is None:
            return
        # Kill first on Windows: closing stdout while a reader thread is blocked
        # in read() can deadlock on the file object lock until the pipe breaks.
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=1.0)
        except Exception:
            pass
        for stream in (proc.stdin, proc.stdout):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    def _close_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._kill_proc(proc)

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def capture(self, hwnd: int, width: int, height: int):
        """Capture (raw_bgra_bytes, cand_w, cand_h) or return None on failure/timeout."""
        if width <= 0 or height <= 0:
            return None
        expected_len = width * height * 4
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                if not self._start_locked():
                    return None
            proc = self._proc
            try:
                proc.stdin.write(_REQ_STRUCT.pack(hwnd, width, height))
                proc.stdin.flush()
            except Exception:
                self._close_locked()
                return None

            resp_q = queue.Queue(maxsize=1)

            def _read_resp():
                try:
                    hdr = _read_exact(proc.stdout, _RESP_STRUCT.size)
                    if hdr is None:
                        resp_q.put(None)
                        return
                    ok, cand_w, cand_h = _RESP_STRUCT.unpack(hdr)
                    if not ok:
                        resp_q.put((None, 0, 0))
                        return
                    payload = _read_exact(proc.stdout, expected_len)
                    if payload is None:
                        resp_q.put(None)
                        return
                    resp_q.put((payload, cand_w, cand_h))
                except Exception:
                    resp_q.put(None)

            threading.Thread(target=_read_resp, daemon=True).start()
            try:
                result = resp_q.get(timeout=self.capture_timeout)
            except queue.Empty:
                # Terminate and reap the stuck worker to cancel the blocking Win32 call
                self._close_locked()
                return None
            if result is None:
                self._close_locked()
                return None
            raw, cand_w, cand_h = result
            if raw is None:
                return None
            return raw, cand_w, cand_h


if __name__ == '__main__':
    _worker_main()
