#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "${1:-}" = --update ]; then
    for file in compose.yaml Dockerfile app.py index.html; do
        if [ ! -f "$file" ]; then
            echo "Run sh setup.sh --update from an existing SRT to WAV / M4A installation." >&2
            exit 1
        fi
    done
else
    for file in ./* ./.[!.]* ./..?*; do
        [ "$file" = ./setup.sh ] && continue
        if [ -e "$file" ] || [ -L "$file" ]; then
            echo "Start in an empty folder, or run sh setup.sh --update to update an existing installation." >&2
            exit 1
        fi
    done
fi

if ! docker compose version --short | awk -F. '
    /^v?[0-9]+\.[0-9]+\.[0-9]+/ {
        sub(/^v/, "", $1)
        ok = ($1+0 > 2 || ($1+0 == 2 && $2+0 >= 30))
    }
    END { exit !ok }
'; then
    echo "Docker Compose v2.30.0 or newer is required. Please update the Compose plugin." >&2
    exit 1
fi
docker info >/dev/null || {
    echo "Start Docker, then try again." >&2
    exit 1
}

echo "Checking for the latest published release..."
release=$(curl -fsSL https://api.github.com/repos/Kaouthia/srt-wav/releases/latest) || {
    echo "Cannot find the latest published release. Check GitHub and your connection." >&2
    exit 1
}
tag=$(printf '%s\n' "$release" | sed -nE 's/.*"tag_name"[[:space:]]*:[[:space:]]*"(v[0-9]+\.[0-9]+\.[0-9]+)".*/\1/p')
if [ -z "$tag" ] || printf '%s\n' "$release" | grep -Eq '"(draft|prerelease)"[[:space:]]*:[[:space:]]*true'; then
    echo "Expected a published release tagged vX.Y.Z." >&2
    exit 1
fi
export SRT_WAV_VERSION=${tag#v}
echo "Downloading SRT to WAV / M4A $tag..."
archive=$(mktemp ./.srt-wav-XXXXXXXX)
trap 'rm -f "$archive"' EXIT
curl -fsSL "https://github.com/Kaouthia/srt-wav/archive/refs/tags/$tag.tar.gz" -o "$archive"

# Read the remaining commands before the archive replaces this script.
{
    tar -xzf "$archive" --strip-components=1 --exclude='*/cache' --exclude='*/output' --exclude='*/.git' --exclude='*/.env'
    # Reuse the private temporary file to replace only our Compose setting.
    env_file=/dev/null
    if [ -f .env ]; then env_file=.env; fi
    awk '!/^[[:space:]]*(export[[:space:]]+)?SRT_WAV_VERSION[[:space:]]*=/ { print }
         END { print "SRT_WAV_VERSION=" ENVIRON["SRT_WAV_VERSION"] }' "$env_file" > "$archive"
    mv "$archive" .env
    docker compose up --build -d
    echo "Open http://localhost:7860 when the application has started."
    exit 0
}
