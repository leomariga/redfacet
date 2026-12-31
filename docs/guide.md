# Guide

How to install redfacet and use its main features. Every function below is compiled and run by
`make check-docs`. The full list of functions is in the [API reference](api.md).

## Install

redfacet needs [Blood](https://github.com/anomalyco/blood) 0.0.28 and a C compiler. The viewer also
needs GLFW and OpenGL (on Windows GLFW is included).

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
sudo apt install clang libglfw3-dev libgl-dev     # Debian and Ubuntu
brew install glfw                                 # macOS
```

Create `package.blood` in an empty folder. `redfacet` is the library and `viz` is the viewer; leave
`viz` out if you do not draw.

```blood
Package {
    name: "app"
    src: "."
    caps: [.Fs, .Stdio, .Scheduler]
    deps: [
        Dep { name: "redfacet", source: .Git { url: "https://github.com/leomariga/redfacet", tag: "v0.1.0", path: "core" }, caps: [.Fs, .Scheduler] },
        Dep { name: "viz", source: .Git { url: "https://github.com/leomariga/redfacet", tag: "v0.1.0", path: "view" }, caps: [.Fs, .Stdio, .Scheduler], allow_ffi: true },
        Dep { name: "math", source: .Blood },
        Dep { name: "image", source: .Blood },
    ]
}
```

## First program

Put this in `main.blood`:

```blood
namespace app

pub fn main() needs { std.sys.Stdio } {
    provide { std.sys.Host, std.tasks.PoolTasks } {
        try {
            first_steps()?
        } catch {
            _ => std.sys.Stdio.eprintln("something went wrong"),
        }
    }
}

fn first_steps() needs { std.sys.Fs, std.tasks.Tasks } fails { std.sys.IoError, redfacet.Error } {
    // a ball, sampled into points
    let ball = redfacet.TriangleMesh.sphere(1.0, 30u64)
    let cloud = ball.sample_points_uniformly(20000u64, 1u64)?

    let small = cloud.voxel_down_sample(0.05)?
    small.estimate_normals(.Knn { k: 20u64 })
    redfacet.write_point_cloud("ball.ply", small, false)?
}
```

```sh
blood pkg lock
blood run --release app.main
```

Three things to know about Blood when reading these examples:

- `needs { .. }` lists what a function uses, such as files (`std.sys.Fs`) or threads
  (`std.tasks.Tasks`). `provide` supplies them, usually once, in `main`.
- `fails { .. }` lists the errors it can return. `?` passes an error up and `try`/`catch` handles it.
- Integer literals carry their type, such as `20u64`.

## Read and write files

The format comes from the extension. Point clouds: PLY, PCD, XYZ, XYZN, XYZRGB and PTS. Meshes: PLY,
OBJ, STL and OFF. The last argument of the writers asks for text instead of binary.

```blood
fn convert() needs { std.sys.Fs } fails { std.sys.IoError, redfacet.Error } {
    let mesh = redfacet.read_triangle_mesh("part.stl")?
    redfacet.write_triangle_mesh("part.obj", mesh, true)?

    let cloud = redfacet.read_point_cloud("part.stl")?     // the vertices of the mesh
    redfacet.write_point_cloud("part.pcd", cloud, false)?
}
```

## Clean up a point cloud

Downsample, remove outliers and estimate normals. A k-d tree is built for you.

```blood
fn clean(cloud: redfacet.PointCloud) -> redfacet.PointCloud needs { std.tasks.Tasks } fails { redfacet.Error } {
    let small = cloud.voxel_down_sample(0.02)?

    // drop points that sit far from their 20 neighbours
    let kept = small.remove_statistical_outlier(20u64, 2.0)?.cloud

    kept.estimate_normals(.Hybrid { radius: 0.1, max_nn: 30u64 })
    kept.orient_normals_towards(redfacet.vec3(0.0, 0.0, 5.0))?     // where the scanner was
    kept
}
```

## Find planes and clusters

`segment_plane` runs RANSAC and `cluster_dbscan` groups what is close together. Together they separate
the objects on a table.

```blood
fn split_scene(cloud: redfacet.PointCloud) -> u64 fails { redfacet.Error } {
    // distance threshold, iterations, probability, seed
    let plane = cloud.segment_plane(0.02, 1000u64, 0.999, 1u64)?
    let objects = cloud.select_by_index(plane.inliers.view_of(), true)     // all but the plane

    // one label per point: 0, 1, 2... and -1 for noise
    let labels = objects.cluster_dbscan(0.12, 10u64)?
    let groups = 0u64
    for label in labels {
        if label >= 0i32 && label.to_u64() + 1u64 > groups { groups = label.to_u64() + 1u64 }
    }
    groups
}
```

## Align two clouds

When the two clouds are already close, ICP is enough:

```blood
fn refine(source: redfacet.PointCloud, target: redfacet.PointCloud, start: math.DMat4) -> redfacet.Registration needs { std.tasks.Tasks } fails { redfacet.Error } {
    // point-to-plane needs normals on the target
    redfacet.registration_icp(source, target, 0.1, start, .PointToPlane, redfacet.IcpCriteria { max_iteration: 50u64 })?
}
```

When they start anywhere, match FPFH descriptors first and refine with ICP. Both clouds need normals.

```blood
fn align(source: redfacet.PointCloud, target: redfacet.PointCloud) -> redfacet.Registration needs { std.tasks.Tasks } fails { redfacet.Error } {
    let fs = redfacet.compute_fpfh(source, .Radius { radius: 0.4 })?
    let ft = redfacet.compute_fpfh(target, .Radius { radius: 0.4 })?
    let pairs = redfacet.match_features(fs, ft, true)?

    let rough = redfacet.registration_ransac(source, target, pairs.view_of(), redfacet.RansacOptions { max_distance: 0.15 })?
    refine(source, target, rough.transformation)?
}
```

`fitness` in the result is the share of source points that found a partner, and `inlier_rmse` is how
far apart the partners are. The distances above suit objects about two units across; scale them to
your data.

## Work with meshes

Create primitives or read a file, then smooth, simplify, subdivide or measure.

```blood
// `mut` because the mesh is changed in place
fn lighten(mut mesh: redfacet.TriangleMesh) -> redfacet.TriangleMesh fails { redfacet.Error } {
    mesh.remove_duplicated_vertices()
    mesh.filter_smooth_taubin(10u64, 0.5, -0.53)

    let light = mesh.simplify_quadric_decimation(mesh.triangles.len() / 4u64)?
    light.compute_vertex_normals()     // the viewer needs them for lighting
    light
}

fn measure(mesh: redfacet.TriangleMesh) -> f64 fails { redfacet.Error } {
    // volume is defined for closed surfaces only
    if mesh.is_watertight() { mesh.volume()? } else { mesh.surface_area() }
}
```

## Reconstruct a surface

Poisson reconstruction turns points with outward normals into a closed mesh. `depth` sets the grid
resolution, from 4 to 8.

```blood
fn surface(cloud: redfacet.PointCloud) -> redfacet.TriangleMesh fails { redfacet.Error } {
    let result = redfacet.reconstruct_poisson(cloud, redfacet.PoissonOptions { depth: 7u64 })?
    result.mesh.compute_vertex_normals()
    result.mesh
}
```

It is fast but less accurate than Open3D's octree solver: see the [benchmarks](benchmarks.md).

## Show it

`viz.draw` opens a window that stays until you close it. Programs that draw also provide `viz.Gpu`:
`provide { viz.Gpu, std.sys.Host, std.tasks.PoolTasks }`.

```blood
fn show(move cloud: redfacet.PointCloud, move mesh: redfacet.TriangleMesh) needs { viz.Gpu, std.sys.Fs, std.sys.Stdio } fails { viz.Error, std.sys.IoError, image.Error } {
    viz.draw([.Cloud(cloud), .Mesh(mesh)])?
}
```

To save a picture without opening a window:

```blood
fn snapshot(move mesh: redfacet.TriangleMesh) needs { viz.Gpu, std.sys.Fs } fails { viz.Error, std.sys.IoError, image.Error } {
    let renderer = viz.Renderer.open(1280u32, 720u32, [.Mesh(mesh)], viz.Style { show_edges: true })?
    let camera = renderer.camera()
    camera.orbit(0.4, 0.3)
    viz.save_png("mesh.png", renderer.render(camera)?)?
    renderer.close()
}
```

| Input | Action |
|---|---|
| Left drag | Rotate |
| Right or middle drag, Shift + drag | Pan |
| Wheel | Zoom |
| `R` | Reset the view |
| `C` | Colours: own, height, normals |
| `W` `E` `F` | Wireframe, triangle edges, flat shading |
| `L` `A` | Lighting, coordinate axes |
| `+` `-` | Point size |
| `P` | Save a screenshot |
| `H`, `Q` | Help, quit |
