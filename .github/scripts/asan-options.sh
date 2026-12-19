#!/bin/sh
set -eu

platform="$(uname -s)"
case "$platform" in
    Darwin)
        printf '%s\n' 'detect_leaks=0:halt_on_error=1'
        ;;
    Linux)
        printf '%s\n' 'detect_leaks=1:halt_on_error=1'
        ;;
    *)
        printf 'unsupported ASan platform: %s\n' "$platform" >&2
        exit 1
        ;;
esac
