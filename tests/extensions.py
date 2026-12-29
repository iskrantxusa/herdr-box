"""Online Podman test. Pass a host tunnel IPv4 or use the example SOCKS proxy."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import runpy
import subprocess as sp
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
# A local stdio server with a single tool. No model or credentials are required.
SERVER = """
import json, os, sys
assert os.environ["HERDR_MCP_TEST"] == "test-only"
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    if msg["method"] == "initialize":
        result = dict(protocolVersion=msg["params"]["protocolVersion"], capabilities={"tools": {}},
                      serverInfo=dict(name="probe", version="1"))
    else:
        result = dict(tools=[dict(name="check", description="Test", inputSchema={"type": "object"})])
    print(json.dumps(dict(jsonrpc="2.0", id=msg["id"], result=result)), flush=True)
"""
PROBE = """
set -eu
version=$(openspec --version)
test -n "$version"
test "$(bash -lc 'openspec --version')" = "$version"
test "$(codex sandbox -- bash -lc 'openspec --version')" = "$version"
for agent in "$PI_CODING_AGENT_DIR" "$CODEX_HOME" "$HOME/.config/opencode" "$DSH_HOME"; do
    test -s "$agent/skills/openspec/SKILL.md"
done
test -s "$DSH_HOME/skills/ponytail/SKILL.md"
"""
CHECK = PROBE + """
set -x
codex plugin list --json | grep -q 'ponytail@herdr-box'
codex mcp list | grep -q probe
dsh headless --dump-config | grep -q 'id: herdr-box-probe'
pi mcp list | grep -q 'probe: connected'
pi list | grep -q herdr-box/packages
# A cold OpenCode service discovers MCP, plugins and skills asynchronously.
for i in $(seq 1 20); do
    if opencode mcp list | grep -q 'probe.*connected' &&
       opencode plugin list | grep -q ponytail &&
       opencode api GET /api/skill | grep -q openspec-explore; then exit 0; fi
    sleep 1
done
exit 1
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        example = runpy.run_path(str(ROOT / "install.py"))["initial_config"](["ponytail", "openspec"]).replace("enabled = true", "enabled = false")
        example = example.replace("~/.local/share/herdr-box/profile", str(base / "profile"))
        if len(sys.argv) > 1:
            example = "tunnel_ip = " + json.dumps(sys.argv[1]) + "\n" + example.replace('network = "proxy"', 'network = "tunnel"')
        config = base / "build.toml"
        config.write_text(example)
        build = sp.check_output([str(ROOT / "herdr-box"), "build", "--config", str(config)], text=True)
        tag = build.splitlines()[-1]
        agents, _ = runpy.run_path(str(ROOT / "herdr-box"))["extensions"](tomllib.loads(example))
        # A fresh profile with no network must be enough to activate every bundled plugin.
        sp.run(["podman", "--remote=false", "run", "--rm", "-i", "--network=none", "--pull=never",
                "--user=1000:1000", "--cap-drop=ALL", "-e", "CODEX_HOME=/home/node/.config/codex",
                "-e", "DSH_HOME=/home/node/.config/dsh", "-e", "PI_CODING_AGENT_DIR=/home/node/.config/pi/agent",
                tag, "sh", "-ec", "python3 -I /opt/herdr-box/prepare\n" + PROBE],
               input=json.dumps(agents), text=True, check=True)
        example = example.replace("mcp = []", 'mcp = ["probe"]')
        example += '\n[mcp.probe]\nenv = ["HERDR_MCP_TEST"]\ncommand = ' + json.dumps(["python3", "-c", SERVER])

        def launch(i):
            work = base / str(i)
            work.mkdir()
            config = base / f"{i}.toml"
            cmd = ["sh", "-ec", CHECK if i == 3 else PROBE]
            config.write_text(example.replace('["herdr"]', json.dumps(cmd)))
            result = sp.run([str(ROOT / "herdr-box"), "--config", str(config)], stdin=sp.DEVNULL,
                            env=dict(os.environ, XDG_STATE_HOME=str(base / "state"), HERDR_MCP_TEST="test-only"),
                            cwd=work, text=True, capture_output=True, timeout=300)
            assert result.returncode == 0, (result.stderr, result.stdout)
            assert not list(work.iterdir())
            return result.stderr

        with ThreadPoolExecutor(2) as pool:
            logs = "".join(pool.map(launch, (1, 2)))
        assert "herdr-box: github:" not in logs and "herdr-box: npm:" not in logs, logs
        assert "herdr-box:" not in launch(3)
    print("OK: parallel extension setup, cache, skills, MCP, clean workspaces")


if __name__ == "__main__":
    main()
