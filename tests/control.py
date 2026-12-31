"""Management integration with a private launcher runtime, including for --all."""
import json
import os
from pathlib import Path
import pty
import shutil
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


def drain(fd, output):
    try:
        while chunk := os.read(fd, 65536):
            output.extend(chunk)
    except OSError:
        pass


def main():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        runtime = base / "runtime"
        runtime.mkdir(mode=0o700)
        config = base / "config.toml"
        example = (ROOT / "config.example.toml").read_text().split("[plugins.")[0].replace("enabled = true", "enabled = false")
        original = example.replace('"~/.local/share/herdr-box/profile"', json.dumps(str(base / "profile")))
        original = original.replace('clipboard = "manual"', 'clipboard = "off"')
        config.write_text(original)
        cmd = ["/usr/bin/python3", "-I", "-c", WRAPPER, str(ROOT / "herdr-box"),
               str(runtime), "-v", "--config", str(config)]
        env = dict(os.environ, XDG_STATE_HOME=str(base / "state"), TERM="xterm-256color")
        # Label both gateway streams without generating network traffic.
        env["REAL_GATEWAY"] = shutil.which("sing-box")
        env["PATH"] = str(base) + os.pathsep + env["PATH"]
        gateway = base / "sing-box"
        gateway.write_text("""#!/bin/sh
echo "out-$TEST_PROJECT"
echo "err-$TEST_PROJECT" >&2
exec "$REAL_GATEWAY" "$@"
""")
        gateway.chmod(0o700)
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
                    os.execve(cmd[0], cmd, dict(env, TEST_PROJECT=project.name))
                children.append((pid, fd))
            terminals = [bytearray() for _ in children]
            for (_, fd), output in zip(children, terminals):
                threading.Thread(target=drain, args=(fd, output), daemon=True).start()
            ready()
            before = set(manage("list"))
            assert len(before) == 2
            def guest(name, script):
                return sp.check_output(["podman", "--remote=false", "exec", name, "sh", "-ec",
                                        'cd "$HOME/.local/state/opencode"\n' + script], text=True)

            for name in before:
                guest(name, """echo "$HOSTNAME" > prompt-history.jsonl
echo "$HOSTNAME" > /workspace/history-id
echo '{"favorite":[{"providerID":"demo","modelID":"test"}]}' > model.json
touch disposable""")
            logs = list(runtime.glob("*/gateway.log"))
            assert len(logs) == 2 and all(log.stat().st_mode & 0o777 == 0o600 for log in logs)
            for project, terminal in zip(projects, terminals):
                output = sp.check_output([*cmd, "logs"], cwd=project, env=env, text=True, timeout=10)
                assert f"out-{project.name}\nerr-{project.name}" in output, output
                assert all(f"out-{p.name}" not in output for p in projects if p != project)
                assert b"herdr-box logs" in terminal and f"err-{project.name}".encode() not in terminal
            config.write_text(original + "\n[broken")
            manage("restart", "--all", success=False)
            assert set(manage("list")) == before
            config.write_text(original.replace('["herdr"]', json.dumps(
                ["sh", "-ec", "touch reloaded; exec herdr"])))
            manage("restart")
            ready()
            assert b"err-one" in terminals[0] and b"err-two" not in terminals[1]
            assert (projects[0] / "reloaded").exists() and not (projects[1] / "reloaded").exists()
            after = set(manage("list"))
            assert len(before & after) == 1
            manage("restart", "--all")
            ready()
            assert not any(log.exists() for log in logs)
            assert (projects[1] / "reloaded").exists()
            assert not after.intersection(manage("list"))
            for name in manage("list"):
                guest(name, "cmp prompt-history.jsonl /workspace/history-id; test ! -e disposable; grep -q demo model.json")
            manage("stop")
            assert len(manage("list")) == 1
            manage("stop", "--all")
            assert not manage("list")
            manage("logs", success=False)
        finally:
            for pid, fd in children:
                os.close(fd)
            for pid, _ in children:
                os.waitpid(pid, 0)
        assert not list(runtime.glob("*/gateway.log"))


if __name__ == "__main__":
    main()
