#!/bin/sh
set -eu

while [ "$#" -gt 0 ]; do
    case "$1" in
        --)
            shift
            break
            ;;
        *=*)
            var="${1%%=*}"
            path="${1#*=}"
            if [ ! -r "$path" ]; then
                echo "with-secrets: missing or unreadable secret file: $path" >&2
                exit 1
            fi
            val=$(cat "$path")
            export "$var=$val"
            shift
            ;;
        *)
            echo "with-secrets: invalid argument '$1', expected VAR=/path/to/secret or --" >&2
            exit 1
            ;;
    esac
done

if [ "$#" -eq 0 ]; then
    echo "with-secrets: missing command after --" >&2
    exit 1
fi

exec "$@"
