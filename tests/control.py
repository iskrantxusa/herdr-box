"""Management integration with a private launcher runtime, including for --all."""
import json
import os
from pathlib import Path
import pty
import subprocess as sp
import tempfile
import termios
import time
import threading

ROOT = Path(__file__).resolve().parents[1]
# Keep Podman's normal runtime, isolate the test launchers from user sessions.
WRAPPER = """
import os, runpy, sys
box = runpy.run_path(sys.argv.pop(1))
box["PODMAN"][:0] = ["env", "XDG_RUNTIME_DIR=" + os.environ["XDG_RUNTIME_DIR"]]
os.environ["XDG_RUNTIME_DIR"] = sys.argv.pop(1)
sys.exit(box["main"]())
"""


def drain(fd):
    try:
        while os.read(fd, 65536):
            pass
    except OSError:
        pass


def main():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        runtime = base / "runtime"
        runtime.mkdir(mode=0o700)
        config = base / "config.toml"
        example = (ROOT / "config.example.toml").read_text()
        original = example.replace('"~/.local/share/herdr-box/profile"', json.dumps(str(base / "profile")))
        original = original.replace('clipboard = "manual"', 'clipboard = "off"')
        config.write_text(original)
        cmd = ["/usr/bin/python3", "-I", "-c", WRAPPER, str(ROOT / "herdr-box"),
               str(runtime), "--config", str(config)]
        env = dict(os.environ, XDG_STATE_HOME=str(base / "state"), TERM="xterm-256color")
        projects = [base / "one", base / "two"]
        children = []

        def manage(*args, success=True):
            result = sp.run([*cmd, *args], env=env, cwd=projects[0], capture_output=True,
                            text=True, timeout=60)
            print(result.stdout, flush=True)
            assert (result.returncode == 0) == success, result.stderr
            return [line.split()[2] for line in result.stdout.splitlines() if str(base) in line]

        def ready():
            for _ in range(120):
                if len(list((base / "state").glob("herdr-box/projects/*/herdr/herdr-client.sock"))) == 2:
                    time.sleep(.6)
                    return
                time.sleep(.1)
            raise AssertionError("servers not ready")

        try:
            for project in projects:
                project.mkdir()
                pid, fd = pty.fork()
                if not pid:
                    os.chdir(project)
                    termios.tcsetwinsize(0, (30, 100))
                    os.execve(cmd[0], cmd, env)
                children.append((pid, fd))
            for _, fd in children:
                threading.Thread(target=drain, args=(fd,), daemon=True).start()
            ready()
            before = set(manage("list"))
            assert len(before) == 2
            config.write_text(original + "\n[broken")
            manage("restart", "--all", success=False)
            assert set(manage("list")) == before
            config.write_text(original.replace('["herdr"]', json.dumps(
                ["sh", "-ec", "touch reloaded; exec herdr"])))
            manage("restart")
            ready()
            assert (projects[0] / "reloaded").exists() and not (projects[1] / "reloaded").exists()
            after = set(manage("list"))
            assert len(before & after) == 1
            manage("restart", "--all")
            ready()
            assert (projects[1] / "reloaded").exists()
            assert not after.intersection(manage("list"))
            manage("stop")
            assert len(manage("list")) == 1
            manage("stop", "--all")
            assert not manage("list")
        finally:
            for pid, fd in children:
                os.close(fd)
            for pid, _ in children:
                os.waitpid(pid, 0)


if __name__ == "__main__":
    main()
