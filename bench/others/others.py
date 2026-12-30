"""Times more libraries on the main operations, with the same data and parameters as the Open3D run."""
import statistics
import sys
import time

import numpy as np

D = "build/bench"


def bench(name, library, run, check, setup=None, reps=5):
    try:
        times, result = [], None
        for i in range(reps + 1):
            arg = setup() if setup else None
            start = time.perf_counter()
            result = run(arg) if setup else run()
            if i > 0:
                times.append((time.perf_counter() - start) * 1000)
        print(f"RESULT\t{name}\t{library}\t{statistics.median(times):.3f}\t{check(result):.6g}", flush=True)
    except Exception as error:  # reported, not hidden
        print(f"{name} {library}: {type(error).__name__}: {error}", file=sys.stderr)


def read_ply(name):
    with open(f"{D}/{name}.ply", "rb") as f:
        counts = {}
        while (line := f.readline().decode().split())[0] != "end_header":
            if line[0] == "element":
                counts[line[1]] = int(line[2])
        v = np.frombuffer(f.read(counts["vertex"] * 24), "<f8").reshape(-1, 3).copy()
        if "face" not in counts:
            return v
        faces = np.frombuffer(f.read(), dtype=[("n", "u1"), ("v", "<u4", 3)])
        return v, faces["v"].astype(np.int32).copy()


def area(v, f):
    v, f = np.asarray(v), np.asarray(f)
    return float(np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1).sum() / 2)


def export():
    """Float32 copies of the clouds for the C++ program."""
    for name in ("cloud_1m", "cloud_200k", "plane_500k"):
        read_ply(name).astype("<f4").tofile(f"{D}/{name}.bin")


def main():
    import igl
    import meshoptimizer
    import point_cloud_utils as pcu
    import pymeshlab
    import small_gicp
    import vtk
    from pykdtree.kdtree import KDTree
    from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy

    big, mid, other = read_ply("cloud_1m"), read_ply("cloud_200k"), read_ply("other_200k")
    bench("voxel_downsample", "small_gicp", lambda: small_gicp.voxelgrid_sampling(big, 0.05, num_threads=2),
          lambda c: c.size())
    bench("knn", "pykdtree", lambda: KDTree(big).query(mid, k=16)[0], lambda d: float(d[:, -1].sum()))

    def normals(c):
        small_gicp.estimate_normals(c, num_neighbors=30, num_threads=2)
        return c

    bench("normals", "small_gicp", normals, lambda c: float(np.abs(c.normals()[:, 2]).mean()),
          setup=lambda: small_gicp.PointCloud(mid))
    bench("cloud_distance", "pykdtree", lambda: KDTree(other).query(mid)[0], lambda d: float(d.mean()))

    target = small_gicp.PointCloud(read_ply("cloud_100k"))
    normals(target)
    source = small_gicp.PointCloud(read_ply("moved_100k"))
    bench("icp_point_to_plane", "small_gicp",
          lambda: small_gicp.align(target, source, small_gicp.KdTree(target, num_threads=2),
                                   registration_type="PLANE_ICP", max_correspondence_distance=0.3,
                                   num_threads=2, max_iterations=30),
          lambda r: r.iterations)

    v5, f5 = read_ply("mesh_500k")
    v1, f1 = read_ply("mesh_100k")

    def polydata(v, f):
        points = vtk.vtkPoints()
        points.SetData(numpy_to_vtk(v, deep=True))
        cells = vtk.vtkCellArray()
        connectivity = np.column_stack([np.full(len(f), 3), f]).astype(np.int64).ravel()
        cells.SetCells(len(f), numpy_to_vtkIdTypeArray(connectivity, deep=True))
        data = vtk.vtkPolyData()
        data.SetPoints(points)
        data.SetPolys(cells)
        return data

    def filtered(kind, data, **settings):
        f = kind()
        f.SetInputData(data)
        for key, value in settings.items():
            getattr(f, "Set" + key)(value)
        f.Update()
        return f.GetOutput()

    def meshlab(v, f):
        ms = pymeshlab.MeshSet()
        ms.add_mesh(pymeshlab.Mesh(v, f))
        return ms

    def meshlab_area(ms):
        return area(ms.current_mesh().vertex_matrix(), ms.current_mesh().face_matrix())

    def vtk_area(d):
        return area(vtk_to_numpy(d.GetPoints().GetData()),
                    vtk_to_numpy(d.GetPolys().GetConnectivityArray()).reshape(-1, 3))

    d5, d1 = polydata(v5, f5), polydata(v1, f1)
    mean_z = lambda n: float(np.abs(np.asarray(n)[:, 2]).mean())

    bench("vertex_normals", "libigl", lambda: igl.per_vertex_normals(v5, f5), mean_z)
    bench("vertex_normals", "VTK",
          lambda: filtered(vtk.vtkPolyDataNormals, d5, Splitting=False, Consistency=False),
          lambda d: mean_z(vtk_to_numpy(d.GetPointData().GetNormals())))

    def ml_normals(ms):
        ms.compute_normal_per_vertex()
        return ms

    bench("vertex_normals", "MeshLab", ml_normals, lambda ms: mean_z(ms.current_mesh().vertex_normal_matrix()),
          setup=lambda: meshlab(v5, f5))

    def taubin(ms):
        ms.apply_coord_taubin_smoothing(lambda_=0.5, mu=-0.53, stepsmoothnum=10)
        return ms

    bench("taubin_smoothing", "MeshLab", taubin, meshlab_area, setup=lambda: meshlab(v5, f5))

    bench("loop_subdivision", "libigl", lambda: igl.loop(v1, f1), lambda r: area(r[0], r[1]), reps=3)
    bench("loop_subdivision", "VTK",
          lambda: filtered(vtk.vtkLoopSubdivisionFilter, d1, NumberOfSubdivisions=1), vtk_area, reps=3)

    def ml_loop(ms):
        ms.meshing_surface_subdivision_loop(iterations=1, threshold=pymeshlab.PercentageValue(0))
        return ms

    bench("loop_subdivision", "MeshLab", ml_loop, meshlab_area, setup=lambda: meshlab(v1, f1), reps=3)

    indices = f1.astype(np.uint32).ravel()
    positions = v1.astype(np.float32)

    def meshopt():
        out = np.zeros_like(indices)
        n = meshoptimizer.simplify(out, indices, positions, target_index_count=30_000, target_error=1e9)
        return out[:n].reshape(-1, 3)

    bench("decimation", "meshoptimizer", meshopt, lambda f: area(v1, f), reps=3)
    bench("decimation", "VTK", lambda: filtered(vtk.vtkQuadricDecimation, d1, TargetReduction=0.9), vtk_area, reps=3)

    def ml_decimate(ms):
        ms.meshing_decimation_quadric_edge_collapse(targetfacenum=10_000)
        return ms

    bench("decimation", "MeshLab", ml_decimate, meshlab_area, setup=lambda: meshlab(v1, f1), reps=3)

    bench("sample_surface", "libigl", lambda: igl.random_points_on_mesh(1_000_000, v5, f5),
          lambda r: len(r[0]))

    def pcu_sample():
        faces, weights = pcu.sample_mesh_random(v5, f5, 1_000_000)
        return pcu.interpolate_barycentric_coords(f5, faces, weights, v5)

    bench("sample_surface", "Point Cloud Utils", pcu_sample, len)
    bench("poisson_disk", "Point Cloud Utils", lambda: pcu.sample_mesh_poisson_disk(v1, f1, 10_000),
          lambda r: len(r[0]), reps=3)

    def stl_reader():
        r = vtk.vtkSTLReader()
        r.SetFileName(f"{D}/in.stl")
        r.Update()
        return r.GetOutput()

    def obj_reader():
        r = vtk.vtkOBJReader()
        r.SetFileName(f"{D}/in.obj")
        r.Update()
        return r.GetOutput()

    def ml_load(path):
        ms = pymeshlab.MeshSet()
        ms.load_new_mesh(path)
        return ms

    for ext, reader in (("obj", obj_reader), ("stl", stl_reader)):
        bench(f"read_{ext}", "VTK", reader, lambda d: d.GetNumberOfCells())
        bench(f"read_{ext}", "MeshLab", lambda: ml_load(f"{D}/in.{ext}"), lambda ms: ms.current_mesh().face_number())
        bench(f"read_{ext}", "libigl", lambda: igl.read_triangle_mesh(f"{D}/in.{ext}"), lambda r: len(r[1]))


if __name__ == "__main__":
    export() if sys.argv[1:] == ["export"] else main()
