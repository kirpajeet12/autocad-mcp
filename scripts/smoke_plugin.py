"""Launch the server the way Cursor and Claude launch the installed plugins: copy the tracked
files to a fresh folder per plugin, expand ${CURSOR_PLUGIN_ROOT} in mcp.json (Cursor) or
${CLAUDE_PLUGIN_ROOT} and ${user_config.*} (with the manifest defaults) in .mcp.json (Claude),
start each over stdio and list its tools. Run with: uv run python scripts/smoke_plugin.py"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters, stdio_client

sys.path.insert(0, str(Path(__file__).parent))
from smoke_stdio import EXPECTED_TOOLS  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


def copy_plugin(dest: Path) -> None:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True)
    for name in filter(None, out.stdout.decode().split("\0")):
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, target)


# (label, MCP config, root variable, manifest with userConfig defaults)
PLUGINS = [
    ("Cursor", "mcp.json", "CURSOR_PLUGIN_ROOT", None),
    ("Claude", ".mcp.json", "CLAUDE_PLUGIN_ROOT", ".claude-plugin/plugin.json"),
]


def expand(value: str, root: Path, root_var: str, user_config: dict[str, str]) -> str:
    value = value.replace("${" + root_var + "}", str(root))
    for key, default in user_config.items():
        value = value.replace("${user_config." + key + "}", default)
    return value


async def launch(label: str, config: str, root_var: str, manifest: str | None, tmp: Path) -> None:
    root = tmp / label.lower() / "autocad-mcp"
    copy_plugin(root)
    user_config = {}
    if manifest:  # the client fills ${user_config.*} from the user's settings, else the defaults
        settings = json.loads((root / manifest).read_text(encoding="utf-8")).get("userConfig", {})
        user_config = {k: str(v.get("default", "")) for k, v in settings.items()}
    servers = json.loads((root / config).read_text(encoding="utf-8"))["mcpServers"]
    (name, cfg), = servers.items()

    def x(value: str) -> str:
        return expand(value, root, root_var, user_config)

    command = shutil.which(x(cfg["command"]))
    if command is None:
        raise SystemExit(f"'{cfg['command']}' is not on PATH")
    args = [x(a) for a in cfg.get("args", [])]
    # the client's environment, not the venv of whatever runs this script
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
    env.update({k: x(v) for k, v in cfg.get("env", {}).items()})
    leftover = [a for a in [*args, *env.values()] if "${" in a]
    if leftover:
        raise SystemExit(f"unexpanded variables in {config}: {leftover}")
    env["AUTOCAD_MCP_DIR"] = str(tmp / "drawings")
    cwd = x(cfg["cwd"]) if "cwd" in cfg else None
    print(f"{label} plugin, server '{name}': {command} {' '.join(args)}")

    params = StdioServerParameters(command=command, args=args, env=env, cwd=cwd)
    # First launch creates the plugin's environment; the second is a restart with it in place.
    for when in ("first start", "restart"):
        start = time.monotonic()
        with anyio.fail_after(900):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = {t.name for t in (await session.list_tools()).tools}
        print(f"  {when}: started and listed {len(tools)} tools in {time.monotonic() - start:.1f}s")
        missing = EXPECTED_TOOLS - tools
        if missing:
            raise SystemExit(f"missing tools: {sorted(missing)}")
    venv = root / ".venv"
    if not venv.is_dir():
        raise SystemExit("uv did not create the environment inside the plugin folder")
    size = sum(f.stat().st_size for f in venv.rglob("*") if f.is_file() and not f.is_symlink())
    print(f"  plugin environment: {size / 1e6:.0f} MB")


async def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for plugin in PLUGINS:
            await launch(*plugin, Path(tmp))
    print("plugin smoke test passed")


if __name__ == "__main__":
    anyio.run(main)
