#!/bin/sh
# Turns every folder of numbered PNG frames under build/frames into docs/media/<name>.gif.
set -eu
for dir in build/frames/*/; do
    name=$(basename "$dir")
    rate=$(cat "$dir/rate.txt" 2>/dev/null || echo 24)
    ffmpeg -loglevel error -y -framerate "$rate" -start_number 1000 -i "$dir%d.png" \
        -vf "scale=520:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle" \
        "docs/media/$name.gif"
    du -h "docs/media/$name.gif"
done
