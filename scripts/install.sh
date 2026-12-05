#!/bin/sh
# ScholarFlow installer for Ubuntu/Debian (x86_64):
#   curl -fsSL https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.sh | sh
# Downloads the latest .deb from GitHub Releases and installs it with apt (asks for your password).
set -eu

REPO="vminh16/scholarflow"
[ "$(uname -m)" = "x86_64" ] || { echo "ScholarFlow needs an x86_64 machine." >&2; exit 1; }
command -v apt-get >/dev/null || { echo "This installer is for Ubuntu/Debian (apt)." >&2; exit 1; }

echo "Finding the latest ScholarFlow release..."
url=$(curl -fsSL "https://api.github.com/repos/$REPO/releases" \
  | grep -o '"browser_download_url": *"[^"]*_amd64\.deb"' | head -n 1 | sed 's/.*"\(http[^"]*\)"/\1/')
[ -n "$url" ] || { echo "No .deb found in the releases of $REPO." >&2; exit 1; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
echo "Downloading $url"
curl -fL --progress-bar -o "$tmp/scholarflow.deb" "$url"
echo "Installing (apt resolves WebKitGTK and Vulkan libraries)..."
sudo apt-get install -y "$tmp/scholarflow.deb"
echo "Done. Open ScholarFlow from your applications menu, or run: scholarflow-app"
