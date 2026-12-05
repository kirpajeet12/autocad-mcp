# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Project docs for contributors: CONTRIBUTING, Code of Conduct, Security policy, issue and pull
  request templates, Dependabot for GitHub Actions.
- README with a demo, quick start and FAQ; detailed guides moved to `docs/`.

## [0.3.0] - 2026-12

### Added
- Windows support: finds AutoCAD or AutoCAD LT, or reuses the running session.
- DWG files: open DWGs as working copies and save new DWG revisions with the ODA File Converter.
- 3D modelling: `add_3d_shapes`, `preview_3d`, `measure_3d`, `set_view`, as meshes or 3DSOLIDs.
- Skills `cad-3d-modeling` and `cad-drawing-revision`, and a Cursor plugin manifest.
- CI on Ubuntu, Windows and macOS, including real DWG round trips.
- Hosted remote connector (`src/autocad_mcp/hosted.py`) for Claude on the web and mobile, with
  an AWS Lambda + S3 deployment in `deploy/aws/` and a Dockerfile.

### Changed
- Opening a drawing always makes a working copy; files are never overwritten.

## [0.2.0] - 2026-12-05

### Added
- Packaged as a Claude Code plugin (`dxf-drafter`) with the `cad-drafting` skill.
- Privacy policy and tool safety annotations (`readOnlyHint`, `destructiveHint`).

## [0.1.0] - 2026-11-24

### Added
- First release: MCP server for AutoCAD for Mac with 2D drawing tools and PNG previews.

[Unreleased]: https://github.com/kirpajeet12/autocad-mcp/compare/master...HEAD
[0.3.0]: https://github.com/kirpajeet12/autocad-mcp/pull/3
[0.2.0]: https://github.com/kirpajeet12/autocad-mcp/pull/1
[0.1.0]: https://github.com/kirpajeet12/autocad-mcp/commits/master
