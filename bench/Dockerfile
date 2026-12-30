# The reference libraries the benchmarks compare against. Versions are pinned so that the numbers
# can be reproduced.
FROM python:3.12-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libgomp1 libx11-6 libegl1 \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir numpy==2.2.6 scipy==1.15.3 scikit-learn==1.7.2 trimesh==4.8.3 \
        fast-simplification==0.1.12 matplotlib==3.10.7 \
    && pip install --no-cache-dir open3d-cpu==0.19.0
USER 1000:1000
WORKDIR /work
