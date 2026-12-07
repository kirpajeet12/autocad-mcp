#!/bin/sh
# Lambda handler for the AWS Lambda Web Adapter: starts the hosted MCP server on $PORT.
export PYTHONPATH="${LAMBDA_TASK_ROOT:-/var/task}:$PYTHONPATH"
export MPLCONFIGDIR=/tmp/matplotlib
# ezdxf caches its font list under $XDG_CACHE_HOME; the Lambda home folder is read-only.
export XDG_CACHE_HOME=/tmp/cache
exec python3 -m uvicorn autocad_mcp.hosted:app --host 0.0.0.0 --port "${PORT:-8080}" --no-access-log
