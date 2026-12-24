<div align="center">

# herdr-box

**Run a team of coding agents from a single project directory on Linux.**

[Install](#install) · [First session](#first-session) · [Commands](#commands) · [Configuration](#configuration) · [Shell](#shell-and-extra-software) · [Interactive setup](#interactive-profile-setup) · [Plugins & MCP](#plugins-skills-and-mcp) · [Networking](#networking) · [Clipboard](#clipboard) · [Tests](#tests)

</div>

Start [Herdr](https://github.com/herdrdev/herdr) with Codex, OpenCode 2, [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) and [Pi](https://pi.dev/) in a rootless Podman container. The folder you launch from becomes `/workspace`. Each project gets its own Herdr server and terminal layout. A host-side gateway routes runtime traffic through your proxy or an existing VPN tunnel.

```text
Linux host                                   Rootless container
                                             ┌──────────────────────────────┐
Current directory ──────────────────────────▶│ /workspace                   │
Dedicated profile ──────────────────────────▶│ /home/node/.config           │
Project-specific state ─────────────────────▶│ /home/node/.config/herdr     │
                                             │                              │
                                             │ Herdr ─┬─ Codex              │
                                             │        ├─ OpenCode           │
                                             │        ├─ DeepSeek Harness   │
                                             │        └─ Pi                 │
Proxy or VPN ◀────── sing-box ◀──── TUN ─────┤ TCP, UDP and DNS             │
                                             └──────────────────────────────┘
```

## Install

On a Linux machine with [the prerequisites below](#prerequisites), run this as your regular user. No Git checkout is needed.

```sh
curl -fsSL https://raw.githubusercontent.com/iskrantxusa/herdr-box/main/install.sh | sh && export PATH="$HOME/.local/bin:$PATH"
```

[Review the bootstrap script](install.sh) and [Python installer](install.py) before running them. The command downloads the current `main` archive, installs the launcher and its clipboard and extension helpers in `~/.local/bin`, and puts that directory on the current shell’s search path. To keep it there, add the `export` command to your shell profile.

The installer reuses a compatible sing-box 1.14.x with gVisor or downloads sing-box 1.14.8 and verifies its SHA-256 checksum. Automatic gateway downloads support x86-64 and ARM64. Run the same command to update. Existing configuration is preserved. From a local checkout, run `./install.py`.

### Prerequisites

- Linux with rootless Podman, subordinate UID/GID ranges, a user runtime directory and access to `/dev/net/tun`.
- Python 3.11+ at `/usr/bin/python3`, curl, tar, iproute2 and util-linux.
- For the default interactive X11 clipboard, install tmux, xclip and python3-xlib. Set `clipboard = "off"` to skip this integration.
- A running proxy (default SOCKS5 at `127.0.0.1:3128`) or an existing IPv4 tunnel on the host.

<details>
<summary>Debian 12 / Ubuntu 24.04 package example</summary>

```sh
sudo apt install podman uidmap python3 curl tar iproute2 util-linux tmux xclip python3-xlib
podman unshare id
```

Run the installer as your own user. The installer does not change system packages, kernel settings or account mappings.

</details>

## First session

Start your proxy or configure a [host tunnel](#host-tunnel) in `~/.config/herdr-box/config.toml`. Then choose a project.

```sh
cd ~/projects/my-app
herdr-box
```

The first launch builds the image using Podman’s build network. Once the runtime gateway is ready, the container downloads [Ponytail and OpenSpec](#plugins-skills-and-mcp) through your proxy or tunnel. Open a shell pane in Herdr and run `pwd` to see `/workspace`. Use the agent’s supported device sign-in or API key flow inside the container.

| Agent | Run in a Herdr pane |
| --- | --- |
| Codex | `codex` |
| OpenCode 2 | `opencode` |
| DeepSeek Harness (DSH) | `dsh headless "Summarize this project"` |
| Pi | `pi` |

The launcher installs Herdr’s Pi extension when missing and preserves an existing copy. Run `herdr integration status` to check it. DSH runs as a standalone CLI. Use `dsh headless --help` for options. The launcher does not publish its web interface to the host.

> [!IMPORTANT]
> Agents can edit the project **on the host** and read everything in the mounted profile, including credentials, history and existing Unix sockets. Give each trust boundary its own profile. Keep the launcher, configuration and private keys outside both mounted directories.
> Review [DSH's session log settings](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/session/session-log-deepseek/README.md) before using the official DeepSeek API. Its default configuration allows session log uploads.

## Commands

Use a second host terminal for session management. Save agent work before stopping or restarting.

| Command | Effect |
| --- | --- |
| `herdr-box` or `herdr-box run` | Start in the current directory |
| `herdr-box --network tunnel` or `herdr-box --network proxy` | Select the network for this launch and its restarts |
| `herdr-box --config ~/.config/herdr-box/work.toml` | Start with another configuration |
| `herdr-box list` | Show projects, profiles, containers and control status |
| `herdr-box logs` | Show the last 100 gateway log lines for the current project and profile |
| `herdr-box restart` | Reload the original config and recreate the container in its terminal |
| `herdr-box stop` | Ask the current project’s Herdr server to shut down |
| `herdr-box restart --all` | Restart all managed sessions for this user |
| `herdr-box stop --all` | Stop all managed sessions for this user |
| `herdr-box build` | Build the image using Podman’s layer cache. Profile setup runs on launch |

Without `--all`, the current directory and selected profile identify the session. Pass the same `--config` if you use a custom profile. A second launch of the same pair is blocked. Different projects can run concurrently.

The launcher waits up to 10 seconds for a graceful shutdown. A timeout leaves the container running. The `restart` command waits up to 90 seconds for a reply. If a build or setup takes longer, check the original terminal for progress and prompts before retrying.

| What changed | How to apply it |
| --- | --- |
| Plugin versions, MCP lists, `[setup]` recipes or other config settings | `herdr-box restart` reloads the config. Answer any prompts in the original terminal |
| Launcher update or a newly exported MCP secret | Save your work, then run `herdr-box stop && herdr-box` in the shell with the new environment |
| Network selected with `--network` | Stop the session and launch it with the new flag |

A restart keeps the original launcher process and its environment. If you use a custom profile, pass the same `--config` to both commands.

## Configuration

The installer creates `$XDG_CONFIG_HOME/herdr-box/config.toml` (default `~/.config/herdr-box/config.toml`) with mode `0600`. See the [complete configuration](config.example.toml) for the image recipes. Edit the top-level settings **above** `[install]`.

```toml
profile = "~/.local/share/herdr-box/profile"
network = "proxy"
proxy = "socks5://127.0.0.1:3128"
direct_allow = []
clipboard = "manual"
command = ["herdr"]
shell = "bash"
packages = []
```

### Shell and extra software

**Fresh installs use Bash.** The default build skips both `simple-sexy-zsh` and `snippets-fzf.sh`. Updating herdr-box preserves your existing shell and install recipes.

For plain Zsh, set `shell = "zsh"` above `[install]` to install Zsh and select it through `SHELL`. An explicit Herdr `default_shell` takes precedence. Keep `command = ["herdr"]` to start the multiplexer.

Choose where to install a tool based on what its installer needs. The launcher runs these stages in order.

| Setting | When and how it runs | Use it for |
| --- | --- | --- |
| `[install]` | Image build, root, `/bin/sh` | System tools and global npm packages |
| `packages` | Image build, root, apt | Extra Debian packages such as `fzf` or `jq` |
| `[install_user]` | Image build, `node`, Bash | Unattended installs under `~`, shell files and cloned repositories |
| `[setup]` | Container startup, `node`, Bash, once per profile and recipe version | Interactive installers and files in `~/.config` |

Build steps use Podman networking outside the runtime gateway. They have no project, profile or interactive terminal. **The profile hides anything built under `~/.config`.** Put binaries in the image and create their profile settings in [interactive setup](#interactive-profile-setup).

Each `[install_user]` and `[setup]` recipe starts in `/home/node` in a separate Bash process with `-e` and `pipefail`, even when the pane shell is Zsh. Keep related commands in one multiline string. Changing a build recipe selects a new image on the next launch. Pin remote sources for reproducible builds.

For example, edit the existing top-level keys and add the user table after your system recipes.

```toml
shell = "zsh"
packages = ["fzf", "unzip"]

[install_user]
tools = "mkdir -p ~/.local/bin"
shortcuts = '''
cd ~
echo 'alias ll="ls -alF"' >> .zshrc
'''
```

#### Enable the optional Zsh setup

The [example config](config.example.toml) has commented recipes for [simple-sexy-zsh](https://github.com/iskrantxusa/simple-sexy-zsh) and [snippets-fzf.sh](https://github.com/iskrantxusa/snippets-fzf.sh). To enable both, edit `~/.config/herdr-box/config.toml` on the host.

1. Set `shell = "zsh"` above `[install]`.
2. Replace `packages = []` with the full package list from the comment below it. Keep only one active `packages` key.
3. Uncomment the block from `[install_user]` through the closing triple quotes of `snippets`. If you already have that table, add only the two recipes. Run `sexy_zsh` first so Zsh loads the snippets key bindings.
4. Save your work and run `herdr-box restart` from the project directory. If you also updated the launcher, use `herdr-box stop && herdr-box` instead. The next launch builds the new image automatically.

In a new pane, run `echo "$0"` to check the shell and `ssz-theme list` to see available themes. Press **Ctrl+R** to search snippets. The example stores the theme selection in `<profile>/starship.toml` and snippets in `<profile>/_snippets.txt`. Select a Nerd Font in your **host terminal** for prompt icons.

### Interactive profile setup

Add `[setup]` to the host config and start `herdr-box` from a terminal. After the gateway and agent extensions are ready, the launcher runs the recipes in declaration order before opening Herdr. For example, ask once for the initial branch name for new Git repositories.

```toml
[setup]
git-defaults = '''
read -rp "Initial Git branch [main]: " branch
mkdir -p ~/.config/git
git config --file ~/.config/git/config init.defaultBranch "${branch:-main}"
'''
```

Check the result in a pane with `git config --get init.defaultBranch`. For unattended launches, use a noninteractive installer option such as `--yes` if the tool supports it.

- **Reuse.** Projects sharing a profile run setup one at a time. Each successful recipe is tracked by name and script content. Names accept 1–64 ASCII letters, digits, underscores or hyphens.
- **Rerun.** Edit the script or delete its marker on the host, for example `<profile>/herdr-box/setup-git-defaults`. The next launch runs it without rebuilding the image. Rebuilding the image alone keeps the marker.
- **Recovery.** A failed recipe stops startup. Fix the problem and run `herdr-box` again. The failed recipe starts from the beginning, so make it safe to repeat. Removing a recipe leaves the files it created in the profile.

> [!WARNING]
> Setup scripts have write access to the project and profile and use the runtime proxy or tunnel. Review scripts before enabling them and keep secrets out of recipes. Save persistent user files in `~/.config` or `$XDG_DATA_HOME` (`~/.config/data`). Changes elsewhere in the container home disappear on exit.

<details>
<summary>Example: Neovim with language servers on Linux x86-64</summary>

This optional [neovim-code](https://github.com/iskrantxusa/neovim-code/tree/2351a3837a0114deecef2dac96fd18272626b0f5) recipe installs Neovim in the image and downloads plugins and language servers into the profile on first launch. Back up any existing Neovim configuration first. The installer moves an existing configuration aside and creates a link to the checkout in the image.

Merge the packages into the existing top-level list. Add each recipe to its matching table, creating the table only if missing. Keep the existing `[install]` recipes.

```toml
packages = ["ca-certificates", "curl", "fzf", "unzip", "pipx", "shellcheck", "yamllint", "ansible-core", "ansible-lint"]

[install_user]
neovim-code = '''
curl -fsSL --retry 3 https://github.com/neovim/neovim/releases/download/v0.11.5/nvim-linux-x86_64.tar.gz -o nvim.tar.gz
echo 'b2f91117be5b5ea39edd7297156dc2a4a8df4add6c95a90809a8df19e7ab6f52  nvim.tar.gz' | sha256sum -c -
tar -xzf nvim.tar.gz
rm nvim.tar.gz
mkdir -p ~/.local/bin
ln -s ~/nvim-linux-x86_64/bin/nvim ~/.local/bin/nvim
git clone --no-checkout https://github.com/iskrantxusa/neovim-code.git ~/neovim-code
git -C ~/neovim-code checkout --detach 2351a3837a0114deecef2dac96fd18272626b0f5
'''

[setup]
neovim-code = '''
cd ~/neovim-code
./install.sh --yes
'''
```

Remove `--yes` to confirm installation interactively. In a Herdr pane, run `~/neovim-code/install.sh --check` or open `nvim` and run `:DevOpsHealth`. The recipe includes the Terraform language server. The Terraform CLI is optional.

</details>

### Upgrading an existing profile

Close sessions using the profile and back up `<profile>/data/opencode` before the first OpenCode 2 launch. Version 2 can migrate the session database. Avoid running version 1 against the migrated database.

Update the launcher and replace the old `opencode-ai` recipe under `[install]` with the `opencode` line from [the example](config.example.toml). The new package is `@opencode/cli@2`. Copy the `dsh` and `pi` lines if missing. Start `herdr-box` again and check `opencode --version` in a pane.

DSH stores its settings in `<profile>/dsh` and Pi uses `<profile>/pi/agent`.

### Plugins, skills and MCP

Define each source once, then select it by name for each agent. New installations include [Ponytail](https://github.com/DietrichGebert/ponytail) and [OpenSpec](https://github.com/Fission-AI/OpenSpec) for all four agents. MCP starts with no servers. To opt in on an existing installation, copy the `[plugins.*]` and `[agents.*]` tables from [config.example.toml](config.example.toml). Stop and launch existing sessions once after updating the launcher.

| Agent | Ponytail | OpenSpec | MCP configuration |
| --- | --- | --- | --- |
| Codex | Local marketplace plugin. Review hooks in `/hooks` | CLI and skills | Managed section in Codex TOML |
| OpenCode 2 | Server plugin | CLI and skills | Additional file via `OPENCODE_CONFIG` |
| Pi | Pi package | CLI and skills | User `mcp.json` |
| DSH | Skills only | CLI and skills | Headless profile patch |

#### Choose plugins per agent

These entries from the default config show how GitHub and npm sources map to an agent. Edit existing tables in place. TOML rejects duplicate table headers.

```toml
[plugins.ponytail]
source = "github:DietrichGebert/ponytail"
version = "5.4.0"

[plugins.openspec]
source = "npm:@fission-ai/openspec"
version = "2.3.0"

[agents.pi]
plugins = ["ponytail", "openspec"]
mcp = []
```

To keep only OpenSpec in Pi, change its list to `plugins = ["openspec"]`. The other agents keep their selections. The OpenSpec CLI is available throughout the container if any agent selects it. Each agent has its own skill list.

Numeric GitHub versions select tags with a `v` prefix. Other tags are used verbatim. Pin an exact version for npm. Use the plugin’s native name for Codex. The launcher recognizes Codex manifests, OpenCode 2 plugin directories, Pi packages and portable `skills/<name>/SKILL.md` bundles. GitHub releases must be ready to run. The package installer skips npm lifecycle scripts.

#### Connect MCP servers

To give Codex two servers, edit its existing table and add the server definitions. Use commands and addresses reachable **inside the container**.

```toml
[agents.codex]
plugins = ["ponytail", "openspec"]
mcp = ["local", "docs"]

[mcp.local]
command = ["node", "/workspace/server.js"]
# env = ["HERDR_MCP_KEY"]

[mcp.docs]
url = "https://example.com/mcp"
# bearer_token_env = "HERDR_MCP_TOKEN"
```

Replace the example endpoints with your own. To share a server with another agent, add its name to that agent’s `mcp` list.

- **stdio** starts the configured command when the client connects. For an npm server, use `command = ["npx", "-y", "package@version"]` with a trusted package. The client runs this separately from plugin installation.
- **Streamable HTTP** connects to the configured URL. Use HTTPS for remote services that require a token.

> [!WARNING]
> Only install code you trust with your project and profile. For credentials, uncomment the relevant `env` or `bearer_token_env` line and export the named variable on the host before launch. Names must start with `HERDR_MCP_` and contain only uppercase letters, digits and underscores. **Every agent in the session can read forwarded values.** Use separate profiles for separate trust boundaries.

#### Apply and verify changes

Run `herdr-box restart` from the project directory on the host after editing the config. Extension changes do not require an image rebuild. Check the result in a Herdr pane.

| Agent | Inspect plugins or skills | Inspect MCP |
| --- | --- | --- |
| Codex | `codex plugin list` | `codex mcp list` |
| OpenCode 2 | `opencode plugin list` | `opencode mcp list` |
| Pi | `pi list` | `pi mcp list` |
| DSH | `ls "$DSH_HOME/skills"` | `dsh headless --dump-config` |

OpenCode can take a few seconds to populate its lists. DSH shows configuration only. Run `openspec --version` to check the CLI. Extension sync leaves your project untouched. Run `openspec init` only if you want to initialize the project.

- **Updates** use the cached package until you change its source or version. Projects sharing a profile share these settings and run setup one at a time.
- **Removal** requires keeping the agent table and setting `plugins = []` and `mcp = []`. Omitting the table skips synchronization for that agent. Keep manual settings outside managed sections and use distinct MCP names.
- **Setup failures** stop the launch before Herdr starts. Check the error in the original terminal, correct the config or restore connectivity, then launch again.

### What persists

| Data | Host location |
| --- | --- |
| Project edits | The directory where you launched herdr-box |
| Agent credentials, settings and history | The configured `profile`, shared across projects that select it |
| Downloaded extension packages | `<profile>/herdr-box/packages` |
| Successful setup markers | `<profile>/herdr-box/setup-<name>` |
| Herdr layout, config and server sockets | `~/.local/state/herdr-box/projects/<id>/herdr` (respects `XDG_STATE_HOME`) |

The project ID uses the resolved project and profile paths. On first launch, only `herdr/config.toml` is copied from the shared profile into the project’s Herdr state. Closing the terminal removes the container. Files outside persistent mounts are disposable.

## Networking

The runtime container starts with `--network=none`. The host runs sing-box and places a TUN interface in the container’s network namespace. Agents use ordinary sockets and local DNS. The launcher removes standard proxy environment variables. A generated resolver file is mounted read-only.

To inspect proxy or tunnel errors, run `herdr-box logs` from the project directory in a second host terminal. The gateway writes to a private `gateway.log` outside the container. Stopping or restarting the session removes the log. If gateway startup fails, the launcher prints up to 10 recent lines before cleanup. For sessions started with an older launcher, stop and launch again once to enable logging.

### Proxy

| Proxy | Runtime traffic |
| --- | --- |
| `socks5://host:port` | TCP and UDP when the proxy supports UDP ASSOCIATE |
| `http://host:port` or `https://host:port` | TCP via CONNECT. Ordinary proxied UDP is blocked |

### Host tunnel

Choose the IPv4 address **assigned to the tunnel on the host**. For example, if `ip -4 addr show dev tun0` shows `10.8.0.2/24`, set these top-level keys in the config.

```toml
network = "tunnel"
tunnel_ip = "10.8.0.2"
```

The host must already route traffic from this address through the tunnel. Check with `ip -4 route get 1.1.1.1 from 10.8.0.2`. The launcher checks the device and route, then binds outgoing IPv4 sockets to both the address and the interface. It does not create a VPN or change host routes. External IPv6 is blocked in this mode.

Keep the `proxy` line to switch back with `herdr-box --network proxy`. Without a CLI override, `network` selects the mode and defaults to `"proxy"`. If the tunnel is unavailable, the launcher refuses to start in tunnel mode. If it goes down, ordinary traffic cannot fall back to another interface or the proxy. Restart the session after reconnecting.

### DNS and direct exceptions

External DNS uses DNS over HTTPS through the selected route. The host resolves the proxy hostname and explicit direct domain exceptions. Private, special-use and locally connected subnets are blocked by default. Restart after changing networks or VPNs.

To allow specific direct destinations, edit the existing setting. Each exception permits TCP and UDP for one exact address and port.

```toml
direct_allow = ["git.internal.example:22", "192.168.10.8:443", "[fd00::8]:443"]
```

> [!WARNING]
> A loopback exception exposes that **host port** to the agents. Direct exceptions bypass both modes and can still work during an outage. Image builds and the host-side herdr-box installer use networking outside the runtime policy. Only use trusted recipes, Podman defaults and OCI hooks.

## Clipboard

Interactive X11 sessions use a separate Xvfb display inside the container. Text and PNG transfers are limited to 16 MiB. Without a terminal or `DISPLAY`, the bridge is disabled.

| Mode | Behavior |
| --- | --- |
| `manual` (default) | Select text in Herdr, then press **Alt+C** to copy to the host. **Alt+V** pastes into the active pane. **Super+C/V** also work on supported terminals. |
| `shared` | Synchronize in both directions, starting with the host clipboard. Sync alone does not type into a pane. |
| `off` | Disable the bridge and its shortcuts |

PNG paste sends **Ctrl+V** to the application, which must support image paste. If the desktop intercepts Super, use Alt.

> [!CAUTION]
> In shared mode, every agent can read and replace your host clipboard, including passwords and API keys you copy.

## Tests

Run from a checkout. Integration tests need a working rootless Podman setup and sing-box on `PATH`. The clipboard test also requires Xvfb on the host and uses a separate display.

```sh
python3 -B -m unittest discover -s tests
unshare -Urn python3 tests/gateway.py "$(command -v sing-box)"
unshare -Urn python3 tests/tunnel.py "$(command -v sing-box)"
python3 tests/podman.py
python3 tests/clipboard.py
python3 tests/control.py
# Downloads extensions through the example proxy. Pass a host tunnel IPv4 as the first argument to use it instead.
python3 tests/extensions.py
```
