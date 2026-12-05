#!/bin/sh
# Builds lambda.zip for AWS Lambda (python3.12, x86_64) + AWS Lambda Web Adapter layer.
# Deploy: handler run.sh, layer arn:aws:lambda:<region>:753240598075:layer:LambdaAdapterLayerX86:30,
# env AWS_LAMBDA_EXEC_WRAPPER=/opt/bootstrap PORT=8080 AWS_LWA_READINESS_CHECK_PATH=/health
#     DXF_S3_BUCKET=<bucket> PUBLIC_URL=<function url>, plus a public Function URL.
# Give the bucket a lifecycle rule that expires the drawings/ prefix after 3 days.
# Linea view (open_in_linea_view): set LINEA_VIEW=/path/to/linea-mcp-app.html (from the
# Linea repo's `npm run build`) to bundle the in-chat editor. It is not kept in this repo.
set -e
cd "$(dirname "$0")/../.."
OUT=build/lambda; rm -rf "$OUT" build/lambda.zip; mkdir -p "$OUT"
pip install -q --platform manylinux2014_x86_64 --python-version 3.12 --implementation cp \
  --only-binary=:all: --target "$OUT" ezdxf==1.4.5 matplotlib==3.11.2 mcp==2.3.0 uvicorn==0.54.0
pip install -q --no-deps --target "$OUT" .
rm -rf "$OUT/bin" "$OUT/share"; find "$OUT" -name tests -type d -prune -exec rm -rf {} +
cp deploy/aws/run.sh "$OUT/"
if [ -n "$LINEA_VIEW" ]; then cp "$LINEA_VIEW" "$OUT/autocad_mcp/linea_view.html"; echo "bundled Linea view"; else echo "note: LINEA_VIEW not set, open_in_linea_view will show a notice"; fi
(cd "$OUT" && zip -qr9 ../lambda.zip .)
echo "built build/lambda.zip"
