"""Writes the data sets both sides read, so that they measure the same work on the same input."""
import os

import numpy as np

OUT = "build/bench"


def ply(path, points, triangles=None):
    head = ["ply", "format binary_little_endian 1.0", f"element vertex {len(points)}",
            "property double x", "property double y", "property double z"]
    if triangles is not None:
        head += [f"element face {len(triangles)}", "property list uchar uint vertex_indices"]
    with open(path, "wb") as f:
        f.write(("\n".join(head + ["end_header"]) + "\n").encode())
        f.write(np.asarray(points, "<f8").tobytes())
        if triangles is not None:
            faces = np.empty(len(triangles), dtype=[("n", "u1"), ("v", "<u4", 3)])
            faces["n"] = 3
            faces["v"] = triangles
            f.write(faces.tobytes())


def terrain(n, seed, side):
    """A noisy wavy surface with 1% stray points, like a scan of a landscape."""
    rng = np.random.default_rng(seed)
    xy = rng.random((n, 2)) * side
    z = 0.5 * np.sin(xy[:, 0]) * np.cos(xy[:, 1]) + rng.normal(0, 0.005, n)
    points = np.column_stack([xy, z])
    stray = rng.choice(n, n // 100, replace=False)
    points[stray, 2] += rng.random(len(stray)) * 2 - 1
    return points


def torus(around, tube, seed):
    rng = np.random.default_rng(seed)
    u = np.arange(around) * 2 * np.pi / around
    v = np.arange(tube) * 2 * np.pi / tube
    uu, vv = np.meshgrid(u, v, indexing="ij")
    r = 0.6 + rng.normal(0, 0.001, uu.shape)
    points = np.stack([(2 + r * np.cos(vv)) * np.cos(uu), (2 + r * np.cos(vv)) * np.sin(uu), r * np.sin(vv)], -1)
    i = np.arange(around)[:, None]
    j = np.arange(tube)[None, :]
    a = i * tube + j
    b = (i + 1) % around * tube + j
    c = (i + 1) % around * tube + (j + 1) % tube
    d = i * tube + (j + 1) % tube
    triangles = np.concatenate([np.stack([b, c, a], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])
    return points.reshape(-1, 3), triangles


def lumpy(n, seed):
    """A lumpy ellipsoid with no symmetry, so that only one alignment of two samples is right."""
    rng = np.random.default_rng(seed)
    p = rng.normal(size=(n, 3))
    p /= np.linalg.norm(p, axis=1, keepdims=True)
    bump = 1.0
    for centre, height, width in (((1.0, 0.2, 0.3), 0.35, 6.0), ((-0.3, 1.0, -0.2), 0.25, 9.0),
                                  ((0.1, -0.4, 1.0), 0.20, 12.0)):
        bump = bump + height * np.exp(-width * ((p - centre) ** 2).sum(axis=1))
    return p * [1.4, 0.9, 0.7] * bump[:, None]


def torus_cloud(path, n, seed):
    """Points on a torus (radii 2 and 0.6) with their outward normals."""
    rng = np.random.default_rng(seed)
    u, v = rng.random(n) * 2 * np.pi, rng.random(n) * 2 * np.pi
    normal = np.stack([np.cos(v) * np.cos(u), np.cos(v) * np.sin(u), np.sin(v)], 1)
    ring = np.stack([2 * np.cos(u), 2 * np.sin(u), np.zeros(n)], 1)
    head = ["ply", "format binary_little_endian 1.0", f"element vertex {n}"]
    head += [f"property double {name}" for name in ("x", "y", "z", "nx", "ny", "nz")]
    with open(path, "wb") as f:
        f.write(("\n".join(head + ["end_header"]) + "\n").encode())
        f.write(np.asarray(np.hstack([ring + 0.6 * normal, normal]), "<f8").tobytes())


def main():
    os.makedirs(OUT, exist_ok=True)
    ply(f"{OUT}/cloud_1m.ply", terrain(1_000_000, 1, 10))
    ply(f"{OUT}/cloud_200k.ply", terrain(200_000, 2, 10))
    ply(f"{OUT}/other_200k.ply", terrain(200_000, 3, 10))
    cloud = terrain(100_000, 4, 6)
    ply(f"{OUT}/cloud_100k.ply", cloud)
    a = 0.02
    turn = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    jitter = np.random.default_rng(9).normal(0, 0.003, cloud.shape)
    ply(f"{OUT}/moved_100k.ply", (cloud + jitter - 3) @ turn.T + 3 + [0.04, -0.03, 0.02])
    rng = np.random.default_rng(5)
    flat = np.column_stack([rng.random((300_000, 2)) * 10, rng.normal(0, 0.004, 300_000)])
    ply(f"{OUT}/plane_500k.ply", np.concatenate([flat, rng.random((200_000, 3)) * [10, 10, 4]]))
    np.savetxt(f"{OUT}/cloud_500k.xyz", terrain(500_000, 6, 10), fmt="%.10g")
    ply(f"{OUT}/match_target.ply", lumpy(5000, 11))
    # turned by 2.2 radians and moved away: far beyond what ICP alone can recover
    axis = np.array([0.3, 1.0, 0.4]) / np.linalg.norm([0.3, 1.0, 0.4])
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    big_turn = np.eye(3) + np.sin(2.2) * k + (1 - np.cos(2.2)) * k @ k
    ply(f"{OUT}/match_source.ply", lumpy(5000, 12) @ big_turn.T + [2.0, -1.0, 0.5])
    torus_cloud(f"{OUT}/torus_50k.ply", 50_000, 13)
    ply(f"{OUT}/mesh_100k.ply", *torus(250, 200, 7))
    ply(f"{OUT}/mesh_500k.ply", *torus(625, 400, 8))


if __name__ == "__main__":
    main()
