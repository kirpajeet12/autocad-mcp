# Contributing to DXF Drafter

Thanks for helping. Bug reports, new shape types, better previews, docs fixes and testing on
real AutoCAD installs are all welcome.

## Ways to help

- **Report a bug:** [open a bug report](https://github.com/kirpajeet12/autocad-mcp/issues/new?template=bug_report.yml).
  Include your OS, AutoCAD version, AI client and the prompt or tool call that failed.
- **Suggest a feature:** [open a feature request](https://github.com/kirpajeet12/autocad-mcp/issues/new?template=feature_request.yml).
- **Ask a question:** use [Discussions](https://github.com/kirpajeet12/autocad-mcp/discussions)
  if they are enabled, or an issue.
- **Send a pull request:** for anything larger than a small fix, open an issue first so we can
  agree on the approach.

## Development setup

You need [uv](https://docs.astral.sh/uv/) and Git. AutoCAD is not needed to develop or test:
AutoCAD and OS calls are mocked in the unit tests.

```bash
git clone https://github.com/kirpajeet12/autocad-mcp.git
cd autocad-mcp
uv sync
```

Run the server from your clone in your MCP client with
`uv run --directory /path/to/autocad-mcp autocad-mcp` (see [docs/installation.md](docs/installation.md)).

## Tests

```bash
uv run pytest                          # unit tests
uv run python scripts/smoke_stdio.py   # start the server over stdio and call its tools
uv run python scripts/smoke_plugin.py  # launch it from a copied plugin folder like Cursor does
```

- `tests/test_plugin.py` checks the plugin manifests, `mcp.json`, logo and skills.
- `tests/test_3d.py` builds every 3D shape, checks volumes against the formulas and renders the
  3D preview.
- The real DWG round-trip test runs only when the
  [ODA File Converter](docs/dwg.md#install-the-oda-file-converter) is installed.

CI runs all of this on Ubuntu, Windows and macOS for every push and pull request
(`.github/workflows/ci.yml`). Please make sure `uv run pytest` passes before you open a PR.

## Project layout

| Path | What it is |
| --- | --- |
| `src/autocad_mcp/__init__.py` | The MCP server and all tools |
| `src/autocad_mcp/solids.py` | 3D shapes, measurements and the 3D preview |
| `src/autocad_mcp/dwg.py` | DWG conversion through the ODA File Converter |
| `src/autocad_mcp/launcher.py` | Finding and starting AutoCAD on Windows and macOS |
| `src/autocad_mcp/hosted.py` | The hosted remote connector (Streamable HTTP) |
| `deploy/aws/`, `Dockerfile` | Deploying the hosted connector |
| `skills/` | Claude skills shipped with the plugin |
| `.claude-plugin/`, `.cursor-plugin/`, `mcp.json` | Plugin manifests for Claude Code and Cursor |
| `tests/`, `scripts/` | Unit tests and smoke tests |
| `docs/` | User documentation |

## Guidelines

- **Keep it local and safe.** The server must not make network requests, and it must never
  overwrite a user's file. New tools that change content need `destructiveHint`; read-only
  tools need `readOnlyHint`.
- **Add a test** for new behaviour. Mock AutoCAD and OS calls.
- **Update the docs** (`docs/tools.md` for tools) and add a line under `Unreleased` in
  [CHANGELOG.md](CHANGELOG.md).
- **Version bumps** go in `pyproject.toml`, `.claude-plugin/plugin.json` and
  `.cursor-plugin/plugin.json` together (a test checks they match). Maintainers do this when
  releasing.
- **Dependencies:** if you change them, run `uv lock` and commit `uv.lock`. Keep the lock limited
  to the platforms in `[tool.uv] environments` so it stays small.
- Write clear commit messages and keep each pull request focused on one change.

## Code of Conduct

This project follows the [Code of Conduct](CODE_OF_CONDUCT.md). By taking part you agree to it.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
