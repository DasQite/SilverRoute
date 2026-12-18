#!/bin/sh
set -eu
umask 077
while true; do
    target="/copies/$(date -u +%F).dump"
    if [ ! -s "$target" ]; then
        pg_dump -Fc -f "$target.part"
        pg_restore --list "$target.part" >/dev/null
        mv "$target.part" "$target"
    fi
    sleep 1800
done
