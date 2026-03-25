#!/bin/bash
# Launch the Edge Trader Dashboard

cd "$(dirname "$0")"
source .venv/bin/activate

PORT=${1:-8888}

echo "=============================================="
echo "  EDGE TRADER DASHBOARD"
echo "  Starting on http://localhost:$PORT"
echo "=============================================="
echo ""
echo "Open your browser to: http://localhost:$PORT"
echo "Press Ctrl+C to stop"
echo ""

python dashboard/api/server.py --port $PORT
