# Hosted version (remote connector)

[Back to the README](../README.md)

`src/autocad_mcp/hosted.py` is a version of the server that runs online over Streamable
HTTP, so it can be added to Claude (web, desktop or mobile) as a custom connector. It can't
reach your computer, so instead of saving to a folder and opening AutoCAD it keeps each drawing on
the server under a random `drawing_id` and gives you a download link from `export_dxf`.
Drawings are deleted after 72 hours.

Tools: `new_drawing`, `import_dxf`, `drawing_info`, `add_layer`, `add_entities`,
`list_entities`, `delete_entities`, `transform_entities`, `set_entity_props`, `create_block`,
`insert_block`, `preview`, `export_dxf`. Every tool except `new_drawing` and `import_dxf`
takes the `drawing_id`.

Run it:

```bash
uv sync
PUBLIC_URL=https://your-host.example.com uv run dxf-drafter-hosted
# or
docker build -t dxf-drafter . && docker run -p 8000:8000 -e PUBLIC_URL=https://your-host.example.com dxf-drafter
```

The MCP endpoint is `/mcp`, downloads are served from `/files/<drawing_id>/<name>.dxf`, and
`/health` returns `{"ok": true}`.

| Variable | Default | What it does |
| --- | --- | --- |
| `PUBLIC_URL` | none | Public https base URL, used in download links |
| `PORT` | `8000` | Port to listen on |
| `DXF_DATA_DIR` | `/tmp/dxf-drafter` | Where drawings are stored |
| `DXF_TTL_HOURS` | `72` | Drawings older than this are deleted |
| `DXF_MAX_DRAWINGS` | `5000` | Most drawings stored at once |
| `DXF_S3_BUCKET` | none | Store drawings in this S3 bucket (under `drawings/`) instead of on disk; expire them with a bucket lifecycle rule |

## Hosted instance

A hosted instance runs on AWS Lambda (Lambda Web Adapter + S3). It is available as a custom
connector (in Claude: Settings > Connectors > Add custom connector), and its Claude directory
listing is in review. No sign-in is needed. To deploy your own, run `deploy/aws/build.sh` and
follow the notes at the top of it.
