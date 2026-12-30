"""Times the reference libraries. Prints one line per measurement: name, library, median ms, check."""
import statistics
import time

import numpy as np
import open3d as o3d
import trimesh
from scipy.spatial import cKDTree
from sklearn.cluster import DBSCAN
from sklearn.neighbors import NearestNeighbors

D = "build/bench"
REPS = 5


def bench(name, library, run, check, setup=None, reps=REPS):
    times = []
    result = None
    for i in range(reps + 1):
        arg = setup() if setup else None
        start = time.perf_counter()
        result = run(arg) if setup else run()
        elapsed = (time.perf_counter() - start) * 1000
        if i > 0:  # the first run warms up caches and thread pools
            times.append(elapsed)
    print(f"RESULT\t{name}\t{library}\t{statistics.median(times):.3f}\t{check(result):.6g}", flush=True)


def cloud(name):
    return o3d.io.read_point_cloud(f"{D}/{name}.ply")


def mesh(name):
    return o3d.io.read_triangle_mesh(f"{D}/{name}.ply")


def fresh(c):
    return lambda: o3d.geometry.PointCloud(c)


def copy(m):
    return lambda: o3d.geometry.TriangleMesh(m)


def pts(c):
    return np.asarray(c.points)


def main():
    bench("read_ply", "Open3D", lambda: cloud("cloud_1m"), lambda c: len(c.points))
    bench("read_ply", "trimesh", lambda: trimesh.load(f"{D}/cloud_1m.ply"), lambda c: len(c.vertices))
    big = cloud("cloud_1m")
    bench("write_ply", "Open3D", lambda: o3d.io.write_point_cloud(f"{D}/out.ply", big), float)
    bench("read_xyz", "Open3D", lambda: o3d.io.read_point_cloud(f"{D}/cloud_500k.xyz"), lambda c: len(c.points))
    bench("read_xyz", "NumPy", lambda: np.loadtxt(f"{D}/cloud_500k.xyz"), len)

    bench("voxel_downsample", "Open3D", lambda: big.voxel_down_sample(0.05), lambda c: len(c.points))

    p1m = pts(big)
    queries = pts(cloud("cloud_200k"))
    total = lambda d: float(d[:, -1].sum())
    bench("knn", "SciPy", lambda: cKDTree(p1m).query(queries, k=16, workers=2)[0], total)
    bench("knn", "scikit-learn",
          lambda: NearestNeighbors(n_neighbors=16, algorithm="kd_tree", n_jobs=2).fit(p1m).kneighbors(queries)[0], total)

    mid = cloud("cloud_200k")

    def normals(c):
        c.estimate_normals(o3d.geometry.KDTreeSearchParamKNN(30))
        return c

    bench("normals", "Open3D", normals, lambda c: float(np.abs(np.asarray(c.normals)[:, 2]).mean()), setup=fresh(mid))
    bench("statistical_outliers", "Open3D", lambda: mid.remove_statistical_outlier(20, 2.0),
          lambda r: len(r[1]))
    bench("radius_outliers", "Open3D", lambda: mid.remove_radius_outlier(16, 0.1), lambda r: len(r[1]))

    small = cloud("cloud_100k")
    bench("dbscan", "Open3D", lambda: small.cluster_dbscan(0.08, 10), lambda l: int(np.asarray(l).max()) + 1)
    sp = pts(small)
    bench("dbscan", "scikit-learn", lambda: DBSCAN(eps=0.08, min_samples=10, n_jobs=2).fit(sp).labels_,
          lambda l: int(l.max()) + 1)

    plane = cloud("plane_500k")
    bench("ransac_plane", "Open3D", lambda: plane.segment_plane(0.02, 3, 1000, 1.0), lambda r: len(r[1]))
    bench("farthest_points", "Open3D", lambda: small.farthest_point_down_sample(1000),
          lambda c: float(pts(c).sum()))

    other = cloud("other_200k")
    bench("cloud_distance", "Open3D", lambda: mid.compute_point_cloud_distance(other),
          lambda d: float(np.asarray(d).mean()))
    a, b = pts(mid), pts(other)
    bench("cloud_distance", "SciPy", lambda: cKDTree(b).query(a, workers=2)[0], lambda d: float(d.mean()))

    target = cloud("cloud_100k")
    normals(target)
    source = cloud("moved_100k")
    reg = o3d.pipelines.registration
    bench("icp_point_to_plane", "Open3D",
          lambda: reg.registration_icp(source, target, 0.3, np.eye(4), reg.TransformationEstimationPointToPlane(),
                                       reg.ICPConvergenceCriteria(0.0, 0.0, 30)),
          lambda r: r.inlier_rmse)

    m5 = mesh("mesh_500k")

    def vertex_normals(m):
        m.compute_vertex_normals()
        return m

    bench("vertex_normals", "Open3D", vertex_normals,
          lambda m: float(np.abs(np.asarray(m.vertex_normals)[:, 2]).mean()), setup=copy(m5))
    raw = trimesh.load(f"{D}/mesh_500k.ply", process=False)
    bench("vertex_normals", "trimesh", lambda t: t.vertex_normals, lambda n: float(np.abs(n[:, 2]).mean()),
          setup=lambda: trimesh.Trimesh(raw.vertices.copy(), raw.faces.copy(), process=False))
    bench("taubin_smoothing", "Open3D", lambda m: m.filter_smooth_taubin(10, 0.5, -0.53),
          lambda m: m.get_surface_area(), setup=copy(m5))
    bench("sample_surface", "Open3D", lambda: m5.sample_points_uniformly(1_000_000), lambda c: len(c.points))
    bench("sample_surface", "trimesh", lambda: trimesh.sample.sample_surface(raw, 1_000_000)[0], len)

    m1 = mesh("mesh_100k")
    bench("loop_subdivision", "Open3D", lambda: m1.subdivide_loop(1), lambda m: m.get_surface_area(), reps=3)
    bench("decimation", "Open3D", lambda: m1.simplify_quadric_decimation(10_000),
          lambda m: m.get_surface_area(), reps=3)
    light = trimesh.load(f"{D}/mesh_100k.ply", process=False)
    bench("decimation", "trimesh", lambda: light.simplify_quadric_decimation(face_count=10_000),
          lambda m: float(m.area), reps=3)
    bench("poisson_disk", "Open3D", lambda: m1.sample_points_poisson_disk(10_000, 5), lambda c: len(c.points), reps=3)


def more():
    """The operations that have a counterpart in Open3D and were not in the first round."""
    big, mid, small = cloud("cloud_1m"), cloud("cloud_200k"), cloud("cloud_100k")
    m1 = mesh("mesh_100k")
    m1.compute_triangle_normals()
    count_v = lambda m: len(m.vertices)
    area = lambda m: m.get_surface_area()
    # both sides read the files that Open3D writes here
    for ext in ("obj", "stl", "off"):
        o3d.io.write_triangle_mesh(f"{D}/in.{ext}", m1)
    o3d.io.write_point_cloud(f"{D}/in.pcd", big)
    for ext in ("obj", "stl", "off"):
        # STL has no shared vertices and the two libraries merge them differently: compare triangles
        count = (lambda m: len(m.triangles)) if ext == "stl" else count_v
        bench(f"read_{ext}", "Open3D", lambda: o3d.io.read_triangle_mesh(f"{D}/in.{ext}"), count)
    for ext in ("obj", "stl", "off"):
        bench(f"write_{ext}", "Open3D", lambda: o3d.io.write_triangle_mesh(f"{D}/out.{ext}", m1), float)
    bench("read_pcd", "Open3D", lambda: o3d.io.read_point_cloud(f"{D}/in.pcd"), lambda c: len(c.points))
    bench("write_pcd", "Open3D", lambda: o3d.io.write_point_cloud(f"{D}/out.pcd", big), float)
    bench("write_ply_ascii", "Open3D",
          lambda: o3d.io.write_point_cloud(f"{D}/out_ascii.ply", mid, write_ascii=True), float)
    bench("write_xyz", "Open3D", lambda: o3d.io.write_point_cloud(f"{D}/out.xyz", mid), float)

    turn = np.array([[0, -1, 0, 1], [1, 0, 0, 2], [0, 0, 1, 3], [0, 0, 0, 1.0]])
    bench("transform", "Open3D", lambda c: c.transform(turn), lambda c: float(pts(c).sum()), setup=fresh(big))
    bench("uniform_downsample", "Open3D", lambda: big.uniform_down_sample(10), lambda c: len(c.points))
    bench("random_downsample", "Open3D", lambda: big.random_down_sample(0.1), lambda c: len(c.points))
    bench("nn_distance", "Open3D", lambda: mid.compute_nearest_neighbor_distance(),
          lambda d: float(np.asarray(d).mean()))
    bench("mean_covariance", "Open3D", lambda: big.compute_mean_and_covariance(), lambda r: float(np.trace(r[1])))
    bench("mahalanobis", "Open3D", lambda: big.compute_mahalanobis_distance(),
          lambda d: float(np.asarray(d).mean()))
    bench("voxel_grid", "Open3D", lambda: o3d.geometry.VoxelGrid.create_from_point_cloud(big, 0.05),
          lambda g: len(g.get_voxels()))

    target = cloud("cloud_100k")
    source = cloud("moved_100k")
    reg = o3d.pipelines.registration
    bench("icp_point_to_point", "Open3D",
          lambda: reg.registration_icp(source, target, 0.3, np.eye(4), reg.TransformationEstimationPointToPoint(),
                                       reg.ICPConvergenceCriteria(0.0, 0.0, 30)),
          lambda r: r.inlier_rmse)

    bench("surface_area", "Open3D", lambda: m1.get_surface_area(), float)
    bench("manifold_checks", "Open3D",
          lambda: (m1.is_edge_manifold(False), m1.is_vertex_manifold(), m1.is_orientable()), sum, reps=3)
    bench("connected_components", "Open3D", lambda: m1.cluster_connected_triangles(), lambda r: len(r[1]))
    bench("simple_smoothing", "Open3D", lambda m: m.filter_smooth_simple(10), area, setup=copy(m1))
    bench("laplacian_smoothing", "Open3D", lambda m: m.filter_smooth_laplacian(10, 0.5), area, setup=copy(m1))
    bench("midpoint_subdivision", "Open3D", lambda: m1.subdivide_midpoint(1), area, reps=3)
    bench("vertex_clustering", "Open3D", lambda: m1.simplify_vertex_clustering(0.1), count_v)
    soup = o3d.io.read_triangle_mesh(f"{D}/mesh_100k.ply")
    faces = np.asarray(soup.triangles)
    soup = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(np.asarray(soup.vertices)[faces.ravel()]),
                                     o3d.utility.Vector3iVector(np.arange(faces.size).reshape(-1, 3)))
    bench("weld_vertices", "Open3D", lambda m: m.remove_duplicated_vertices(), count_v, setup=copy(soup))


def reconstruction_and_matching():
    reg = o3d.pipelines.registration
    near = o3d.geometry.KDTreeSearchParamHybrid(0.3, 100)

    def prepared(name, centre):
        c = cloud(name)
        c.estimate_normals(o3d.geometry.KDTreeSearchParamKNN(20))
        c.orient_normals_towards_camera_location(centre)
        return c

    # normals point towards the middle of each shape, which moved with it
    source = prepared("match_source", np.array([2.0, -1.0, 0.5]))
    target = prepared("match_target", np.zeros(3))
    bench("fpfh", "Open3D", lambda: reg.compute_fpfh_feature(target, near),
          lambda f: float((np.asarray(f.data) ** 2).mean()))
    fs, ft = reg.compute_fpfh_feature(source, near), reg.compute_fpfh_feature(target, near)

    def match():
        return reg.registration_ransac_based_on_feature_matching(
            source, target, fs, ft, True, 0.1, reg.TransformationEstimationPointToPoint(False), 3,
            [reg.CorrespondenceCheckerBasedOnEdgeLength(0.9), reg.CorrespondenceCheckerBasedOnDistance(0.1)],
            reg.RANSACConvergenceCriteria(100000, 0.999))

    bench("global_registration", "Open3D", match, lambda r: rotation_error(r.transformation))

    torus = o3d.io.read_point_cloud(f"{D}/torus_50k.ply")
    bench("poisson", "Open3D",
          lambda: o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(torus, depth=7)[0],
          lambda m: torus_error(np.asarray(m.vertices)), reps=3)


def rotation_error(found):
    """Degrees between the found motion and the one that undoes what data.py did."""
    axis = np.array([0.3, 1.0, 0.4]) / np.linalg.norm([0.3, 1.0, 0.4])
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    turn = np.eye(3) + np.sin(2.2) * k + (1 - np.cos(2.2)) * k @ k
    cos = (np.trace(np.asarray(found)[:3, :3] @ turn) - 1) / 2
    return float(np.degrees(np.arccos(np.clip(cos, -1, 1))))


def torus_error(v):
    """Mean distance of the vertices to the true torus."""
    ring = np.hypot(v[:, 0], v[:, 1]) - 2
    return float(np.abs(np.hypot(ring, v[:, 2]) - 0.6).mean())


if __name__ == "__main__":
    main()
    more()
    reconstruction_and_matching()
