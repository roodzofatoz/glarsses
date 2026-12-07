#!/usr/bin/env python3
"""glARsses cursor helper (runs as its own process, started by the driver).

gamescope draws the mouse cursor at its normal full-screen position, which doesn't line up
with the moved/scaled virtual screen, so the glARsses effect draws its own arrow where clicks
land and this helper hides gamescope's cursor. gamescope skips drawing it when the current X
cursor image is fully transparent, so the helper gives the windows under the pointer (from the
top-level window down to the deepest child) a transparent cursor named "glarsses-hidden".

Games - Wine/Proton ones in particular - may set their cursor again at any time, so the helper
listens for X "cursor changed" notifications and re-hides immediately.

Runs in a separate process because Xlib ends the whole process when an X server goes away
(e.g. leaving Gaming Mode); that must never take the driver down.

Protocol: argv[1] = JSON list of {"DISPLAY","XAUTHORITY"}, argv[2] = repair file.
stdin lines: "on" / "off" (hide or give the cursor back), "quit" or EOF.
stdout lines: "<visible 0/1> <moving 0/1>" whenever either changes.
stderr: log lines (they end up in the driver's journal).
"""
import base64, ctypes, ctypes.util, json, math, os, select, signal, sys, time

HIDDEN_NAME = b"glarsses-hidden"
HIDE_AFTER_IDLE = 3.0      # s without mouse movement before the arrow is hidden (like gamescope)
CURSOR_NOTIFY_MASK = 1     # XFixesDisplayCursorNotifyMask


def log(msg):
    print(time.strftime("%H:%M:%S"), "cursor:", msg, file=sys.stderr, flush=True)


class XFixesCursorImage(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short),
                ("width", ctypes.c_ushort), ("height", ctypes.c_ushort),
                ("xhot", ctypes.c_ushort), ("yhot", ctypes.c_ushort),
                ("cursor_serial", ctypes.c_ulong), ("pixels", ctypes.POINTER(ctypes.c_ulong)),
                ("atom", ctypes.c_ulong), ("name", ctypes.c_char_p)]


class XColor(ctypes.Structure):
    _fields_ = [("pixel", ctypes.c_ulong), ("red", ctypes.c_ushort), ("green", ctypes.c_ushort),
                ("blue", ctypes.c_ushort), ("flags", ctypes.c_char), ("pad", ctypes.c_char)]


X = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11") or "libX11.so.6")
XF = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Xfixes") or "libXfixes.so.3")
vp, ul, ui, i_ = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint, ctypes.c_int
X.XOpenDisplay.restype = vp; X.XOpenDisplay.argtypes = [ctypes.c_char_p]
X.XCloseDisplay.argtypes = [vp]
X.XDefaultRootWindow.restype = ul; X.XDefaultRootWindow.argtypes = [vp]
X.XConnectionNumber.argtypes = [vp]
X.XPending.argtypes = [vp]
X.XNextEvent.argtypes = [vp, vp]
X.XQueryPointer.restype = i_
X.XQueryPointer.argtypes = [vp, ul, ctypes.POINTER(ul), ctypes.POINTER(ul), ctypes.POINTER(i_),
                            ctypes.POINTER(i_), ctypes.POINTER(i_), ctypes.POINTER(i_), ctypes.POINTER(ui)]
X.XCreatePixmap.restype = ul; X.XCreatePixmap.argtypes = [vp, ul, ui, ui, ui]
X.XCreatePixmapCursor.restype = ul
X.XCreatePixmapCursor.argtypes = [vp, ul, ul, ctypes.POINTER(XColor), ctypes.POINTER(XColor), ui, ui]
X.XFreePixmap.argtypes = [vp, ul]
X.XDefineCursor.argtypes = [vp, ul, ul]
X.XUndefineCursor.argtypes = [vp, ul]
X.XFlush.argtypes = [vp]
X.XSync.argtypes = [vp, i_]
X.XFree.argtypes = [vp]
X.XQueryTree.restype = i_
X.XQueryTree.argtypes = [vp, ul, ctypes.POINTER(ul), ctypes.POINTER(ul),
                         ctypes.POINTER(ctypes.POINTER(ul)), ctypes.POINTER(ui)]
XF.XFixesGetCursorImage.restype = ctypes.POINTER(XFixesCursorImage)
XF.XFixesGetCursorImage.argtypes = [vp]
XF.XFixesSetCursorName.argtypes = [vp, ul, ctypes.c_char_p]
XF.XFixesSelectCursorInput.argtypes = [vp, ul, ctypes.c_ulong]
# ignore protocol errors (e.g. a window closed while we touch it); the default handler exits
_HANDLER = ctypes.CFUNCTYPE(i_, vp, vp)
_on_error = _HANDLER(lambda d, e: 0)
X.XSetErrorHandler.argtypes = [_HANDLER]
X.XSetErrorHandler(_on_error)


class Display:
    def __init__(self, name, xauthority):
        if xauthority:
            os.environ["XAUTHORITY"] = xauthority
        self.name = name
        self.dpy = X.XOpenDisplay(name.encode())
        if not self.dpy:
            raise OSError(f"cannot open X display {name}")
        self.root = X.XDefaultRootWindow(self.dpy)
        pix = X.XCreatePixmap(self.dpy, self.root, 1, 1, 1)
        black = XColor()
        self.hidden = X.XCreatePixmapCursor(self.dpy, pix, pix, ctypes.byref(black), ctypes.byref(black), 0, 0)
        X.XFreePixmap(self.dpy, pix)
        XF.XFixesSetCursorName(self.dpy, self.hidden, HIDDEN_NAME)
        XF.XFixesSelectCursorInput(self.dpy, self.root, CURSOR_NOTIFY_MASK)
        X.XFlush(self.dpy)
        self.fd = X.XConnectionNumber(self.dpy)
        self.touched = set()
        self.last_pos = None
        self.rehides = 0
        self.stubborn = 0          # polls where hiding the windows under the pointer had no effect
        self.hide_everywhere = False
        self.visible_since = None    # when the app's cursor started showing despite hiding
        self.next_sweep = 0.0
        self.seen = {"visible": 0, "ours": 0, "hidden": 0, "offscreen": 0}
        self.events = 0
        self.chain = []
        self.event = ctypes.create_string_buffer(256)

    def drain_events(self):
        n = 0
        while X.XPending(self.dpy):
            X.XNextEvent(self.dpy, self.event)
            n += 1
        return n

    def pointer(self):
        """(x, y, [windows from the top-level under the pointer down to the deepest]) or None."""
        r, c = ctypes.c_ulong(), ctypes.c_ulong()
        rx, ry, wx, wy, m = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_uint()
        if not X.XQueryPointer(self.dpy, self.root, r, c, rx, ry, wx, wy, m):
            return None
        chain = []
        for _ in range(16):
            if not c.value:
                break
            chain.append(c.value)
            if not X.XQueryPointer(self.dpy, c.value, r, c, rx, ry, wx, wy, m):
                break
        return rx.value, ry.value, chain

    def cursor_state(self):
        """('ours' | 'visible' | 'hidden', picture). 'ours' = our transparent cursor shows,
        'visible' = the app shows a cursor (picture = (serial, w, h, xhot, yhot, pixels) with
        premultiplied ARGB pixels), 'hidden' = the app's cursor is fully transparent."""
        img = XF.XFixesGetCursorImage(self.dpy)
        if not img:
            return "visible", None
        try:
            im = img.contents
            if im.name and im.name == HIDDEN_NAME:
                return "ours", None
            n = im.width * im.height
            for k in range(n):
                if im.pixels[k] & 0xFF000000:
                    pixels = [im.pixels[j] & 0xFFFFFFFF for j in range(n)]
                    return "visible", (im.cursor_serial, im.width, im.height, im.xhot, im.yhot, pixels)
            return "hidden", None
        finally:
            X.XFree(img)

    def hide_on(self, windows):
        for w in windows:
            X.XDefineCursor(self.dpy, w, self.hidden)
            self.touched.add(w)
        X.XFlush(self.dpy)

    def all_windows(self):
        """Every window of this X display (walks the window tree from the root)."""
        out, stack = [], [self.root]
        while stack and len(out) < 5000:
            w = stack.pop()
            r, p = ctypes.c_ulong(), ctypes.c_ulong()
            kids, n = ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
            if not X.XQueryTree(self.dpy, w, r, p, ctypes.byref(kids), ctypes.byref(n)):
                continue
            for k in range(n.value):
                out.append(kids[k])
                stack.append(kids[k])
            if kids:
                X.XFree(kids)
        return out

    def restore(self):
        for w in self.touched:
            X.XUndefineCursor(self.dpy, w)
        self.touched.clear()
        X.XSync(self.dpy, 0)


PICTURE = 32  # the effect holds up to 32x32 pixels


def encode_picture(w, h, xhot, yhot, pixels):
    """'img <w> <h> <xhot> <yhot> <pixel size> <base64 RGBA8, 32x32 grid>' for the driver.
    Cursors larger than 32 px are box-filtered down by a whole factor (pixel size)."""
    f = max(1, math.ceil(max(w, h) / PICTURE))
    nw, nh = math.ceil(w / f), math.ceil(h / f)
    out = bytearray(PICTURE * PICTURE * 4)
    for y in range(nh):
        for x in range(nw):
            a = r = g = b = cnt = 0
            for yy in range(y * f, min(h, (y + 1) * f)):
                row = yy * w
                for xx in range(x * f, min(w, (x + 1) * f)):
                    v = pixels[row + xx]
                    a += v >> 24; r += (v >> 16) & 255; g += (v >> 8) & 255; b += v & 255; cnt += 1
            o = (y * PICTURE + x) * 4
            out[o:o + 4] = bytes((r // cnt, g // cnt, b // cnt, a // cnt))   # premultiplied RGBA
    return (f"img {nw} {nh} {xhot / f:.3f} {yhot / f:.3f} {f} "
            + base64.b64encode(bytes(out)).decode())


class Helper:
    def __init__(self, envs, repair_file):
        self.repair_file = repair_file
        self.displays = []
        for e in envs:
            try:
                self.displays.append(Display(e["DISPLAY"], e.get("XAUTHORITY", "")))
            except OSError as err:
                log(str(err))
        self.enabled = True
        self.app_visible = True
        self.hidden_since = None
        self.picture_serial = None
        self.last_move = 0.0
        self.sent = None
        self.next_report = time.monotonic() + 10
        self.repair()
        log("hiding gamescope's cursor on " + ", ".join(d.name for d in self.displays))

    # remember touched windows so a later start can give their cursors back after a crash
    def save(self):
        try:
            with open(self.repair_file, "w") as f:
                json.dump({d.name: sorted(d.touched) for d in self.displays if d.touched}, f)
        except OSError:
            pass

    def repair(self):
        try:
            data = json.load(open(self.repair_file))
        except (OSError, ValueError):
            return
        for d in self.displays:
            for w in data.get(d.name, []):
                X.XUndefineCursor(d.dpy, int(w))
            X.XSync(d.dpy, 0)

    def step(self):
        now = time.monotonic()
        moved = False
        for d in self.displays:
            d.events += d.drain_events()
            p = d.pointer()
            if p is None:
                d.seen["offscreen"] += 1
                continue
            x, y, chain = p
            d.chain = chain
            if d.last_pos is not None and (x, y) != d.last_pos:
                moved = True
            d.last_pos = (x, y)
            state, picture = d.cursor_state()
            d.seen[state] += 1
            if picture is not None and picture[0] != self.picture_serial:
                self.picture_serial = picture[0]
                print(encode_picture(*picture[1:]), flush=True)
            if state == "visible":
                self.app_visible = True
                if self.enabled and chain:
                    if set(chain) <= d.touched:
                        d.rehides += 1      # the app put its cursor back on a window we hid
                        d.stubborn += 1
                    d.hide_on(chain)
                    if d.visible_since is None:
                        d.visible_since = now
                    stuck = d.stubborn >= 5 or now - d.visible_since > 0.7
                    if stuck and not d.hide_everywhere:
                        # still visible although the windows under the pointer show our
                        # cursor: another window decides it, e.g. Wine/Proton grabs the
                        # pointer with its own (invisible) window. Hide on every window.
                        d.hide_everywhere = True
                        log(f"{d.name}: the cursor is controlled by a window that isn't under "
                            f"the pointer (probably a pointer grab); hiding it on all windows")
                    if d.hide_everywhere:
                        # the game's cursor is back (it changed it on its grab window): sweep
                        # immediately. This runs as soon as X reports the change, so the real
                        # cursor shows for at most a moment.
                        d.hide_on(d.all_windows())
                    self.save()
            elif state == "ours":
                d.stubborn = 0
            if state != "visible":
                d.visible_since = None
            elif state == "hidden":
                # only believe the app really hid its cursor if it stays hidden for a moment
                # (brief transparent in-between states would make our arrow flicker)
                if self.hidden_since is None:
                    self.hidden_since = now
                elif now - self.hidden_since > 0.3:
                    self.app_visible = False
            if state != "hidden":
                self.hidden_since = None
        if moved:
            self.last_move = now
        state = (int(self.enabled and self.app_visible and now - self.last_move < HIDE_AFTER_IDLE),
                 int(now - self.last_move < 0.15))
        if state != self.sent:
            print(state[0], state[1], flush=True)
            self.sent = state
        if now >= self.next_report:
            self.next_report = now + 10
            for d in self.displays:
                # diagnostics: how often each cursor state was seen in the last 10 s
                if d.seen["visible"] or d.rehides:
                    log(f"{d.name}: states {d.seen}, cursor-change events {d.events}, "
                        f"re-hidden {d.rehides}x, windows under pointer {[hex(w) for w in d.chain]}")
                d.rehides = d.events = 0
                d.seen = dict.fromkeys(d.seen, 0)

    def set_enabled(self, on):
        self.enabled = on
        if not on:
            for d in self.displays:
                d.restore()
            self.save()

    def run(self):
        fds = [d.fd for d in self.displays] + [sys.stdin.fileno()]
        while True:
            r, _, _ = select.select(fds, [], [], 1 / 30)
            if sys.stdin.fileno() in r:
                line = sys.stdin.readline()
                if not line or line.strip() == "quit":
                    break
                self.set_enabled(line.strip() != "off")
            self.step()

    def close(self):
        for d in self.displays:
            d.restore()
            X.XCloseDisplay(d.dpy)
        self.displays = []
        self.save()


def main():
    helper = Helper(json.loads(sys.argv[1]), sys.argv[2])
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    try:
        helper.run()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        helper.close()     # always give the real cursor back
        log("cursor given back")


if __name__ == "__main__":
    main()
