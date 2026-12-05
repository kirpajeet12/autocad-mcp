"""Launch the server the way Cursor launches the installed plugin: copy the tracked plugin
files to a fresh folder, expand ${CURSOR_PLUGIN_ROOT} in mcp.json, start it over stdio and
list its tools. Run with: uv run python scripts/smoke_plugin.py"""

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


def expand(value: str, root: Path) -> str:
    return value.replace("${CURSOR_PLUGIN_ROOT}", str(root))


async def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp) / "autocad-mcp"
        copy_plugin(root)
        servers = json.loads((root / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        (name, cfg), = servers.items()
        command = shutil.which(expand(cfg["command"], root))
        if command is None:
            raise SystemExit(f"'{cfg['command']}' is not on PATH")
        args = [expand(a, root) for a in cfg.get("args", [])]
        # Cursor's environment, not the venv of whatever runs this script
        env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
        env.update({k: expand(v, root) for k, v in cfg.get("env", {}).items()})
        env["AUTOCAD_MCP_DIR"] = str(Path(tmp) / "drawings")
        cwd = expand(cfg["cwd"], root) if "cwd" in cfg else None
        print(f"server '{name}': {command} {' '.join(args)}")

        params = StdioServerParameters(command=command, args=args, env=env, cwd=cwd)
        # First launch creates the plugin's environment; the second is a restart with it in place.
        for label in ("first start", "restart"):
            start = time.monotonic()
            with anyio.fail_after(900):
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        tools = {t.name for t in (await session.list_tools()).tools}
            print(f"{label}: started and listed {len(tools)} tools in {time.monotonic() - start:.1f}s")
            missing = EXPECTED_TOOLS - tools
            if missing:
                raise SystemExit(f"missing tools: {sorted(missing)}")
        venv = root / ".venv"
        if not venv.is_dir():
            raise SystemExit("uv did not create the environment inside the plugin folder")
        size = sum(f.stat().st_size for f in venv.rglob("*") if f.is_file() and not f.is_symlink())
        print(f"plugin environment: {size / 1e6:.0f} MB")
    print("plugin smoke test passed")


if __name__ == "__main__":
    anyio.run(main)
