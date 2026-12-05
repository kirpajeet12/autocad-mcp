# Hosted DXF Drafter MCP server (remote connector). Serves Streamable HTTP on $PORT at /mcp.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PORT=8000 DXF_DATA_DIR=/data
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev && useradd -m app && mkdir -p /data && chown app /data
USER app
EXPOSE 8000
CMD ["/app/.venv/bin/dxf-drafter-hosted"]
