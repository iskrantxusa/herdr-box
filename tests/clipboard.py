"""Podman integration with a private Xvfb or headless Sway and synthetic data."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import pty
import runpy
import shutil
import signal
import struct
import subprocess as sp
import tempfile
import termios
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
clip = runpy.run_path(str(ROOT / "herdr-clipboard"))
TEXT = ("UTF8_STRING", "текст\nsecond line".encode())
PNG = ("image/png", bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c02"
    "0000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082"))
PROBE = """import os, tty
tty.setraw(0)
os.write(1, b'\\x1b[?2004h')
with open('input', 'wb', buffering=0) as f:
    while True:
        f.write(os.read(0, 65536))
"""


def eventually(check):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        if check():
            return
        time.sleep(.08)
    raise AssertionError(f"timeout waiting for {check}")


@contextlib.contextmanager
def start(mode):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        work = base / "work"
        work.mkdir()
        config = (ROOT / "config.example.toml").read_text().split("[plugins.")[0].replace("enabled = true", "enabled = false")
        config = config.replace('"~/.local/share/herdr-box/profile"', json.dumps(str(base / "profile")))
        config = config.replace('clipboard = "manual"', f'clipboard = "{mode}"')
        config = config.replace('["herdr"]', json.dumps(["python3", "-c", PROBE]))
        (base / "config.toml").write_text(config)
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(work)
            os.environ["XDG_STATE_HOME"] = str(base / "state")
            os.environ["TERM"] = "xterm-256color"
            os.environ["VTE_VERSION"] = "7600"
            os.environ.pop("TMUX", None)
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
            os.execv(ROOT / "herdr-box", ["herdr-box", "-v", "--config", str(base / "config.toml")])
        output = bytearray()
        def drain():
            try:
                while data := os.read(fd, 65536):
                    output.extend(data)
                    del output[:-4096]
            except OSError:
                pass
        threading.Thread(target=drain, daemon=True).start()
        try:
            eventually((work / "input").exists)
            names = sp.check_output(["podman", "ps", "--filter", "name=herdr-box-",
                                     "--format", "{{.Names}}"], text=True).splitlines()
            containers = json.loads(sp.check_output(["podman", "inspect", *names]))
            name, = [c["Name"] for c in containers if any(
                m["Destination"] == "/workspace" and m["Source"] == str(work) for m in c["Mounts"])]
            yield fd, (work / "input"), [*clip["PODMAN"], "-i", name]
        except Exception:
            print(repr(output))
            raise
        finally:
            os.kill(pid, signal.SIGHUP)
            os.close(fd)
            os.waitpid(pid, 0)


def test_vte(fd, guest):
    from Xlib import X, XK, Xatom, display, error
    d = display.Display()
    win = d.screen().root.create_window(0, 0, 80, 60, 0, X.CopyFromParent)
    win.change_property(d.intern_atom("_NET_WM_PID"), Xatom.CARDINAL, 32, [os.getpid()])
    win.map()
    win.set_input_focus(X.RevertToParent, X.CurrentTime)
    d.sync()

    def grabbed():
        code = d.keysym_to_keycode(ord("v"))
        conflict = error.CatchError(error.BadAccess)
        win.grab_key(code, X.Mod4Mask, False, X.GrabModeAsync, X.GrabModeAsync, onerror=conflict)
        d.sync()
        if conflict.get_error():
            return True
        win.ungrab_key(code, X.Mod4Mask)
        d.sync()
        return False

    def press(key):
        codes = [d.keysym_to_keycode(XK.XK_Super_L), d.keysym_to_keycode(ord(key))]
        for code in codes:
            d.xtest_fake_input(X.KeyPress, code)
        for code in reversed(codes):
            d.xtest_fake_input(X.KeyRelease, code)
        d.sync()

    try:
        os.write(fd, b"\x1b[I")
        eventually(grabbed)
        press("v")
        eventually(lambda: clip["read_clip"](guest) == TEXT)
        os.write(fd, b"\x1b[O")
        eventually(lambda: not grabbed())
        clip["write_clip"](guest, PNG)
        os.write(fd, b"\x1b[I")
        eventually(grabbed)
        press("c")
        eventually(lambda: clip["read_clip"]([]) == PNG)
        os.write(fd, b"\x1b[O")
        eventually(lambda: not grabbed())
    finally:
        d.close()


def test_modes(wayland=False):
    write, read = clip["write_clip"], clip["read_clip"]
    write([], TEXT)
    with start("manual") as (fd, typed, guest):
        assert read(guest) is None
        assert sp.check_output([*guest, "locale", "charmap"]).strip() == b"UTF-8"
        assert sp.run([*guest, "printenv", "WAYLAND_DISPLAY"]).returncode == 1
        os.write(fd, "Привет, Ёж".encode())
        eventually(lambda: "Привет, Ёж".encode() in typed.read_bytes())
        for key, value in [(b"\x1bv", TEXT), (b"\x1b[118;9u", PNG)]:
            write([], value)
            os.write(fd, key)
            eventually(lambda: read(guest) == value)
            expected = value[1] if value == TEXT else b"\x16"
            eventually(lambda: expected in typed.read_bytes())
        for key, value in [(b"\x1bc", TEXT), (b"\x1b[99;9u", PNG)]:
            write(guest, value)
            assert read([]) != value
            os.write(fd, key)
            eventually(lambda: read([]) == value)
        write([], TEXT)
        if not wayland:
            test_vte(fd, guest)
    with start("off") as (fd, typed, guest):
        assert sp.run([*guest, "printenv", "DISPLAY"]).returncode == 1
        os.write(fd, b"\x1bv")
        eventually(lambda: typed.read_bytes() == b"\x1bv")
    write([], TEXT)
    with start("shared") as (fd, typed, guest):
        eventually(lambda: read(guest) == TEXT)
        write(guest, PNG)
        eventually(lambda: read([]) == PNG)
        write([], TEXT)
        eventually(lambda: read(guest) == TEXT)
        assert not typed.read_bytes()


def test_wayland():
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "sway.conf"
        config.write_text("xwayland disable\n")
        env = dict(HOME=tmp, XDG_RUNTIME_DIR=tmp, WLR_BACKENDS="headless", WLR_RENDERER="pixman",
                   PATH=os.environ["PATH"], LD_LIBRARY_PATH=os.environ.get("LD_LIBRARY_PATH", ""))
        with sp.Popen(["sway", "--config", str(config)], env=env) as sway:
            try:
                eventually(lambda: any(p.is_socket() for p in Path(tmp).glob("wayland-*")))
                sock, = [p for p in Path(tmp).glob("wayland-*") if p.is_socket()]
                os.environ["WAYLAND_DISPLAY"] = str(sock)
                os.environ["HERDR_CLIP_BACKEND"] = "wl-clipboard"
                test_modes(wayland=True)
            finally:
                sway.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xvfb", default="Xvfb")
    parser.add_argument("--wayland", action="store_true")
    args = parser.parse_args()
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "XDG_SESSION_TYPE", "HERDR_CLIP_BACKEND"):
        os.environ.pop(key, None)
    if args.wayland:
        test_wayland()
        print("OK: Wayland manual, off and shared modes")
        raise SystemExit(0)
    with sp.Popen([args.xvfb, "-displayfd", "1", "-nolisten", "tcp", "-noreset"], stdout=sp.PIPE) as display:
        try:
            number = display.stdout.readline().strip()
            assert number.isdigit(), "test Xvfb failed"
            os.environ["DISPLAY"] = ":" + number.decode()
            os.environ.pop("XAUTHORITY", None)
            test_modes()
            if shutil.which("xsel"):
                os.environ["HERDR_CLIP_BACKEND"] = "xsel"
                clip["write_clip"]([], TEXT)
                eventually(lambda: clip["read_clip"]([]) == TEXT)
                try:
                    clip["write_clip"]([], PNG)
                except ValueError:
                    assert clip["read_clip"]([]) == TEXT
                else:
                    raise AssertionError("xsel must reject PNG")
        finally:
            display.terminate()
    print("OK: manual Alt/Super, VTE focus, text/PNG, off and shared modes")
