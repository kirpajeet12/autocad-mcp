# Security Policy

## Supported versions

Security fixes go into the latest release only.

| Version | Supported |
| --- | --- |
| 0.3.x | Yes |
| < 0.3 | No |

## Reporting a vulnerability

Please **do not** open a public issue for security problems.

Report it privately through GitHub:
[Security > Report a vulnerability](https://github.com/kirpajeet12/autocad-mcp/security/advisories/new).

Include what you found, how to reproduce it, and what an attacker could do with it. You should
get a reply within 7 days. Once a fix is released, we will credit you in the advisory unless you
prefer not to be named.

## What is in scope

DXF Drafter runs locally and opens files and programs on your computer, so these matter most:

- Writing, overwriting or deleting files outside what the tools describe
- Running programs other than AutoCAD, the ODA File Converter and the OS commands listed in
  [How it works](docs/how-it-works.md#what-it-runs-and-accesses)
- Path traversal through drawing names or paths
- Malicious DXF or DWG files that cause code execution when opened by the server
- Any network request made by the server

Vulnerabilities in AutoCAD, the ODA File Converter, ezdxf or your AI client should be reported
to those projects.
