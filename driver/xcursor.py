"""Hide gamescope's own mouse cursor while glARsses draws one on the virtual screen.

gamescope draws the cursor at its normal full-screen position, which doesn't line up with the
moved/scaled virtual screen. gamescope skips drawing it when the current X cursor image is
fully transparent, so this module gives the window under the pointer a transparent cursor
(named "glarsses-hidden") and reports whether the app itself wants a visible cursor, so the
effect only draws its arrow when there should be one.

Everything is undone by restore(); the touched windows are also saved to a file so a later
start can repair them if the driver was killed.
"""
import ctypes, ctypes.util, json, os, threading, time

HIDDEN_NAME = b"glarsses-hidden"
HIDE_AFTER_IDLE = 3.0   # seconds without mouse movement before the cursor is hidden (gamescope-like)


class _XFixesCursorImage(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short),
                ("width", ctypes.c_ushort), ("height", ctypes.c_ushort),
                ("xhot", ctypes.c_ushort), ("yhot", ctypes.c_ushort),
                ("cursor_serial", ctypes.c_ulong), ("pixels", ctypes.POINTER(ctypes.c_ulong)),
                ("atom", ctypes.c_ulong), ("name", ctypes.c_char_p)]


class _XColor(ctypes.Structure):
    _fields_ = [("pixel", ctypes.c_ulong), ("red", ctypes.c_ushort), ("green", ctypes.c_ushort),
                ("blue", ctypes.c_ushort), ("flags", ctypes.c_char), ("pad", ctypes.c_char)]


_X = _XF = None
_ERROR_HANDLER = None


def _libs():
    global _X, _XF, _ERROR_HANDLER
    if _X:
        return _X, _XF
    X = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11") or "libX11.so.6")
    XF = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Xfixes") or "libXfixes.so.3")
    vp, ul, ui, i = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint, ctypes.c_int
    X.XOpenDisplay.restype = vp; X.XOpenDisplay.argtypes = [ctypes.c_char_p]
    X.XCloseDisplay.argtypes = [vp]
    X.XDefaultRootWindow.restype = ul; X.XDefaultRootWindow.argtypes = [vp]
    X.XQueryPointer.restype = i
    X.XQueryPointer.argtypes = [vp, ul, ctypes.POINTER(ul), ctypes.POINTER(ul), ctypes.POINTER(i),
                                ctypes.POINTER(i), ctypes.POINTER(i), ctypes.POINTER(i), ctypes.POINTER(ui)]
    X.XCreatePixmap.restype = ul; X.XCreatePixmap.argtypes = [vp, ul, ui, ui, ui]
    X.XCreatePixmapCursor.restype = ul
    X.XCreatePixmapCursor.argtypes = [vp, ul, ul, ctypes.POINTER(_XColor), ctypes.POINTER(_XColor), ui, ui]
    X.XFreePixmap.argtypes = [vp, ul]
    X.XDefineCursor.argtypes = [vp, ul, ul]
    X.XUndefineCursor.argtypes = [vp, ul]
    X.XFlush.argtypes = [vp]
    X.XSync.argtypes = [vp, i]
    X.XFree.argtypes = [vp]
    XF.XFixesGetCursorImage.restype = ctypes.POINTER(_XFixesCursorImage)
    XF.XFixesGetCursorImage.argtypes = [vp]
    XF.XFixesSetCursorName.argtypes = [vp, ul, ctypes.c_char_p]
    # Xlib's default error handler exits the process (e.g. a window closed while we touch it)
    HANDLER = ctypes.CFUNCTYPE(i, vp, vp)
    _ERROR_HANDLER = HANDLER(lambda d, e: 0)
    X.XSetErrorHandler.argtypes = [HANDLER]
    X.XSetErrorHandler(_ERROR_HANDLER)
    _X, _XF = X, XF
    return X, XF


class _Display:
    def __init__(self, name, xauthority):
        X, XF = _libs()
        if xauthority:
            os.environ["XAUTHORITY"] = xauthority
        self.name = name
        self.dpy = X.XOpenDisplay(name.encode())
        if not self.dpy:
            raise OSError(f"cannot open X display {name}")
        self.root = X.XDefaultRootWindow(self.dpy)
        pix = X.XCreatePixmap(self.dpy, self.root, 1, 1, 1)
        black = _XColor()
        self.hidden = X.XCreatePixmapCursor(self.dpy, pix, pix, ctypes.byref(black), ctypes.byref(black), 0, 0)
        X.XFreePixmap(self.dpy, pix)
        XF.XFixesSetCursorName(self.dpy, self.hidden, HIDDEN_NAME)
        self.touched = set()
        self.last_pos = None

    def pointer(self):
        """(x, y, deepest window under the pointer) or None if the pointer is on another screen."""
        X, _ = _libs()
        r, c = ctypes.c_ulong(), ctypes.c_ulong()
        rx, ry, wx, wy, m = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_uint()
        if not X.XQueryPointer(self.dpy, self.root, r, c, rx, ry, wx, wy, m):
            return None
        win = self.root
        for _ in range(16):
            if not c.value:
                break
            win = c.value
            if not X.XQueryPointer(self.dpy, win, r, c, rx, ry, wx, wy, m):
                break
        return rx.value, ry.value, win

    def cursor_state(self):
        """'ours' (our hidden cursor is showing), 'visible' (the app shows a cursor) or 'hidden'."""
        X, XF = _libs()
        img = XF.XFixesGetCursorImage(self.dpy)
        if not img:
            return "visible"
        try:
            im = img.contents
            if im.name and im.name == HIDDEN_NAME:
                return "ours"
            n = im.width * im.height
            for k in range(n):
                if im.pixels[k] & 0xFF000000:
                    return "visible"
            return "hidden"
        finally:
            X.XFree(img)

    def hide_on(self, win):
        X, _ = _libs()
        X.XDefineCursor(self.dpy, win, self.hidden)
        self.touched.add(win)
        X.XFlush(self.dpy)

    def restore(self):
        X, _ = _libs()
        for win in self.touched:
            X.XUndefineCursor(self.dpy, win)
        self.touched.clear()
        X.XSync(self.dpy, 0)

    def close(self):
        X, _ = _libs()
        try:
            self.restore()
        finally:
            X.XCloseDisplay(self.dpy)


class VirtualCursor(threading.Thread):
    """Background poller (30 Hz). Attributes read by the driver:
       visible - draw our cursor now; moving - pointer moved in the last ~0.1 s."""

    def __init__(self, xenvs, state_file):
        super().__init__(daemon=True)
        self.xenvs = xenvs
        self.state_file = state_file
        self.visible = False
        self.moving = False
        self.enabled = True
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.displays = []
        self.app_visible = True
        self.last_move = 0.0

    def run(self):
        for env in self.xenvs:
            try:
                self.displays.append(_Display(env["DISPLAY"], env.get("XAUTHORITY", "")))
            except OSError:
                pass
        self._repair_from_file()
        while not self._stop.wait(1 / 30):
            with self._lock:
                self._poll()
        with self._lock:
            for d in self.displays:
                d.close()
            self.displays = []
            self._save()

    def _poll(self):
        now = time.monotonic()
        moved = False
        for d in self.displays:
            p = d.pointer()
            if p is None:
                continue
            x, y, win = p
            if d.last_pos is not None and (x, y) != d.last_pos:
                moved = True
            d.last_pos = (x, y)
            state = d.cursor_state()
            if state == "visible":
                self.app_visible = True
                if self.enabled:
                    d.hide_on(win)
                    self._save()
            elif state == "hidden":
                self.app_visible = False
        if moved:
            self.last_move = now
        self.moving = now - self.last_move < 0.15
        self.visible = self.enabled and self.app_visible and now - self.last_move < HIDE_AFTER_IDLE

    def set_enabled(self, on):
        with self._lock:
            self.enabled = on
            if not on:
                for d in self.displays:
                    d.restore()
                self._save()

    def stop(self):
        self._stop.set()
        self.join(timeout=2)

    # crash safety: remember touched windows so the next start can give their cursors back
    def _save(self):
        try:
            data = {d.name: sorted(d.touched) for d in self.displays if d.touched}
            with open(self.state_file, "w") as f:
                json.dump(data, f)
        except OSError:
            pass

    def _repair_from_file(self):
        try:
            data = json.load(open(self.state_file))
        except (OSError, ValueError):
            return
        X, _ = _libs()
        for d in self.displays:
            for win in data.get(d.name, []):
                X.XUndefineCursor(d.dpy, int(win))
            X.XSync(d.dpy, 0)
