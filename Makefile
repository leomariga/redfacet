# Everything runs in the development container; nothing needs installing on the host but Docker.
RUN := docker compose run --rm -T dev

.PHONY: build-image check check-docs test media bench api site shell

build-image:
	docker compose build dev

check:
	$(RUN) blood check

test:
	$(RUN) blood test

# Builds the documentation site into build/site.
site:
	$(PY) scripts/site.py

PY := docker run --rm --user 1000:1000 -v "$(CURDIR)":/work -w /work python:3.12-slim-bookworm python -I

# Compiles and runs every example of docs/guide.md.
check-docs:
	$(PY) scripts/guide_check.py
	$(RUN) sh -c 'mkdir /tmp/g && cp -r core view /tmp/g/ && cp -r build/guide-check /tmp/g/app && cd /tmp/g && printf "Workspace {\\n    toolchain: \"0.0.28\"\\n    members: [\"core\", \"view\", \"app\"]\\n}\\n" > workspace.blood && blood pkg lock && xvfb-run -a -s "-screen 0 1280x1024x24" blood run --release app.main'

shell:
	docker compose run --rm dev bash

# Renders the README pictures off screen and turns the animation frames into GIFs.
media:
	rm -rf build/frames
	$(RUN) xvfb-run -a -s "-screen 0 1280x1024x24" blood run --release examples.anim.main
	docker build -q -t redfacet-bench bench
	$(BENCH) scripts/logo.py
	$(BENCH) scripts/caption.py
	$(RUN) sh scripts/gifs.sh

BENCH := docker run --rm --user 1000:1000 -e MPLCONFIGDIR=/tmp -v "$(CURDIR)":/work -w /work redfacet-bench python -I

# Times redfacet against the reference libraries and rewrites docs/benchmarks.md and its chart.
bench:
	docker build -q -t redfacet-bench bench
	mkdir -p build/bench docs/media
	$(BENCH) bench/data.py
	$(BENCH) bench/reference.py > build/bench/reference.txt
	$(RUN) blood run --release bench.main > build/bench/redfacet.txt 2>&1
	grep -h '^RESULT' build/bench/reference.txt build/bench/redfacet.txt > build/bench/results.tsv
	$(BENCH) bench/report.py

# Rebuilds docs/api.md from the source comments.
api:
	docker build -q -t redfacet-bench bench
	$(BENCH) scripts/api.py

# More libraries (PCL, VTK, MeshLab, libigl...). The image takes 5 GB: remove it when done with
# `docker rmi redfacet-bench-others`. Run `make bench` first, and again afterwards to write the report.
OTHERS := docker run --rm --user 1000:1000 -v "$(CURDIR)":/work -w /work redfacet-bench-others

bench-others:
	docker build -t redfacet-bench-others -f bench/Dockerfile.others bench
	$(OTHERS) python -I bench/others/others.py export
	$(OTHERS) sh -c 'g++ -O3 -std=c++17 -fopenmp bench/others/pcl_bench.cpp -o build/bench/pcl_bench $$(for d in /usr/include/pcl-* /usr/include/eigen3; do printf " -I%s" $$d; done) -lpcl_common -lpcl_filters -lpcl_features -lpcl_segmentation -lpcl_sample_consensus -lpcl_search -lpcl_kdtree && OMP_NUM_THREADS=2 build/bench/pcl_bench build/bench' > build/bench/pcl.txt
	$(OTHERS) python -I bench/others/others.py > build/bench/others.txt
