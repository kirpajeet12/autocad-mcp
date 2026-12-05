# Publishing (maintainers)

[Back to the README](../README.md)

## Cursor Marketplace

For the repository owner:

1. Merge the work into the default branch (`master`) of the public repo
   <https://github.com/kirpajeet12/autocad-mcp>.
2. Choose a license: add a `LICENSE` file and a matching `"license"` field (for example `"MIT"`)
   to `.cursor-plugin/plugin.json`. Without a license, others have no right to use the code.
3. Run `uv run pytest` and test the plugin locally on Windows and macOS (see
   [Test it locally](installation.md#test-it-locally-before-it-is-listed)).
4. Submit the repository URL at <https://cursor.com/marketplace/publish>. The Cursor team reviews
   submissions.
5. For updates, raise `version` in both `pyproject.toml` and `.cursor-plugin/plugin.json` (a test
   checks they match) and push to the default branch.
