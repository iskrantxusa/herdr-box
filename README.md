<div align="center">

# herdr-box

**Run a team of coding agents from a single project directory on Linux.**

[Install](#install) · [WSL 2](#wsl-2) · [AI agents](#install-with-an-ai-agent) · [First session](#first-session) · [Commands](#commands) · [Configuration](#configuration) · [Shell](#shell-and-extra-software) · [Interactive setup](#interactive-profile-setup) · [Plugins & MCP](#plugins-skills-and-mcp) · [Networking](#networking) · [Clipboard](#clipboard) · [Tests](#tests)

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

Start with Linux or [WSL 2](#wsl-2) and Python 3.11+ at `/usr/bin/python3`. Run the installer as your regular user. It checks [host dependencies](#prerequisites) and asks before installing system packages.

### One-line install

The [bootstrap script](install.sh) uses curl and tar to download and unpack the current `main` archive, then runs the [Python installer](install.py). If curl or tar is missing, use the Git method below.

```sh
curl -fsSL https://raw.githubusercontent.com/iskrantxusa/herdr-box/main/install.sh | sh && export PATH="$HOME/.local/bin:$PATH"
```

### Install from a Git clone

With Git installed, clone the repository and run the installer from its root.

```sh
git clone https://github.com/iskrantxusa/herdr-box.git
cd herdr-box
./install.py
export PATH="$HOME/.local/bin:$PATH"
```

### Install with an AI agent

Give your coding agent this prompt on the Linux host.

> Install and configure herdr-box from https://github.com/iskrantxusa/herdr-box following the repository's [AGENTS.md](AGENTS.md). Ask me before installing system packages or changing network settings.

In a checkout, an agent that reads `AGENTS.md` can also handle “Install herdr-box” and suggest it for isolated coding sessions.

### First install and updates

Both methods install the launcher and its host, clipboard and extension helpers in `~/.local/bin`. To keep that directory on your search path in new terminals, add the `export` command to your shell profile.

When creating a config, the installer asks separately about [Ponytail and OpenSpec](#plugins-skills-and-mcp). Each prompt has its own **60-second timeout**. Type `y` or `yes` and press Enter to enable that plugin for all four agents. Press Enter to skip it. A timeout leaves that plugin commented out. Without an interactive terminal, both prompts are skipped and both plugins stay disabled.

The installer reuses a compatible sing-box 1.14.x with gVisor or downloads sing-box 1.14.8 and verifies its SHA-256 checksum. Automatic gateway downloads support x86-64 and ARM64.

To update, rerun the one-line command or run `git pull --ff-only && ./install.py` from your clone. Both methods preserve your existing configuration.

### Repair a broken launcher

If local edits broke the launcher or one of its helpers, run this from any directory on the host as your regular user. It replaces the installed scripts with the published `main` versions. Save any edits you want to keep first. Press Enter at the final menu.

```sh
curl -fsSL https://raw.githubusercontent.com/iskrantxusa/herdr-box/main/install.sh | sh
~/.local/bin/herdr-box --help
~/.local/bin/herdr-box doctor
```

Reinstallation preserves your config, profile and images. If `--help` works but `doctor` reports a TOML error, fix the indicated line in `${XDG_CONFIG_HOME:-$HOME/.config}/herdr-box/config.toml`. You can also choose **2** at the final menu to open the editor. Save your work and exit any old sessions before starting the new launcher.

### Finish setup

The installer reports five stages and prints **Installation complete** with the config path. In a terminal, choose what to do next. This menu also appears on updates.

| Key | Action |
| --- | --- |
| `1` | Choose a proxy or tunnel, clipboard mode, Bash or Zsh and extra container packages. Press Enter to keep a setting. Confirm before saving, or press Ctrl+C to cancel. |
| `2` | Open the host config in `$VISUAL`, `$EDITOR` or an available terminal editor. Use this for proxy credentials and custom recipes. The installer checks TOML syntax when the editor exits. |
| Enter | Finish without further changes. This is the default after 60 seconds or without a terminal. |

The wizard checks the address format. The launcher checks the tunnel interface and route at startup.

An orange bar shows progress during downloads, builds and agent updates. Each solid block marks a finished step. The animated dots in the next cell show that work is still in progress. Each build recipe and plugin gets its own stage. Interactive setup scripts and host package managers keep their own prompts and progress displays. Set `NO_COLOR=1` to disable animation and color. Redirected stderr and `TERM=dumb` also produce plain output.

### Prerequisites

The installer checks for Podman, `newuidmap`, `newgidmap`, `ip`, `nsenter`, curl and tar. It detects optional [clipboard tools](#clipboard) for Wayland or X11.

| Host | Package command offered for missing tools |
| --- | --- |
| Debian, Ubuntu, Linux Mint | `sudo apt install …` |
| Fedora | `sudo dnf install …` |
| Arch Linux | `sudo pacman -S --needed …` |

Review the command in your terminal. Only an explicit yes within 60 seconds starts the package manager. Enter your password in the terminal if sudo asks. Without confirmation, sudo or a terminal, install the listed dependencies manually. On other distributions, use your own package manager. Rerun the installer if required commands are missing.

Missing clipboard tools do not block installation. A new config starts with `clipboard = "off"` in that case. Once the tools are available, set `clipboard = "manual"` to enable shortcuts. Updates leave existing settings unchanged.

The installer checks that `XDG_RUNTIME_DIR` belongs to your user and is writable, that `/dev/net/tun` is accessible for reading and writing, and that rootless Podman can map UID and GID 1000. If these checks fail, log in as a regular user and check `podman unshare id`. Ask your administrator about TUN access or subordinate UID/GID ranges if needed. The installer does not change kernel settings or account mappings.

Before the first session, start a proxy (default SOCKS5 at `127.0.0.1:3128`) or configure an existing [host tunnel](#host-tunnel).

<details>
<summary>Debian 12 / Ubuntu 24.04 package example</summary>

```sh
sudo apt install podman uidmap python3 curl tar iproute2 util-linux
# Optional clipboard support. Pick the line for your desktop.
sudo apt install tmux wl-clipboard        # Wayland
sudo apt install tmux xclip python3-xlib  # X11
podman unshare id
```

</details>

### Check and repair an installation

```sh
herdr-box doctor
herdr-box doctor --fix
```

`doctor` checks dependencies, rootless Podman, UID/GID mappings, TUN and sing-box. It then asks `1.1.1.1` for the IPv4 address of `example.com` over HTTPS through the selected proxy or tunnel. It runs without a container, leaves your config alone and exits with a nonzero status on failure. Use `--config PATH` or `--network proxy` / `--network tunnel` to test another route.

`--fix` asks before installing missing packages or downloading a verified sing-box binary. It leaves existing binaries in place. Interactive launches and builds also offer to install missing system tools. Restarts and unattended launches never prompt for sudo.

### WSL 2

Run either [installation method](#install) **in the Linux terminal of an existing WSL 2 distribution**, for example Ubuntu 24.04. Use local Linux Podman. Check your distribution with `wsl.exe -l -v`. WSL 1 lacks the required Linux kernel features.

Edit the existing network settings in `~/.config/herdr-box/config.toml`, then run `herdr-box doctor` in WSL.

| Where the service runs | Settings |
| --- | --- |
| Proxy inside WSL | `network = "proxy"` and `proxy = "socks5://127.0.0.1:3128"` |
| Proxy on Windows | `network = "proxy"` and `proxy = "socks5://windows.wsl.invalid:3128"`. Change the scheme and port as needed. |
| VPN with a tunnel interface visible in WSL | Use [tunnel mode](#host-tunnel) with the VPN address shown by `ip -4 addr`. |
| VPN visible only to Windows | Use the Windows proxy setting above. Configure the proxy on Windows to use only the VPN and stop forwarding when the VPN disconnects. WSL cannot enforce this on Windows. |

`windows.wsl.invalid` is a launcher shortcut. The launcher checks `wslinfo --networking-mode` at each start. In [mirrored mode](https://learn.microsoft.com/en-us/windows/wsl/networking#mirrored-mode-networking) it uses `127.0.0.1`. In [NAT mode](https://learn.microsoft.com/en-us/windows/wsl/networking#default-networking-mode-nat) it uses the private IPv4 gateway on `eth0`. A Windows proxy listening only on loopback is unreachable over NAT. Bind it to the WSL-facing address and limit firewall access to WSL. If discovery fails, set the reachable proxy address explicitly. The launcher never falls back to a direct connection.

Keep the project, profile and container storage on the [Linux filesystem](https://learn.microsoft.com/en-us/windows/wsl/filesystems#file-storage-and-performance-across-file-systems), for example under `~/projects`. The clipboard bridge detects Wayland or X11 under [WSLg](https://learn.microsoft.com/en-us/windows/wsl/tutorials/gui-apps). Without a display the terminal still works.

If `XDG_RUNTIME_DIR` is unset, herdr-box uses a private `/run/user/<uid>` or creates `/tmp/herdr-box-<uid>` with mode `0700`. If Podman fails and systemd is inactive, follow Microsoft's [systemd guide](https://learn.microsoft.com/en-us/windows/wsl/systemd). The installer leaves Windows settings and `/etc/wsl.conf` untouched.

## First session

Start your proxy or configure a [host tunnel](#host-tunnel) in `~/.config/herdr-box/config.toml`. Then choose a project.

```sh
cd ~/projects/my-app
herdr-box
```

The first launch uses Podman’s build network to download the image dependencies and selected agent plugins. At startup, herdr-box activates the bundled plugins locally. Open a shell pane in Herdr and run `pwd` to see `/workspace`. Use the agent’s supported device sign-in or API key flow inside the container.

| Agent | Run in a Herdr pane |
| --- | --- |
| Codex | `codex` |
| OpenCode 2 | `opencode` |
| DeepSeek Harness (DSH) | `dsh headless "Summarize this project"` |
| Pi | `pi` |

The `codex` recipe under `[install]` automatically includes `bubblewrap` in the container image. Check it in a pane with `bwrap --version` and `codex sandbox -- /bin/echo OK`.

The launcher installs Herdr’s Pi extension when missing and preserves an existing copy. Run `herdr integration status` to check it. DSH runs as a standalone CLI. Use `dsh headless --help` for options. The launcher does not publish its web interface to the host.

> [!IMPORTANT]
> Agents can edit the project **on the host** and read everything in the mounted profile, including credentials, history and existing Unix sockets. Give each trust boundary its own profile. Keep the launcher, configuration and private keys outside both mounted directories.
> Review [DSH's session log settings](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/session/session-log-deepseek/README.md) before using the official DeepSeek API. Its default configuration allows session log uploads.

## Commands

Run `herdr-box --help` for the command list, compatible flags and examples. Use `herdr-box update --help` or `herdr-box help update` for one command. A green ✓ marks a valid example and a red × marks a conflicting combination. The symbols remain visible in plain text when you redirect output or set `NO_COLOR=1`.

Use a second host terminal for session management. Save agent work before stopping or restarting.

| Command | Effect |
| --- | --- |
| `herdr-box` or `herdr-box run` | Start in the current directory |
| `herdr-box -v` or `herdr-box --verbose` | Print startup details and show recent session diagnostics after exit |
| `herdr-box doctor` | Check the host and test DNS through the configured network |
| `herdr-box doctor --fix` | Offer to install missing dependencies and repeat the checks |
| `herdr-box --network tunnel` or `herdr-box --network proxy` | Select the network for this launch and its restarts |
| `herdr-box --config ~/.config/herdr-box/work.toml` | Start with another configuration |
| `herdr-box list` | Show projects, profiles, containers and control status |
| `herdr-box logs` | Show the last 100 gateway and clipboard log lines for the current project and profile |
| `herdr-box restart` | Reload the original config and recreate the container in its terminal |
| `herdr-box stop` | Ask the current project’s Herdr server to shut down |
| `herdr-box restart --all` | Restart all managed sessions for this user |
| `herdr-box stop --all` | Stop all managed sessions for this user |
| `herdr-box cache` | Show local images, retention reasons and estimated reclaimable space |
| `herdr-box clean --dry-run` | Preview the same selection without deleting anything |
| `herdr-box clean` | Review and confirm removal of old herdr-box images |
| `herdr-box update codex` | Refresh one agent in the local image. Also accepts `opencode`, `pi` and `dsh` |
| `herdr-box update --all` | Refresh all eligible agent packages in the selected image |
| `herdr-box build` | Build the image using Podman’s layer cache. Profile setup runs on launch |

Use `herdr-box doctor -v` to check clipboard tool selection and DNS errors. Use `herdr-box build -v` or `herdr-box update --all -v` to stream build output to stderr. During a session, use `herdr-box logs` in a second terminal to keep the Herdr interface clear. Review logs before sharing them. Custom scripts can print sensitive data.

For session management without `--all`, the current directory and selected profile identify the session. Pass the same `--config` if you use a custom profile. A second launch of the same pair is blocked. Different projects can run concurrently.

The launcher waits up to 10 seconds for a graceful shutdown. A timeout leaves the container running. The `restart` command waits up to 90 seconds for a reply. If a build or setup takes longer, check the original terminal for progress and prompts before retrying.

| What changed | How to apply it |
| --- | --- |
| Plugin versions, MCP lists, `[setup]` recipes or other config settings | `herdr-box restart` reloads the config. Answer any prompts in the original terminal |
| Launcher update or a newly exported MCP secret | Save your work, then run `herdr-box stop && herdr-box` in the shell with the new environment |
| Network selected with `--network` | Stop the session and launch it with the new flag |

A restart keeps the original launcher process and its environment. If you use a custom profile, pass the same `--config` to both commands.

### Image cleanup

Successful builds and agent updates automatically remove old local herdr-box images. The defaults also apply to existing configs. To disable automatic removal, set `enabled = false` in this table. Manual cleanup still works.

```toml
[cleanup]
enabled = true
keep_images = 2
```

The two newest tagged builds are kept by default. Images used by running, stopped or external containers, images with multiple tags and builds matching the selected config or other TOML configs in its directory or the default config directory are protected. Keep additional configs in those directories for automatic discovery. An update replaces a tag in place, so the retention count refers to distinct builds and does not guarantee rollback of every package update.

Image sizes include shared layers. The preview counts common layers once and excludes layers needed by retained images. Podman may also release extra copies for user namespace mappings that the preview cannot see. Actual space is measured as the change in free space on the Podman filesystem. Cleanup leaves volumes, profiles and projects untouched.

Standard Codex installs clear the npm cache in the installation layer. For OpenCode 2 the stock recipe lets its installer select the native binary and verifies it with `opencode --version`. Existing cached images pick up these optimizations on rebuild.

### Update agents

Run `herdr-box update codex` on the host. Global npm packages belong to root in the image. An in-pane npm update as `node` can fail with `EACCES`. New builds and updates disable Codex startup update checks in the image unless a system config already exists. Personal settings can override the default.

The command uses the selected config and Podman build network, without mounting a project or profile. It prints versions before and after each update and publishes the local image tag only on success. A missing image requires an initial build. All projects using the same image recipe pick up the change at their next launch. Save work and run `herdr-box restart` in a second terminal to switch an active project.

The standard recipes track Codex and OpenCode 2.x. Exact versions such as the default Pi and DSH versions are skipped. To change a pin or a custom recipe, edit `[install]` and rebuild. A separate `herdr-box build` may reuse older cached versions. Run `update` again to refresh them.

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
packages = [
    "ca-certificates", "curl", "fontconfig", "fzf", "git", "unzip",
    "zsh-autosuggestions", "zsh-syntax-highlighting", "pipx",
    "shellcheck", "yamllint", "ansible-core", "ansible-lint",
]
```

### Shell and extra software

**Fresh installs use Bash.** The default package list includes shell tools, linters and Ansible. Set `packages = []` to skip these extras. The `simple-sexy-zsh` and `neovim-code` recipes remain optional. Updates preserve your existing package list, shell and install recipes.

In the setup wizard, **keep** leaves the package list unchanged. **full** adds missing packages from the list above. **minimal** removes those names and keeps other custom packages. Choose **full** for the optional Zsh and Neovim recipes.

For plain Zsh, set `shell = "zsh"` above `[install]` to install Zsh and select it through `SHELL`. An explicit Herdr `default_shell` takes precedence. Keep `command = ["herdr"]` to start the multiplexer.

New containers use `C.UTF-8` for Bash, Zsh and Herdr. If Cyrillic input appears as `<ffffffff>` in an older pane, run `export LANG=C.UTF-8 LC_CTYPE=C.UTF-8` there. Verify with `locale charmap`, which should print `UTF-8`. Relaunch with the updated launcher for a permanent fix. Existing images work without a rebuild.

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

#### Enable Zsh and Neovim

The [example config](config.example.toml) includes commented recipes for [simple-sexy-zsh](https://github.com/iskrantxusa/simple-sexy-zsh) and [neovim-code](https://github.com/iskrantxusa/neovim-code/tree/2351a3837a0114deecef2dac96fd18272626b0f5). The Neovim download targets **Linux x86-64**. Back up any existing `<profile>/nvim` first. The installer moves it aside and links the profile to the configuration in the image.

Edit `~/.config/herdr-box/config.toml` on the host. If you have an older config, copy the relevant entries from the example. Keep one copy of each table header.

1. Set `shell = "zsh"` above `[install]`. If you have an older or customized config, add any missing packages from the [default list](#configuration).
2. Uncomment `[install_user]` and both recipes, `sexy_zsh` and `neovim-code`. They install Zsh customizations and Neovim in the image and clone the editor configuration.
3. Uncomment `[setup]` and its `neovim-code` recipe. It downloads plugins and language servers through the runtime gateway on first launch. Remove `--yes` if you want to confirm installation interactively.
4. Run `herdr-box` from the project directory. For an active session, save your work and run `herdr-box restart`. If you also updated the launcher, run `herdr-box stop && herdr-box` instead.

- **Zsh** — Run `ssz-theme list` in a new pane. The selected theme persists in `<profile>/starship.toml`. Choose a Nerd Font in your **host terminal** for prompt icons.
- **Neovim** — Run `~/neovim-code/install.sh --check` or open `nvim` and run `:DevOpsHealth`. The Terraform language server is included. The Terraform CLI is optional.

### Interactive profile setup

Add recipes to the `[setup]` table in the host config and start `herdr-box` from a terminal. After the gateway and agent extensions are ready, the launcher runs the recipes in declaration order before opening Herdr. For example, ask once for the initial branch name for new Git repositories.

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

### Upgrading an existing profile

Close sessions using the profile and back up `<profile>/data/opencode` before the first OpenCode 2 launch. Version 2 can migrate the session database. Avoid running version 1 against the migrated database.

Update the launcher and replace the old `opencode-ai` recipe under `[install]` with the `opencode` line from [the example](config.example.toml). The new package is `@opencode/cli@2`. Copy the `dsh` and `pi` lines if missing. Start `herdr-box` again and check `opencode --version` in a pane.

DSH stores its settings in `<profile>/dsh` and Pi uses `<profile>/pi/agent`.

### Plugins, skills and MCP

[Ponytail](https://github.com/DietrichGebert/ponytail) and [OpenSpec](https://github.com/Fission-AI/OpenSpec) are optional. The installer asks only when creating a new config. Updates preserve your choices. MCP starts with no servers.

| Agent | Ponytail | OpenSpec | MCP configuration |
| --- | --- | --- | --- |
| Codex | Local marketplace plugin. Review hooks in `/hooks` | CLI and skills | Managed section in Codex TOML |
| OpenCode 2 | Server plugin | CLI and skills | Additional file via `OPENCODE_CONFIG` |
| Pi | Pi package | CLI and skills | User `mcp.json` |
| DSH | Skills only | CLI and skills | Headless profile patch |

#### Choose plugins per agent

To enable a plugin later, uncomment its `[plugins.*]` table, including `source` and `version`. Uncomment the desired `[agents.*]` tables and keep only enabled names in each `plugins` list. If the tables are missing, copy them from [config.example.toml](config.example.toml). Edit existing tables in place. TOML rejects duplicate table headers.

This example enables both plugins for Pi.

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

To keep only OpenSpec in Pi, change its list to `plugins = ["openspec"]`. The other agents keep their selections. Each agent has its own skill list.

Selecting OpenSpec for any agent bundles the CLI from the pinned `@fission-ai/openspec` npm package. The launcher makes it available at `/usr/local/bin/openspec` for all agents and login shells. No separate install script is needed. An existing CLI on the image’s search path takes precedence.

Numeric GitHub versions select tags with a `v` prefix. Other tags are used verbatim. Pin an exact version for npm. Use the plugin’s native name for Codex. The launcher recognizes Codex manifests, OpenCode 2 plugin directories, Pi packages and portable `skills/<name>/SKILL.md` bundles. GitHub releases must be ready to run. The package installer skips npm lifecycle scripts.

#### Connect MCP servers

To give Codex two servers, enable its agent table and add the server definitions. Keep your existing `plugins` list if you already use plugins. Use commands and addresses reachable **inside the container**.

```toml
[agents.codex]
plugins = []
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

Run `herdr-box restart` from the project directory on the host after editing the config. Changing the set of selected sources or versions automatically selects or builds a matching image. Reassigning the same packages to other agents and editing MCP settings reuse the image. After updating the launcher, use `herdr-box stop && herdr-box` once so the new launcher manages the session. Check the result in a Herdr pane.

| Agent | Inspect plugins or skills | Inspect MCP |
| --- | --- | --- |
| Codex | `codex plugin list` | `codex mcp list` |
| OpenCode 2 | `opencode plugin list` | `opencode mcp list` |
| Pi | `pi list` | `pi mcp list` |
| DSH | `ls "$DSH_HOME/skills"` | `dsh headless --dump-config` |

OpenCode can take a few seconds to populate its lists. DSH shows configuration only. Run `openspec --version` to check the CLI. Extension sync leaves your project untouched. Run `openspec init` only if you want to initialize the project.

- **Builds** download each selected GitHub or npm package into `/opt/herdr-box/packages` and generate OpenSpec skills as the unprivileged user. The build network uses Podman DNS outside the runtime gateway. Check host and build connectivity if a download fails.
- **Startup** copies missing packages from the image to the profile under a lock. Existing caches remain usable. Activation never falls back to a network download. If a bundle is missing, run `herdr-box build` with the same config. Agent requests, MCP connections and `[setup]` scripts still use the runtime gateway.
- **Removal** requires keeping the agent table and setting `plugins = []` and `mcp = []`. Omitting the table skips synchronization for that agent. Keep manual settings outside managed sections and use distinct MCP names.
- **Setup failures** stop the launch before Herdr starts. Check the error in the original terminal, correct the config or restore connectivity, then launch again.

### What persists

| Data | Host location |
| --- | --- |
| Project edits | The directory where you launched herdr-box |
| Agent credentials, settings and history | The configured `profile`, shared across projects that select it |
| Profile copies of bundled extensions | `<profile>/herdr-box/packages` |
| OpenCode favorites, recent models and variants | `<profile>/herdr-box/opencode/model.json` |
| OpenCode pinned sessions, prompt history, drafts and file usage | `~/.local/state/herdr-box/projects/<id>/herdr/opencode-state` |
| Successful setup markers | `<profile>/herdr-box/setup-<name>` |
| Herdr layout, config and server sockets | `~/.local/state/herdr-box/projects/<id>/herdr` (respects `XDG_STATE_HOME`) |

The project ID uses the resolved project and profile paths. On first launch, only `herdr/config.toml` is copied from the shared profile into the project’s Herdr state. Closing the terminal removes the container. Files outside persistent mounts are disposable.

OpenCode preferences are restored at startup and saved on normal exit, stop or restart. Projects sharing a profile merge model changes at shutdown and see other projects’ changes on their next launch. Server credentials, locks and PTY sockets stay inside each container. Forced container removal can discard unsaved changes. For a fixed default model, set `model` in `<profile>/opencode/opencode.jsonc`.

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

Keep the `proxy` line to switch back with `herdr-box --network proxy`. Without a CLI override, `network` selects the mode and defaults to `"proxy"`. If the configured tunnel interface or route is missing, an interactive launch checks DNS over the configured proxy and asks before using it for this session and its restarts. Declining, timing out or failing the check stops the launch. Explicit `--network tunnel`, unattended runs and restarts never switch automatically. The config stays unchanged. If it goes down, ordinary traffic cannot fall back to another interface or the proxy. Restart the session after reconnecting.

### DNS and direct exceptions

External DNS uses DNS over HTTPS through the selected route. The host resolves the proxy hostname and explicit direct domain exceptions. Private, special-use and locally connected subnets are blocked by default. Restart after changing networks or VPNs.

To allow specific direct destinations, edit the existing setting. Each exception permits TCP and UDP for one exact address and port.

```toml
direct_allow = ["git.internal.example:22", "192.168.10.8:443", "[fd00::8]:443"]
```

> [!WARNING]
> A loopback exception exposes that **host port** to the agents. Direct exceptions bypass both modes and can still work during an outage. Image builds and the host-side herdr-box installer use networking outside the runtime policy. Only use trusted recipes, Podman defaults and OCI hooks.

## Clipboard

The launcher uses tmux and selects the first available host clipboard tool. The container keeps its own Xvfb display and xclip. Host display sockets stay outside the container. Each transfer is limited to 16 MiB.

| Desktop | Host tools | Formats |
| --- | --- | --- |
| Wayland | `wl-clipboard` (wl-copy and wl-paste) | UTF-8 text and PNG |
| X11 or XWayland | `xclip` | UTF-8 text and PNG |
| X11 without xclip | `xsel` | UTF-8 text |

X11 also uses Python Xlib for shared mode and Super shortcuts in VTE terminals. Install missing tools with `herdr-box doctor --fix`. If an earlier install set `clipboard = "off"`, change it to `"manual"` or `"shared"` in the host config. Without an interactive terminal or display, the session starts with the bridge disabled.

| Mode | Behavior |
| --- | --- |
| `manual` (default) | Select text in Herdr, then press **Alt+C** to copy to the host. **Alt+V** pastes into the active pane. **Super+C/V** also work on supported terminals. |
| `shared` | Synchronize in both directions, starting with the host clipboard. Sync alone does not type into a pane. |
| `off` | Disable the bridge and its shortcuts |

On Wayland, shared mode uses [wl-paste --watch](https://man.archlinux.org/man/wl-clipboard.1.en). If the compositor lacks data-control support, the launcher tries XWayland and then falls back to manual shortcuts with a warning. The saved mode stays unchanged.

PNG paste sends **Ctrl+V** to the application, which must support image paste. If the desktop intercepts Super, use Alt.

> [!CAUTION]
> In shared mode, every agent can read and replace your host clipboard, including passwords and API keys you copy.

## Tests

Run from a checkout. Integration tests need a working rootless Podman setup and sing-box on `PATH`. Clipboard tests use synthetic data on an isolated Xvfb display or a headless Sway compositor. Install the matching host tools first.

```sh
python3 -B -m unittest discover -s tests
unshare -Urn python3 tests/gateway.py "$(command -v sing-box)"
unshare -Urn python3 tests/tunnel.py "$(command -v sing-box)"
python3 tests/podman.py
python3 tests/clipboard.py
python3 tests/clipboard.py --wayland
python3 tests/control.py
# Tests offline activation, then concurrent sessions. Pass a host tunnel IPv4 to override the runtime proxy.
python3 tests/extensions.py
```
