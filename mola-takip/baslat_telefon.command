#!/bin/bash
# macOS: çift tıklayınca çalışır
cd "$(dirname "$0")"
PY=python3; command -v python3 >/dev/null || PY=python
$PY -c "import flask, qrcode, cryptography" 2>/dev/null || $PY -m pip install -r requirements.txt
echo "Telefon modu: aynı Wi-Fi ağındaki telefonlar bağlanabilir (yalnızca güvendiğin ağda kullan)"
$PY app.py --telefon
