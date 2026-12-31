#!/bin/bash
# Builds dist/3c-bridge-<version>-x86_64.tar.gz: the app with its own Python and Qt.
set -euo pipefail
cd "$(dirname "$0")"
VERSION=$(cat VERSION) PY=3.13.18 PYREL=20261215
NAME=3c-bridge-$VERSION-x86_64
FILE=cpython-$PY+$PYREL-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz
URL=https://github.com/astral-sh/python-build-standalone/releases/download/$PYREL
mkdir -p cache dist
[ -f "cache/$FILE" ] || curl -fL --no-progress-meter -o "cache/$FILE" "$URL/${FILE/+/%2B}"
curl -fsSL "$URL/SHA256SUMS" | grep " $FILE\$" | (cd cache && sha256sum -c -)
rm -rf build; mkdir -p "build/$NAME"
tar -xzf "cache/$FILE" -C "build/$NAME"; mv "build/$NAME/python" "build/$NAME/runtime"
R=$PWD/build/$NAME/runtime
"$R/bin/python3" -Es -m pip install --quiet --disable-pip-version-check --cache-dir cache/pip \
    --only-binary :all: -r packaging/requirements.txt

# keep only the parts of Qt and Python that the app uses
"$R/bin/python3" -Es packaging/trim.py "$R"
cp -r app "build/$NAME/app"; rm -rf "build/$NAME/app/__pycache__"
cp packaging/71-3c-bridge.rules install.sh uninstall.sh LICENSE VERSION "build/$NAME/"
[ -f README.md ] && cp README.md "build/$NAME/"
"$R/bin/python3" -Es "build/$NAME/app/test_bridge.py" 2>/dev/null
find "build/$NAME" -name __pycache__ -type d -prune -exec rm -rf {} +
tar -C build --owner=0 --group=0 -czf "dist/$NAME.tar.gz" "$NAME"
(cd dist && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
du -h "dist/$NAME.tar.gz"; du -sh "build/$NAME"
