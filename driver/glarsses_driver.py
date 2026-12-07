#!/usr/bin/env python3
"""glARsses glasses driver.

Reads the XREAL glasses' IMU, tracks head orientation, and drives the Glarsses.fx
effect in gamescope (Gaming Mode) so the game appears as a virtual screen that is anchored,
smoothly follows, or is head-locked.

Files:
  ~/.config/glarsses/config.json   settings (written by the Decky plugin)
  ~/.config/glarsses/control.json  one-shot commands, e.g. {"recenter": <counter>}
  $XDG_RUNTIME_DIR/glarsses-state.json   live state for the plugin
"""
import hashlib, json, math, os, re, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fusion, imu, wl_reshade  # noqa: E402

# GLARSSES_CONFIG_DIR lets tests use their own settings without touching the real ones
CONFIG_DIR = os.environ.get("GLARSSES_CONFIG_DIR") or os.path.expanduser("~/.config/glarsses")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
CONTROL_PATH = os.path.join(CONFIG_DIR, "control.json")
AXES_PATH = os.path.join(CONFIG_DIR, "axes.json")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
STATE_PATH = os.path.join(CONFIG_DIR, "state.json") if os.environ.get("GLARSSES_CONFIG_DIR") else os.path.join(RUNTIME, "glarsses-state.json")
CURSOR_STATE = os.path.join(RUNTIME, "glarsses-cursor.json")
SHADERS = os.path.expanduser("~/.local/share/gamescope/reshade/Shaders")
EFFECT = "Glarsses.fx"

DEFAULTS = {
    "mode": "anchored",          # off | anchored | follow | head_locked
    "size": 0.85,                # screen scale relative to the glasses' view
    "distance": 1.0,             # 3DoF glasses: farther = smaller (apparent size = size / distance)
    "curved": False,
    "follow_threshold_deg": 12.0,
    "follow_speed": 3.0,         # how quickly the screen catches up (1/s)
    "follow_yaw": True,
    "follow_pitch": True,
    "look_ahead_ms": 12.0,       # pose prediction to hide display latency
    "fov_diag_deg": 46.0,        # XREAL Air 2 Pro
    "output_aspect": 16 / 9,
    "debug_outline": False,
    "roll_trim_deg": 0.0,        # + rotates the screen clockwise
    "gentle_centering": True,    # follow mode: ease the screen back to center when the head is still
    "ambient_light": False,      # glow around the screen in the picture's edge colours
    "ambient_intensity": 0.6,    # 0..1
    "ambient_size": 0.35,        # glow reach, in screen heights
    "button_recenter": "off",    # off | brightness_up | brightness_down | brightness_any | top
    "glow_intro": True,          # flash the glow to full when the glARsses screen appears, then settle
    "glow_intro_ms": 500,        # length of that animation
    "allow_tilt": True,          # False: ignore head tilt so the screen stays straight to the eyes
    "virtual_cursor": True,      # draw the mouse cursor on the virtual screen (and hide gamescope's)
    "cursor_size": 1.0,
    "game_cursor": True,         # draw the game's own cursor picture (else a plain arrow)
}

GLOW_MAX = (1.0, 1.0)            # (intensity, size) at the start of the intro animation

# XREAL Air 2 Pro sensor -> head frame (learned with head_test.py)
DEFAULT_AXES = {"idx": [0, 2, 1], "sign": [-1, 1, 1]}


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_state(state):
    tmp = STATE_PATH + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(state, f)
        os.replace(tmp, STATE_PATH)
    except OSError:
        pass


def fov_tangents(diag_deg, aspect):
    t = math.tan(math.radians(diag_deg) / 2)
    d = math.hypot(aspect, 1.0)
    return t * aspect / d, t / d


def gamescope_x_env(socket_path):
    """DISPLAY/XAUTHORITY of the gamescope session at socket_path, borrowed from a process
    running inside it (Steam or the game carry GAMESCOPE_WAYLAND_DISPLAY plus both values)."""
    want = os.path.basename(socket_path or "")
    me = os.getuid()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != me:
                continue
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = dict(kv.split("=", 1) for kv in f.read().decode(errors="replace").split("\0") if "=" in kv)
        except OSError:
            continue
        if env.get("GAMESCOPE_WAYLAND_DISPLAY") == want and env.get("DISPLAY"):
            return {"DISPLAY": env["DISPLAY"], "XAUTHORITY": env.get("XAUTHORITY", "")}
    return None


def gamescope_x_envs(socket_path):
    """Every distinct X display (DISPLAY/XAUTHORITY) used inside the gamescope session.
    Gaming Mode can run Steam and games on separate Xwayland servers."""
    want = os.path.basename(socket_path or "")
    me = os.getuid()
    found = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != me:
                continue
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = dict(kv.split("=", 1) for kv in f.read().decode(errors="replace").split("\0") if "=" in kv)
        except OSError:
            continue
        if env.get("GAMESCOPE_WAYLAND_DISPLAY") == want and env.get("DISPLAY"):
            found.setdefault(env["DISPLAY"], {"DISPLAY": env["DISPLAY"], "XAUTHORITY": env.get("XAUTHORITY", "")})
    return list(found.values())


def active_effect(xenv):
    """The effect gamescope is currently using (GAMESCOPE_RESHADE_EFFECT on its X root window):
    a file name, "" if none is set, or None if it can't be determined."""
    if not xenv:
        return None
    env = dict(os.environ, DISPLAY=xenv["DISPLAY"])
    if xenv.get("XAUTHORITY"):
        env["XAUTHORITY"] = xenv["XAUTHORITY"]
    try:
        out = subprocess.run(["xprop", "-root", "GAMESCOPE_RESHADE_EFFECT"], env=env,
                             capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    m = re.search(r'=\s*"(.*)"', out.stdout)
    return m.group(1) if m else ""


def without_tilt(q):
    """Remove the visible tilt (roll of the horizon) from the head->screen rotation q, keeping
    turning and looking up/down exactly as they are (q = yaw * pitch * roll -> yaw * pitch)."""
    roll = math.radians(fusion.yaw_pitch_roll(q)[2])
    return fusion.qnorm(fusion.qmul(q, fusion.qaxis((0, 0, 1), -roll)))


def look_rotation(yaw, pitch, roll=0.0):
    """Orientation looking at yaw (rad, +left) and pitch (rad, +up), tilted by roll (rad, +left)."""
    q = fusion.qmul(fusion.qaxis((0, 1, 0), yaw), fusion.qaxis((1, 0, 0), pitch))
    return fusion.qmul(q, fusion.qaxis((0, 0, 1), roll)) if roll else q


def head_yaw_pitch(q):
    fwd = fusion.qrot(q, (0, 0, -1))
    return math.atan2(-fwd[0], -fwd[2]), math.asin(max(-1.0, min(1.0, fwd[1])))


def angle_between(a, b):
    d = abs(sum(x * y for x, y in zip(a, b)))
    return 2 * math.degrees(math.acos(min(1.0, d)))


class CursorHelper:
    """Runs xcursor.py (hides gamescope's cursor) in its own process and reads its state.
    A separate process because Xlib ends the whole process when an X server goes away."""

    def __init__(self, envs):
        import subprocess
        self.proc = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "xcursor.py"),
                                      json.dumps(envs), CURSOR_STATE],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=False)
        os.set_blocking(self.proc.stdout.fileno(), False)
        self.buf = b""
        self.visible = False
        self.moving = False
        self.picture = None        # last captured cursor picture of the game
        self.picture_new = False

    def alive(self):
        return self.proc.poll() is None

    def poll(self):
        try:
            data = self.proc.stdout.read()
        except (BlockingIOError, OSError, ValueError):
            data = None
        if data:
            self.buf += data
            *lines, self.buf = self.buf.split(b"\n")
            for line in lines:
                parts = line.split()
                if len(parts) == 2:
                    self.visible, self.moving = parts[0] == b"1", parts[1] == b"1"
                elif len(parts) == 7 and parts[0] == b"img":
                    # the game's own cursor picture: w h xhot yhot pixel-size base64-RGBA
                    import base64
                    try:
                        self.picture = (float(parts[1]), float(parts[2]), float(parts[3]),
                                        float(parts[4]), float(parts[5]), base64.b64decode(parts[6]))
                        self.picture_new = True
                    except ValueError:
                        pass
        if not self.alive():
            self.visible = self.moving = False

    def stop(self):
        try:
            self.proc.stdin.write(b"quit\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass
        try:
            self.proc.wait(timeout=2)
        except Exception:
            self.proc.terminate()


class BiasTracker:
    """Keeps the gyro bias (offset) accurate so the screen doesn't drift sideways.

    The bias changes as the glasses warm up, and only the gyro can tell yaw (gravity can't),
    so an outdated bias shows up as the screen slowly sliding left or right.

    * Background: a worn head is never perfectly still, but while you watch the screen your
      real rotation averages out to zero. Every 0.5 s window without big movements nudges the
      bias toward the window's mean with a ~TAU second time constant.
    * Recenter: skip the moment of the button press, then take the stillest 0.5 s window of
      the next 3 s as the new bias.
    """
    WINDOW = 500          # samples (0.5 s at 1 kHz)
    TAU = 30.0            # seconds of accepted data for the background estimate to settle
    MAX_SD = 1.2          # deg/s: windows noisier than this contain real head movement
    MAX_DIFF = 1.5        # deg/s: ignore windows far from the current estimate (turning)
    VERY_STILL = 0.25     # deg/s: below this the window is pure sensor noise -> strong update

    def __init__(self, fusion_obj):
        self.f = fusion_obj
        self.capture_skip = 0
        self.capture_left = 0
        self.capture_best = None
        self.reset()

    def reset(self):
        self.n = 0
        self.sum = [0.0, 0.0, 0.0]
        self.sq = [0.0, 0.0, 0.0]

    def request_capture(self):
        self.reset()
        self.capture_skip = 1
        self.capture_left = 6
        self.capture_best = None

    def add(self, gyro):
        for i in range(3):
            v = gyro[i]
            self.sum[i] += v
            self.sq[i] += v * v
        self.n += 1
        if self.n < self.WINDOW:
            return
        n = self.n
        mean = [self.sum[i] / n for i in range(3)]
        sd = max(math.sqrt(max(0.0, self.sq[i] / n - mean[i] ** 2)) for i in range(3))
        self.reset()
        self.window(mean, sd)

    def window(self, mean, sd):
        if self.capture_skip > 0:
            self.capture_skip -= 1
            return
        if self.capture_left > 0:
            self.capture_left -= 1
            if sd < 1.0 and (self.capture_best is None or sd < self.capture_best[1]):
                self.capture_best = (mean, sd)
            if self.capture_left == 0 and self.capture_best is not None:
                self.f.bias = tuple(self.capture_best[0])
            return
        diff = [mean[i] - self.f.bias[i] for i in range(3)]
        if sd < self.VERY_STILL:
            # glasses resting or head genuinely motionless: trust it even if the old estimate
            # was far off (e.g. calibrated while the glasses were being put on)
            self.f.bias = tuple(self.f.bias[i] + 0.5 * diff[i] for i in range(3))
        elif sd < self.MAX_SD and all(abs(d) < self.MAX_DIFF for d in diff):
            gain = (self.WINDOW / 1000.0) / self.TAU
            self.f.bias = tuple(self.f.bias[i] + gain * diff[i] for i in range(3))


class Driver:
    def __init__(self):
        self.config = dict(DEFAULTS)
        self.config_mtime = None
        self.recenter_seen = None
        self.dev = None
        self.rs = None
        self.fusion = None
        self.bias = None
        self.anchor = None
        self.following = False
        self.ref = None
        self.still_time = 0.0
        self.ayaw = self.apitch = 0.0
        self.effect_on = False
        self.last_sent = None
        self.last_ts = None
        self.omega = (0.0, 0.0, 0.0)
        self._acc = [0.0] * 6
        self._n = 0
        self.head = None
        self.state = {"glasses": False, "gamescope": False, "mode": self.config["mode"]}
        os.makedirs(CONFIG_DIR, exist_ok=True)
        self.effect_name = EFFECT
        self.xenv = None
        self.buttons = None
        self.last_button_recenter = 0.0
        self.intro_disarm_at = None
        self.intro_anim_end = 0.0
        self.cursor = None
        self.cursor_displays = []
        self.cursor_retry_at = 0.0
        self.cursor_check_at = 0.0
        self.last_cursor_sent = None
        self.stop_requested = False
        self.effect_slot = 0
        self.effect_names = (EFFECT, EFFECT)
        self.install_shader()

    # ------------------------------------------------------------ setup
    def install_shader(self):
        """Install the effect as two identical copies whose names include a hash of the
        contents. gamescope compiles each file name once per session, so a new hash guarantees
        an update is used, and alternating between the copies makes gamescope load the effect
        fresh each time the screen appears (restarting its timer for the intro animation).
        Older copies are removed."""
        os.makedirs(SHADERS, exist_ok=True)
        try:
            data = open(os.path.join(HERE, EFFECT), "rb").read()
            h = hashlib.sha256(data).hexdigest()[:10]
            names = (f"Glarsses-{h}-a.fx", f"Glarsses-{h}-b.fx")
            for name in names:
                dst = os.path.join(SHADERS, name)
                if not os.path.exists(dst) or open(dst, "rb").read() != data:
                    with open(dst + ".tmp", "wb") as f:
                        f.write(data)
                    os.replace(dst + ".tmp", dst)
            for old in os.listdir(SHADERS):
                if old.startswith("Glarsses") and old.endswith(".fx") and old not in names:
                    os.remove(os.path.join(SHADERS, old))
            self.effect_names = names
        except OSError as e:
            log(f"could not install shader: {e}")

    def reload_config(self):
        try:
            m = os.path.getmtime(CONFIG_PATH)
        except OSError:
            m = None
        if m == self.config_mtime:
            return False
        self.config_mtime = m
        cfg = dict(DEFAULTS)
        cfg.update({k: v for k, v in load_json(CONFIG_PATH, {}).items() if k in DEFAULTS})
        old_mode = self.config.get("mode")
        self.config = cfg
        self.state["mode"] = cfg["mode"]
        if cfg["mode"] != old_mode:
            self.anchor = None  # recenter on mode change
        self.last_cursor_sent = None   # resend cursor settings/picture
        self.push_static_uniforms()
        return True

    def check_control(self):
        ctl = load_json(CONTROL_PATH, {})
        counter = ctl.get("recenter")
        if self.recenter_seen is None:
            self.recenter_seen = counter
        elif counter != self.recenter_seen:
            self.recenter_seen = counter
            self.recenter("panel")

    def recenter(self, source):
        self.anchor = None
        if self.bias:
            self.bias.request_capture()
        log(f"recenter ({source})")

    def check_buttons(self):
        """Recenter when the button chosen in the panel is pressed on the glasses."""
        if not self.buttons:
            return
        try:
            presses = self.buttons.presses()
        except OSError:
            self.buttons = None
            return
        choice = self.config["button_recenter"]
        if choice == "off" or not presses:
            return
        wanted = {"brightness_any": ("brightness_up", "brightness_down")}.get(choice, (choice,))
        now = time.monotonic()
        if any(p in wanted for p in presses) and now - self.last_button_recenter > 0.4:
            self.last_button_recenter = now
            self.recenter(f"{presses[-1].replace('_', ' ')} button")

    # ------------------------------------------------------ connections
    def connect_glasses(self):
        if self.dev:
            return True
        path = imu.find_imu_hidraw()
        if not path:
            return False
        try:
            self.dev = imu.IMU(path)
        except OSError as e:
            log(f"cannot open {path}: {e}")
            return False
        axes = load_json(AXES_PATH, DEFAULT_AXES)
        self.fusion = fusion.Fusion(fusion.AxisMap(tuple(axes["idx"]), tuple(axes["sign"])))
        self.bias = BiasTracker(self.fusion)
        log(f"glasses connected on {path}; calibrating (keep still)")
        try:
            self.buttons = imu.Buttons()
        except OSError as e:
            self.buttons = None
            log(f"glasses buttons not available: {e}")
        samples = self.still_window()
        self.fusion.calibrate(samples)
        self.last_ts = samples[-1][0]
        self.head = self.fusion.q
        self._acc = [0.0] * 6
        self._n = 0
        self.anchor = None
        self.state["glasses"] = True
        return True

    def still_window(self, n=500, max_seconds=4.0):
        """Collect samples until there is a 0.5 s window where the head is still (or time runs
        out, then use the stillest window seen). Used for the initial gyro bias / tilt."""
        best, best_sd = None, 1e9
        window = []
        t_end = time.time() + max_seconds
        while time.time() < t_end:
            window.append(self.dev.read())
            if len(window) < n:
                continue
            sd = 0.0
            for i in range(3):
                vals = [w[1][i] for w in window]
                m = sum(vals) / n
                sd = max(sd, math.sqrt(sum((v - m) ** 2 for v in vals) / n))
            if sd < best_sd:
                best, best_sd = list(window), sd
            if sd < 0.7:
                break
            window = window[n // 2:]
        log(f"initial calibration stillness: {best_sd:.2f} deg/s")
        return best

    def drop_glasses(self):
        if self.buttons:
            try:
                self.buttons.close()
            except OSError:
                pass
            self.buttons = None
        if self.dev:
            try:
                self.dev.close()
            except OSError:
                pass
        self.dev = None
        self.state["glasses"] = False
        self.set_effect_enabled(False)

    def connect_gamescope(self):
        if self.rs:
            return True
        sock = wl_reshade.find_gamescope_socket()
        if not sock:
            return False
        try:
            self.rs = wl_reshade.Reshade(sock)
            self.effect_on = False
            self.xenv = None
            log(f"connected to gamescope at {sock}")
        except (OSError, RuntimeError) as e:
            log(f"gamescope connect failed: {e}")
            self.rs = None
            return False
        self.state["gamescope"] = True
        return True

    # ------------------------------------------------------ virtual cursor
    def update_cursor_thread(self):
        """Run the cursor helper while the effect is on and the option is enabled."""
        want = self.effect_on and self.rs is not None and self.config["virtual_cursor"]
        if want and self.cursor is not None and not self.cursor.alive():
            self.cursor = None              # helper ended (e.g. an X server went away): restart
        if want and self.cursor is not None and time.monotonic() >= self.cursor_check_at:
            self.cursor_check_at = time.monotonic() + 5.0
            envs = gamescope_x_envs(self.rs.path)
            if sorted(e["DISPLAY"] for e in envs) != self.cursor_displays:
                self.stop_cursor()          # a game started/stopped its own X display
        if want and self.cursor is None and time.monotonic() >= self.cursor_retry_at:
            envs = gamescope_x_envs(self.rs.path)
            if envs:
                self.cursor_retry_at = time.monotonic() + 2.0
                self.cursor = CursorHelper(envs)
                self.cursor_displays = sorted(e["DISPLAY"] for e in envs)
                log(f"virtual cursor on ({', '.join(self.cursor_displays)})")
        elif not want and self.cursor is not None:
            self.stop_cursor()

    def stop_cursor(self):
        if self.cursor is not None:
            self.cursor.stop()          # gives the real cursor back
            self.cursor = None
            self.last_cursor_sent = None
            log("virtual cursor off")

    def send_cursor_picture(self, picture):
        """Send the game's cursor picture to the effect: 32x32 RGBA8 bytes packed 3 per float
        into 86 float4x4 values (gamescope only passes up to 16 floats per value)."""
        w, h, xhot, yhot, size, data = picture
        data = data.ljust(4096, b"\0")
        floats = [float(data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)) if i + 2 < len(data)
                  else float(data[i]) for i in range(0, 4096, 3)]
        floats += [0.0] * (86 * 16 - len(floats))
        for k in range(86):
            self.rs.set_floats(f"xri_ci{k}", floats[k * 16:(k + 1) * 16])
        self.rs.set_floats("xri_cimg", [w, h, xhot, yhot])
        self.rs.set_floats("xri_cimg2", [size, 1.0])

    def send_cursor(self):
        """Tell the effect whether to draw the cursor; while the mouse moves, ask for a redraw
        every frame so the arrow follows smoothly."""
        if not self.rs or not self.effect_on:
            return
        c = self.cursor
        if c is not None:
            c.poll()
        value = (1.0 if c is not None and c.visible else 0.0, float(self.config["cursor_size"]))
        if c is not None and c.picture is not None and (c.picture_new or self.last_cursor_sent is None):
            # new picture, or the effect was (re)loaded and lost it
            c.picture_new = False
            if self.config["game_cursor"]:
                self.send_cursor_picture(c.picture)
            else:
                self.rs.set_floats("xri_cimg2", [1.0, 0.0])
        if value != self.last_cursor_sent or (c is not None and c.moving):
            self.rs.set_floats("xri_cursor", list(value))
            self.last_cursor_sent = value

    def shutdown(self):
        """Leave gamescope as we found it: real cursor back, effect off."""
        self.stop_cursor()
        if self.rs:
            try:
                self.rs.set_floats("xri_cursor", [0.0, 1.0])
                self.rs.set_floats("xri_screen", [1.0, 0.0])
                self.rs.disable()
                self.rs.pump()
            except (OSError, RuntimeError):
                pass
        self.effect_on = False
        self.drop_gamescope()
        log("glARsses driver stopped")

    def drop_gamescope(self):
        self.stop_cursor()
        if self.rs:
            try:
                self.rs.close()
            except OSError:
                pass
        self.rs = None
        self.effect_on = False
        self.state["gamescope"] = False

    # ----------------------------------------------------------- effect
    def set_effect_enabled(self, on):
        if not self.rs or on == self.effect_on:
            return
        try:
            if on:
                self.install_shader()
                # don't block: gamescope compiles the effect on its next frame and keeps
                # uniforms we send after set_effect
                # alternate between two identical copies so gamescope loads the effect fresh:
                # its "timer" then starts at 0 exactly when the screen appears, which times the
                # intro animation inside the shader
                self.effect_slot ^= 1
                self.effect_name = self.effect_names[self.effect_slot]
                self.rs.ready_effect = None
                self.rs.set_effect(self.effect_name, wait=False)
                self.rs.enable()
                self.effect_on = True
                self.last_sent = None
                self.last_cursor_sent = None
                intro_s = self.config["glow_intro_ms"] / 1000.0
                self.intro_anim_end = time.monotonic() + intro_s + 0.2
                self.intro_disarm_at = time.monotonic() + intro_s + 1.0 if self.config["glow_intro"] else None
                self.push_static_uniforms()
            else:
                self.stop_cursor()
                self.rs.set_floats("xri_screen", [1.0, 0.0])
                self.rs.disable()
                self.effect_on = False
        except (OSError, RuntimeError) as e:
            log(f"gamescope error: {e}")
            self.drop_gamescope()

    def ambient_target(self):
        c = self.config
        size = max(0.05, min(1.5, float(c["ambient_size"])))
        if not c["ambient_light"]:
            return 0.0, size
        return max(0.0, min(1.0, float(c["ambient_intensity"]))), size

    # cubic-bezier timing curves for the intro (CSS notation)
    BEZIER_SETTLE = (0.34, 1.56, 0.64, 1.0)   # sweeps past the setting, then springs back
    BEZIER_FADE = (0.16, 1.0, 0.3, 1.0)       # smooth fade to off (can't overshoot below 0)

    def push_intro(self, armed):
        c = self.config
        ms = float(c["glow_intro_ms"]) if c["glow_intro"] else 0.0
        curve = self.BEZIER_SETTLE if c["ambient_light"] else self.BEZIER_FADE
        self.rs.set_floats("xri_bezier", list(curve))
        self.rs.set_floats("xri_intro", [ms, 1.0 if armed else 0.0])

    def push_static_uniforms(self):
        if not self.rs or not self.effect_on:
            return
        c = self.config
        th, tv = fov_tangents(c["fov_diag_deg"], c["output_aspect"])
        scale = max(0.1, float(c["size"])) / max(0.1, float(c["distance"]))
        try:
            self.rs.set_floats("xri_fov", [th, tv])
            self.rs.set_floats("xri_output", [float(c["output_aspect"]), 1.0 if c["curved"] else 0.0])
            self.rs.set_floats("xri_debug", [1.0 if c["debug_outline"] else 0.0])
            self.rs.set_floats("xri_ambient", list(self.ambient_target()))
            self.push_intro(armed=self.intro_disarm_at is not None)
            self.rs.set_floats("xri_screen", [scale, 1.0])
        except OSError as e:
            log(f"gamescope error: {e}")
            self.drop_gamescope()

    # ---------------------------------------------------------- tracking
    BATCH = 4  # run the filter at 250 Hz on averaged 1 kHz samples to save CPU

    def process_sample(self, ts, gyro, accel):
        self.bias.add(gyro)
        acc = self._acc
        for i in range(3):
            acc[i] += gyro[i]
            acc[3 + i] += accel[i]
        self._n += 1
        if self._n < self.BATCH:
            return None
        n = self._n
        g = (acc[0] / n, acc[1] / n, acc[2] / n)
        a = (acc[3] / n, acc[4] / n, acc[5] / n)
        self._acc = [0.0] * 6
        self._n = 0
        self.head = self.fusion.update(ts, g, a)
        self.omega = self.fusion.map(tuple(math.radians(g[i] - self.fusion.bias[i]) for i in range(3)))
        return self.head

    def predicted(self, q):
        la = self.config["look_ahead_ms"] / 1000.0
        w = self.omega
        wn = math.sqrt(w[0] ** 2 + w[1] ** 2 + w[2] ** 2)
        if la <= 0 or wn < 1e-3:
            return q
        return fusion.qnorm(fusion.qmul(q, fusion.qaxis(tuple(c / wn for c in w), wn * la)))

    CENTERING_RATE = 0.35   # 1/s: speed of gentle centering when the head is still

    def update_anchor(self, head, dt):
        """Anchored: the screen stays where it was at recenter.
        Follow: the screen's direction is tracked in the frame of the head pose captured at
        recenter (self.ref), so turning around the neck's natural (often slightly tilted) axis
        never tilts the screen, while leaning the head sideways doesn't rotate it either."""
        c = self.config
        if self.anchor is None:
            self.ref = head          # includes the head's tilt, so the screen looks level
            self.ayaw = self.apitch = 0.0
            self.anchor = head
            self.following = False
            return
        if c["mode"] != "follow":
            return
        # where the head looks, relative to the recenter pose
        fwd = fusion.qrot(fusion.qmul(fusion.qconj(self.ref), head), (0, 0, -1))
        yaw = math.atan2(-fwd[0], -fwd[2])
        pitch = math.asin(max(-1.0, min(1.0, fwd[1])))
        ty = yaw if c["follow_yaw"] else self.ayaw
        tp = pitch if c["follow_pitch"] else self.apitch
        dy = (ty - self.ayaw + math.pi) % (2 * math.pi) - math.pi
        dp = tp - self.apitch
        # angle between where the screen is and where it should go
        cur = fusion.qrot(look_rotation(self.ayaw, self.apitch), (0, 0, -1))
        tgt = fusion.qrot(look_rotation(ty, tp), (0, 0, -1))
        off = math.degrees(math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(cur, tgt))))))
        if off > c["follow_threshold_deg"]:
            self.following = True
        elif off < 0.5:
            self.following = False
        # head stillness (used for gentle centering)
        w = self.omega
        if math.sqrt(w[0] ** 2 + w[1] ** 2 + w[2] ** 2) < math.radians(4.0):
            self.still_time += dt
        else:
            self.still_time = 0.0
        if self.following:
            rate = max(0.1, c["follow_speed"])
        elif self.still_time > 1.0 and c["gentle_centering"]:
            # slowly ease the screen back to where you're looking, which also cancels any
            # residual gyro drift (equilibrium offset = drift rate / CENTERING_RATE)
            rate = self.CENTERING_RATE
        else:
            rate = 0.0
        if rate:
            t = 1.0 - math.exp(-rate * dt)
            self.ayaw += dy * t
            self.apitch += dp * t
            self.anchor = fusion.qmul(self.ref, look_rotation(self.ayaw, self.apitch))

    def send_pose(self, head):
        if not self.rs or not self.effect_on:
            return
        mode = self.config["mode"]
        trim = fusion.qaxis((0, 0, 1), -math.radians(float(self.config["roll_trim_deg"])))
        if mode == "head_locked":
            rel = fusion.qconj(trim)
        elif self.config["allow_tilt"]:
            rel = fusion.qmul(fusion.qconj(fusion.qmul(self.anchor, trim)), head)
        else:
            # ignore head tilt so the screen always stays straight in front of the eyes
            rel = without_tilt(fusion.qmul(fusion.qconj(self.anchor), head))
            rel = fusion.qmul(fusion.qconj(trim), rel)
        if self.last_sent is not None and angle_between(rel, self.last_sent) < 0.01:
            return
        self.rs.set_floats("xri_pose", list(rel))
        self.rs.pump()
        self.last_sent = rel

    # -------------------------------------------------------------- main
    def run(self):
        log("glARsses driver started")
        next_frame = 0.0
        next_housekeeping = 0.0
        next_effect_check = 0.0
        last_frame_time = time.monotonic()
        while not self.stop_requested:
            now = time.monotonic()
            if now >= next_housekeeping:
                next_housekeeping = now + 0.25
                self.reload_config()
                self.check_control()
                active = self.config["mode"] != "off"
                if active and not self.connect_gamescope():
                    self.drop_glasses()
                if active and self.rs and not self.connect_glasses():
                    self.set_effect_enabled(False)
                if not active:
                    self.set_effect_enabled(False)
                    if self.dev:
                        self.drop_glasses()
                self.state.update({"heartbeat": time.time(), "following": self.following,
                                   "effect": self.effect_on,
                                   "gyro_bias": [round(b, 3) for b in self.fusion.bias] if self.fusion else None})
                write_state(self.state)
                if not (active and self.dev and self.rs):
                    time.sleep(0.5)
                    continue
                self.set_effect_enabled(True)
                if not self.rs:
                    continue  # gamescope went away while enabling; retry on next housekeeping
                self.update_cursor_thread()
                if now >= next_effect_check:
                    # gamescope uses whatever GAMESCOPE_RESHADE_EFFECT says. Turning the effect on
                    # while a session is still starting, or Steam resetting it, can silently drop
                    # ours, so check it regularly and re-apply it if it's missing.
                    next_effect_check = now + 2.0
                    if not self.xenv:
                        self.xenv = gamescope_x_env(self.rs.path)
                    current = active_effect(self.xenv)
                    if current is not None and current != self.effect_name:
                        log(f"effect not active in gamescope ({current or 'none'}); re-applying")
                        self.effect_on = False
                        self.set_effect_enabled(True)
                        if not self.rs:
                            continue

            time.sleep(0.004)  # the kernel queues samples; batching keeps wakeups (and CPU) low
            if not self.dev:
                next_housekeeping = 0.0
                continue
            try:
                samples = self.dev.read_available()
            except OSError:
                log("glasses disconnected")
                self.drop_glasses()
                continue
            self.check_buttons()
            for ts, gyro, accel in samples:
                self.process_sample(ts, gyro, accel)
            head = self.head
            now = time.monotonic()

            if not self.rs:
                next_housekeeping = 0.0
                continue
            if head is not None and now >= next_frame:
                dt = now - last_frame_time
                last_frame_time = now
                next_frame = now + 1 / 120
                try:
                    p = self.predicted(head)
                    self.update_anchor(p, dt)
                    self.send_pose(p)
                    self.send_cursor()
                    if self.intro_disarm_at is not None and now < self.intro_anim_end:
                        # gamescope only redraws when something changes; ask for a redraw every
                        # frame while the intro plays so it animates even on a static screen
                        # (the values themselves come from gamescope's clock in the shader)
                        self.push_intro(armed=True)
                    if self.intro_disarm_at is not None and now >= self.intro_disarm_at:
                        # past the intro: if gamescope reloads the effect later (e.g. a game
                        # changes resolution) the animation must not replay
                        self.intro_disarm_at = None
                        self.push_intro(armed=False)
                except (OSError, RuntimeError) as e:
                    log(f"gamescope error: {e}")
                    self.drop_gamescope()


if __name__ == "__main__":
    import signal
    driver = Driver()

    def _stop(*_):
        driver.stop_requested = True   # finish the current step, then shut down cleanly
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        driver.run()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        driver.shutdown()       # give the real cursor back and switch the effect off
