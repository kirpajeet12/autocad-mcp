#!/bin/sh
# Lambda handler for the AWS Lambda Web Adapter: starts the hosted MCP server on $PORT.
export PYTHONPATH="${LAMBDA_TASK_ROOT:-/var/task}:$PYTHONPATH"
export MPLCONFIGDIR=/tmp/matplotlib
exec python3 -m uvicorn autocad_mcp.hosted:app --host 0.0.0.0 --port "${PORT:-8080}" --no-access-log
