"""End-to-end smoke test on a Linux host with local rootless Podman and sing-box."""
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = """
set -eu
test "$(pwd)" = /workspace
test "$SHELL" = /bin/bash
for tool in fzf pipx shellcheck yamllint ansible ansible-lint; do
    command -v "$tool" >/dev/null
done
test "$(id -u)" = 1000
test -e /sys/class/net/herdr0
test ! -e "$1"
test ! -S /var/run/docker.sock
test ! -e /dev/net/tun
test -z "$(env | grep -Ei '^(http|https|all|no)_proxy=' || :)"
grep -Eq '^CapEff:[[:space:]]+0+$' /proc/self/status
grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
test -d "$CODEX_HOME"
test -d "$XDG_DATA_HOME"
herdr --version
codex --version
bwrap --version
codex sandbox -- /bin/true
opencode --version | grep -E '^(opencode )?v?2[.][0-9]+[.][0-9]+'
dsh --version
dsh headless --dump-config >/dev/null
test -s "$DSH_HOME/profiles/headless/cordis.yml"
pi --version
herdr integration install opencode
test -s "$HOME/.config/opencode/plugins/herdr-agent-state.js"
opencode session list --standalone --format json >/dev/null
hook="$PI_CODING_AGENT_DIR/extensions/herdr-agent-state.ts"
grep -q 'HERDR_INTEGRATION_ID=pi' "$hook"
if test -f result; then
    grep -q '^// local edit$' "$hook"
else
    echo '// local edit' >>"$hook"
fi
echo workspace >>result
echo profile >>"$CODEX_HOME/probe"
echo data >>"$XDG_DATA_HOME/probe"
echo dsh >>"$DSH_HOME/probe"
echo pi >>"$PI_CODING_AGENT_DIR/probe"
"""


def parallel(base, example, profile):
    script = """
set -eu
dir=$HOME/.config/herdr
test -f "$dir/config.toml"
test -f "$CODEX_HOME/probe"
test ! -e "$dir/old"
if test -f done; then cmp id "$dir/project"; else test ! -e "$dir/project"; fi
cp id "$dir/project"
herdr server &
pid=$!
for i in $(seq 1 100); do
    if test -S "$dir/herdr-client.sock"; then break; fi
    sleep .1
done
test -S "$dir/herdr-client.sock"
kill -0 "$pid"
touch ready
for i in $(seq 1 200); do
    if test -f done; then break; fi
    sleep .1
done
cmp id "$dir/project"
kill -0 "$pid"
"""
    config = base / "parallel.toml"
    config.write_text(example.replace('"~/.local/share/herdr-box/profile"', json.dumps(str(profile)))
                      .replace('["herdr"]', json.dumps(["sh", "-ec", script])))
    cmd = [str(ROOT / "herdr-box"), "--config", str(config)]
    env = dict(os.environ, XDG_STATE_HOME=str(base / "state"))
    dirs = [base / "one", base / "two"]
    for work in dirs:
        work.mkdir()
        (work / "id").write_text(work.name)
    procs = []
    try:
        for work in dirs:
            proc = sp.Popen(cmd, cwd=work, stdin=sp.DEVNULL, env=env)
            procs.append(proc)
            for _ in range(150):
                if (work / "ready").exists() or proc.poll() is not None:
                    break
                time.sleep(.1)
            assert (work / "ready").exists()
        result = sp.run(cmd, cwd=dirs[0], stdin=sp.DEVNULL, env=env, capture_output=True, timeout=5)
        assert result.returncode and "уже запущен" in result.stderr.decode()
        states = list((base / "state").glob("herdr-box/projects/*/herdr/project"))
        assert sorted(path.read_text() for path in states) == ["one", "two"]
    finally:
        for work in dirs:
            (work / "done").touch()
        codes = [proc.wait(timeout=30) for proc in procs]
    assert codes == [0, 0]
    sp.run(cmd, cwd=dirs[0], stdin=sp.DEVNULL, env=env, check=True)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        workspace = base / "work"
        workspace.mkdir()
        sentinel = base / "outside"
        sentinel.touch()
        config = base / "config.toml"
        example = (ROOT / "config.example.toml").read_text().split("[plugins.")[0].replace("enabled = true", "enabled = false")
        profile = base / "profile"
        (profile / "herdr").mkdir(parents=True)
        (profile / "herdr/config.toml").write_text("onboarding = false\n")
        (profile / "herdr/old").touch()
        config.write_text(example.replace('"~/.local/share/herdr-box/profile"', json.dumps(str(profile)))
                          .replace('["herdr"]', json.dumps(["sh", "-ec", SCRIPT, "sh", str(sentinel)])))
        for _ in range(2):
            sp.run([str(ROOT / "herdr-box"), "--config", str(config)], cwd=workspace, check=True,
                   stdin=sp.DEVNULL, env=dict(os.environ, XDG_STATE_HOME=str(base / "state"), ALL_PROXY="http://sentinel.invalid:4721"))
        for path, value in [(workspace / "result", "workspace"), (profile / "codex/probe", "profile"),
                            (profile / "data/probe", "data"), (profile / "dsh/probe", "dsh"),
                            (profile / "pi/agent/probe", "pi")]:
            assert path.read_text().splitlines() == [value, value]
            assert path.stat().st_uid == os.getuid()
        parallel(base, example, profile)
    print("OK: parallel Herdr servers, project lock, tools, two sessions, UID, isolation, persistent project and profile")


if __name__ == "__main__":
    main()
