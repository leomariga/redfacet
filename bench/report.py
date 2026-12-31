"""Turns build/bench/results.tsv into docs/benchmarks.md and docs/media/benchmarks.png."""
import os
import platform
import subprocess
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# name: (label, input, tolerance for the two sides' results to count as equal, or None)
OPS = {
    "read_ply": ("Read binary PLY", "1M points", 0),
    "write_ply": ("Write binary PLY", "1M points", None),
    "read_xyz": ("Read XYZ text", "500k points", 0),
    "voxel_downsample": ("Voxel downsampling", "1M points", 0),
    "knn": ("k-d tree + 16 nearest neighbours", "1M points, 200k queries", 1e-5),
    "normals": ("Normal estimation (30 neighbours)", "200k points", 1e-5),
    "statistical_outliers": ("Statistical outlier removal", "200k points", 0),
    "radius_outliers": ("Radius outlier removal", "200k points", 0),
    "dbscan": ("DBSCAN clustering", "100k points", 0),
    "ransac_plane": ("RANSAC plane, 1000 iterations", "500k points", 0.002),
    "farthest_points": ("Farthest point sampling", "1,000 of 100k", 1e-5),
    "cloud_distance": ("Cloud-to-cloud distance", "200k to 200k", 1e-5),
    "icp_point_to_plane": ("ICP point-to-plane, 30 iterations", "100k points", 1e-4),
    "vertex_normals": ("Vertex normals", "500k triangles", 1e-4),
    "taubin_smoothing": ("Taubin smoothing, 10 iterations", "500k triangles", 1e-4),
    "sample_surface": ("Sample 1M points on a surface", "500k triangles", 0),
    "loop_subdivision": ("Loop subdivision", "100k triangles", 1e-4),
    "decimation": ("Quadric decimation to 10k", "100k triangles", 0.002),
    "poisson_disk": ("Poisson disk sampling, 10k", "100k triangles", 0),
    "read_obj": ("Read OBJ mesh", "100k triangles", 0),
    "read_stl": ("Read STL mesh", "100k triangles", 0),
    "read_off": ("Read OFF mesh", "100k triangles", 0),
    "write_obj": ("Write OBJ mesh", "100k triangles", None),
    "write_stl": ("Write STL mesh", "100k triangles", None),
    "write_off": ("Write OFF mesh", "100k triangles", None),
    "read_pcd": ("Read binary PCD", "1M points", 0),
    "write_pcd": ("Write binary PCD, 32-bit", "1M points", None),
    "write_ply_ascii": ("Write text PLY", "200k points", None),
    "write_xyz": ("Write XYZ text", "200k points", None),
    "transform": ("Rigid transform", "1M points", 1e-5),
    "uniform_downsample": ("Uniform downsampling", "1M points", 0),
    "random_downsample": ("Random downsampling", "1M points", 0),
    "nn_distance": ("Nearest neighbour distances", "200k points", 1e-5),
    "mean_covariance": ("Mean and covariance", "1M points", 1e-4),
    "mahalanobis": ("Mahalanobis distances", "1M points", 1e-4),
    "voxel_grid": ("Voxel grid from points", "1M points", 0.002),
    "icp_point_to_point": ("ICP point-to-point, 30 iterations", "100k points", 1e-3),
    "surface_area": ("Surface area", "100k triangles", 1e-5),
    "manifold_checks": ("Manifold and orientability checks", "100k triangles", 0),
    "connected_components": ("Connected components", "100k triangles", 0),
    "simple_smoothing": ("Simple smoothing, 10 iterations", "100k triangles", 1e-4),
    "laplacian_smoothing": ("Laplacian smoothing, 10 iterations", "100k triangles", 1e-4),
    "midpoint_subdivision": ("Midpoint subdivision", "100k triangles", 1e-4),
    "vertex_clustering": ("Vertex clustering simplification", "100k triangles", 0.002),
    "weld_vertices": ("Merge duplicated vertices", "300k vertices", 0),
    "fpfh": ("FPFH features", "5k points", 0.05),
    "global_registration": ("Global registration (matching + RANSAC)", "5k points", None),
    "poisson": ("Poisson reconstruction, depth 7", "50k points", None),
}
INK, MUTED, SURFACE, GRID = "#1f2328", "#59636e", "#ffffff", "#e4e7eb"
FASTER, SLOWER = "#cc2f49", "#8b929c"

# Libraries besides Open3D (`make bench-others`). ICP is left out: small_gicp stops when it converges,
# so it does not do the same 30 iterations.
OTHERS = ["knn", "voxel_downsample", "normals", "statistical_outliers", "radius_outliers", "ransac_plane",
          "cloud_distance", "vertex_normals", "taubin_smoothing", "loop_subdivision", "decimation",
          "sample_surface", "poisson_disk", "read_obj", "read_stl"]


def milliseconds(v):
    return f"{v:,.0f}" if v >= 100 else f"{v:.1f}"


# (operation, panel title) of the README figure. Two of them are cases redfacet loses, on purpose.
PANELS = [
    ("read_stl", "Read STL mesh"), ("read_obj", "Read OBJ mesh"), ("normals", "Normal estimation"),
    ("vertex_normals", "Vertex normals"), ("statistical_outliers", "Outlier removal"),
    ("voxel_downsample", "Voxel downsampling"), ("ransac_plane", "RANSAC plane"),
    ("loop_subdivision", "Loop subdivision"), ("poisson_disk", "Poisson disk sampling"),
    ("taubin_smoothing", "Taubin smoothing"), ("fpfh", "FPFH features"),
    ("global_registration", "Global registration"), ("poisson", "Poisson (less accurate)"), ("knn", "Nearest neighbours"), ("decimation", "Mesh decimation"),
]


def quality(checks, op):
    """What the README figure says about the result of an operation, and whether it is worse.

    The numbers are the ones `make bench` compares: redfacet against Open3D (SciPy for neighbours).
    """
    ours = checks[op]["redfacet"]
    theirs = checks[op].get("Open3D", checks[op].get("SciPy"))
    if op == "global_registration":
        return f"rotation error {ours:.2f}° vs {theirs:.2f}° (Open3D)", ours > theirs
    if op == "poisson":
        return f"surface error {ours:.4f} vs {theirs:.4f} (Open3D)", ours > theirs
    if op == "ransac_plane":
        return f"✓ inliers {ours:,.0f} vs {theirs:,.0f} (Open3D)", False
    if op == "decimation":
        return f"✓ surface area {ours:.2f} vs {theirs:.2f} (Open3D)", False
    return "✓ " + {
        "read_stl": "same triangle count as Open3D",
        "read_obj": "same triangle count as Open3D",
        "normals": "normals match Open3D",
        "vertex_normals": "normals match Open3D",
        "statistical_outliers": "same points kept as Open3D",
        "voxel_downsample": "same voxel count as Open3D",
        "loop_subdivision": "same surface area as Open3D",
        "taubin_smoothing": "same surface area as Open3D",
        "poisson_disk": "same sample count as Open3D",
        "fpfh": "descriptors match Open3D",
        "knn": "same distances as SciPy",
    }[op], False


def panels(times, found, checks):
    """Small multiples: the time of every library in each of the main operations."""
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})
    fig, axes = plt.subplots(5, 3, figsize=(10, 13), dpi=170)
    fig.patch.set_facecolor(SURFACE)
    for ax, (op, title) in zip(axes.flat, PANELS):
        rows = dict(found[op])
        for library in ("redfacet", "Open3D"):
            if library in times[op]:
                rows[library] = times[op][library]
        rows = sorted(rows.items(), key=lambda x: x[1])
        longest = rows[-1][1]
        for i, (library, ms) in enumerate(rows):
            ours = library == "redfacet"
            ax.barh(i, ms, height=0.66, color=FASTER if ours else "#c3c8d0")
            text = f"{ms / 1000:.2f} s" if ms >= 1000 else f"{milliseconds(ms)} ms"
            ax.annotate(text, (ms, i), xytext=(4, 0), textcoords="offset points", va="center",
                        fontsize=8, color=INK, fontweight="bold" if ours else "normal")
        ax.set_yticks(range(len(rows)), [library.replace("Point Cloud Utils", "PC Utils") for library, _ in rows],
                      fontsize=8.5, color=INK)
        for label in ax.get_yticklabels():
            if label.get_text() == "redfacet":
                label.set_color(FASTER)
                label.set_fontweight("bold")
        ax.set_xlim(0, longest * 1.34)
        ax.set_ylim(5.5, -0.5)  # room for six libraries in every panel, so bars keep one thickness
        ax.set_xticks([])
        ax.tick_params(length=0)
        ax.set_title(title, loc="left", fontsize=10.5, fontweight="bold", color=INK, pad=18)
        note, worse = quality(checks, op)
        ax.annotate(note, (0, 1), xycoords="axes fraction", xytext=(0, 5), textcoords="offset points",
                    fontsize=8, color="#9a6700" if worse else "#1a7f37")
        for side, spine in ax.spines.items():
            spine.set_visible(side == "left")
            spine.set_color(GRID)
    fig.suptitle("Time per operation, shorter is better", x=0.015, ha="left", fontsize=14, fontweight="bold", color=INK)
    fig.tight_layout(rect=(0, 0.025, 1, 0.955), h_pad=1.6, w_pad=1.4)
    fig.text(0.015, 0.008, "Green and amber lines: quality of redfacet's result next to the reference's. "
             "Other libraries are timed only.", fontsize=8.5, color=MUTED)
    logo = plt.imread("docs/media/blood.png")
    corner = fig.add_axes((0.79, 0.955, 0.19, 0.19 * 10 / 13 * logo.shape[0] / logo.shape[1]))
    corner.imshow(logo)
    corner.axis("off")
    fig.text(0.782, 0.971, "written in", ha="right", fontsize=10, color=MUTED)
    fig.savefig("docs/media/performance.png", facecolor=SURFACE)


def other_libraries(times, checks):
    """The section comparing with more libraries, if `make bench-others` has been run."""
    paths = ["build/bench/others.txt", "build/bench/pcl.txt"]
    if not all(os.path.exists(p) for p in paths):
        return []
    found = defaultdict(dict)
    for path in paths:
        with open(path) as f:
            for line in f:
                if line.startswith("RESULT\t"):
                    _, op, library, ms, _ = line.strip().split("\t")
                    found[op][library] = float(ms)
    for op in ("knn", "decimation", "sample_surface", "cloud_distance", "dbscan"):
        for library, ms in times[op].items():  # measured by `make bench` in the reference image
            if library not in ("redfacet", "Open3D"):
                found[op][library] = ms
    panels(times, found, checks)
    lines = [
        "", "## Other libraries", "",
        "The main operations against specialised libraries, in milliseconds. The last column compares "
        "redfacet with the fastest of them.", "",
        "| Operation | redfacet | Other libraries, fastest first | redfacet vs fastest |", "|---|---:|---|---:|",
    ]
    for op in OTHERS:
        ours = times[op]["redfacet"]
        rivals = sorted(found[op].items(), key=lambda x: x[1])
        r = rivals[0][1] / ours
        against = "same" if 0.95 < r < 1.05 else f"**{r:.1f}× faster**" if r > 1 else f"{1 / r:.1f}× slower"
        lines.append(f"| {OPS[op][0]} | {milliseconds(ours)} | "
                     f"{', '.join(f'{k} {milliseconds(v)}' for k, v in rivals)} | {against} |")
    lines += [
        "",
        "Versions: PCL 1.13 (C++, Debian build), VTK 9.7.3, PyMeshLab 2025.7, libigl 2.6.3, small_gicp 1.0.1, "
        "Point Cloud Utils 0.34.0, pykdtree 1.4.3, meshoptimizer 0.2.30a0.", "",
        "These libraries do not all do exactly the same work: voxel grids start at different origins, PCL "
        "uses 32-bit floats, decimators weigh quality differently, Point Cloud Utils returns about 14,000 "
        "Poisson samples when asked for 10,000, and libigl reads STL without merging vertices.", "",
    ]
    return lines


def main():
    times, checks = defaultdict(dict), defaultdict(dict)
    with open("build/bench/results.tsv") as f:
        for line in f:
            _, op, library, ms, check = line.strip().split("\t")
            times[op][library] = float(ms)
            checks[op][library] = float(check)
    missing = [op for op in OPS if "redfacet" not in times[op] or "Open3D" not in times[op] and op != "knn"]
    if missing:
        raise SystemExit(f"missing results: {missing}")

    mismatches = []
    for op, (_, _, tolerance) in OPS.items():
        if tolerance is None:
            continue
        ours = checks[op]["redfacet"]
        reference = checks[op].get("Open3D", checks[op].get("SciPy"))
        if abs(ours - reference) > tolerance * max(abs(reference), 1e-30):
            mismatches.append(f"{op}: redfacet got {ours}, the reference {reference}")

    if mismatches:
        raise SystemExit("results differ:\n" + "\n".join(mismatches))

    cpu = next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), platform.machine())
    cores = len([l for l in open("/proc/cpuinfo") if l.startswith("processor")])
    lines = [
        "# Benchmarks", "",
        "Generated by `make bench`; do not edit by hand.", "",
        f"Machine: {cpu}, {cores} virtual CPUs (a small shared virtual server). Each number is the median of "
        "5 runs (3 for the slowest operations) after one warm-up run, in milliseconds; lower is better. "
        "Both sides read the same files and use the same parameters.", "",
        "Versions: redfacet 0.1.0 on Blood 0.0.28 (`--release`); Open3D 0.19.0, SciPy 1.15.3, "
        "scikit-learn 1.7.2, trimesh 4.8.3 (with fast-simplification 0.1.12), NumPy 2.2.6 on Python 3.12.", "",
        "| Operation | Input | redfacet | Open3D | Others | redfacet vs Open3D |",
        "|---|---|---:|---:|---|---:|",
    ]
    ratios = []
    for op, (label, data, _) in OPS.items():
        ours = times[op]["redfacet"]
        reference = times[op].get("Open3D")
        others = ", ".join(f"{k} {milliseconds(v)}" for k, v in times[op].items() if k not in ("redfacet", "Open3D"))
        if reference is None:
            against = "—"
        else:
            r = reference / ours
            ratios.append((label, data, r))
            against = "same" if 0.95 < r < 1.05 else (f"**{r:.1f}× faster**" if r > 1 else f"{1 / r:.1f}× slower")
        lines.append(f"| {label} | {data} | {milliseconds(ours)} | "
                     f"{'—' if reference is None else milliseconds(reference)} | {others or '—'} | {against} |")
    lines += [
        "", "## Reading these numbers", "",
        "- Results were compared as well as timed: the run fails if the two sides disagree. Voxel counts, "
        "neighbour distances, normals, outlier counts, ICP error, smoothing and subdivision areas match.",
        "- RANSAC is random and decimation has freedom in where it puts vertices, so those two are compared "
        "with a looser tolerance.",
        "- Normals, outlier removal, cloud distance, ICP and the k-d tree queries use both CPUs in redfacet. "
        "The other redfacet operations run on one. The reference libraries use whatever they use by default "
        "(SciPy and scikit-learn were told to use two workers).",
        "- Reading STL, redfacet also merges the repeated vertices into a connected mesh; Open3D leaves "
        "nearly all of them separate. The triangle counts match.",
        "- PCD is written with 32-bit coordinates on both sides, as Open3D does. redfacet's default writer "
        "keeps 64 bits, a file twice the size.",
        "- Global registration and reconstruction are judged by how good the answer is: rotation error "
        f"{checks['global_registration']['redfacet']:.2f} degrees (Open3D {checks['global_registration']['Open3D']:.2f}), "
        f"mean distance of the surface to the true torus {checks['poisson']['redfacet']:.4f} "
        f"(Open3D {checks['poisson']['Open3D']:.4f}). Poisson is solved differently: redfacet uses a regular "
        "grid, Open3D an adaptive octree, which needs less memory at high resolution.",
        "- File reading times include the operating system cache, not the disk.",
        "- A machine with more cores would change the ratios: run `make bench` on yours.", "",
    ]
    lines += other_libraries(times, checks)
    with open("docs/benchmarks.md", "w") as f:
        f.write("\n".join(lines))

    ratios.sort(key=lambda x: x[2])
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})
    fig, ax = plt.subplots(figsize=(10, 2 + 0.3 * len(ratios)), dpi=160)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    for i, (label, data, r) in enumerate(ratios):
        ax.barh(i, r - 1, left=1, height=0.62, color=FASTER if r >= 1.05 else SLOWER)
        text = "same" if 0.95 < r < 1.05 else f"{r:.1f}× faster" if r > 1 else f"{1 / r:.1f}× slower"
        ax.annotate(text, (r, i), xytext=(6 if r >= 1 else -6, 0), textcoords="offset points",
                    va="center", ha="left" if r >= 1 else "right", fontsize=9.5, color=INK)
    ax.set_yticks(range(len(ratios)), [label for label, _, _ in ratios], fontsize=9.5, color=INK)
    ax.set_xscale("log")
    low = min(r for _, _, r in ratios)
    high = max(r for _, _, r in ratios)
    ax.set_xlim(min(low / 3.0, 0.22), high * 2.2)
    ax.set_ylim(-0.6, len(ratios) - 0.4)
    ticks = [t for t in (0.5, 1, 2, 5, 10, 20, 50) if t <= high * 2.2]
    ax.set_xticks(ticks, [f"{t:g}×" for t in ticks], color=MUTED, fontsize=9)
    ax.set_xticks([], minor=True)
    ax.axvline(1, color=MUTED, linewidth=1)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)
    fig.suptitle("redfacet speed relative to Open3D", x=0.02, ha="left", fontsize=15, fontweight="bold", color=INK)
    fig.text(0.02, 1 - 0.75 / fig.get_figheight(), f"Same input, same parameters, {cores} vCPUs, log scale. Right of 1× means redfacet is faster.",
             fontsize=9.5, color=MUTED)
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.85 / fig.get_figheight()))
    fig.savefig("docs/media/benchmarks.png", facecolor=SURFACE)


if __name__ == "__main__":
    main()
