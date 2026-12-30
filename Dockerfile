# Development environment: Clang, a pinned Blood toolchain, and a virtual display with Mesa so the
# viewer runs (and takes screenshots) on a machine with no screen or GPU.
FROM ubuntu:24.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates clang curl ffmpeg git libc6-dev lld make \
      libglfw3-dev libgl-dev libgl1-mesa-dri xvfb xauth xdotool \
 && rm -rf /var/lib/apt/lists/* \
 && install -d -o 1000 -g 1000 /home/dev
USER 1000:1000
ENV HOME=/home/dev PATH=/home/dev/.blood/bin:$PATH BLOOD_TOOLCHAIN_AUTO=0
RUN mkdir -p "$HOME/.cache/blood" \
 && curl -fsSL -o /tmp/install.sh https://raw.githubusercontent.com/anomalyco/blood/c3b7430d145ebedb7248e0b92a86780d14c8c211/tools/install/install.sh \
 && echo "29e42b571c5a519500dd65a94a285d20ade25f9a953f78c935f139309b526251  /tmp/install.sh" | sha256sum -c - \
 && sh /tmp/install.sh --version 0.0.28 \
 && rm /tmp/install.sh
WORKDIR /work
