<div align="center">

<img src="docs/media/logo.svg" alt="redfacet logo: a Möbius strip made of red facets" width="260">

# redfacet

### 3D data processing and visualization, written in [Blood](https://github.com/anomalyco/blood)

[![CI](https://github.com/leomariga/redfacet/actions/workflows/ci.yml/badge.svg)](https://github.com/leomariga/redfacet/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-0.1.0-cc2f49)
![Blood](https://img.shields.io/badge/Blood-0.0.28-8a1c2c)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-555)
![License](https://img.shields.io/badge/license-MIT-2ea44f)

[**Performance**](#-performance) · [**Algorithms**](#-algorithms-step-by-step) · [**Quick start**](#-quick-start) · [**API**](docs/api.md)

</div>

**redfacet** is a library for **point clouds** and **triangle meshes**: read and write the common
3D formats, clean and measure scans, find planes and clusters, align them, simplify and smooth
surfaces, and see the result in its own viewer. The core is pure Blood; only the window and OpenGL
layer is C.

## ⚡ Performance

![Time of redfacet and other libraries in twelve operations](docs/media/performance.png)

<div align="center">

🧪 Same input files · ⏱️ median of 5 runs · ✅ results checked against a reference · 🖥️ 2 vCPUs

⚖️ Poisson reconstruction is faster but **less accurate** than Open3D's (mean error 0.0018 vs 0.0003 on a torus of tube radius 0.6)

[**All 47 operations, versions and method →**](docs/benchmarks.md) · reproduce with `make bench`

</div>

## 🎬 Algorithms, step by step

| **RANSAC plane segmentation**<br><sub>Fischler & Bolles, 1981</sub> | **DBSCAN clustering**<br><sub>Ester et al., 1996</sub> |
|:---:|:---:|
| ![RANSAC plane segmentation, step by step](docs/media/ransac.gif) | ![DBSCAN clustering, step by step](docs/media/dbscan.gif) |
| **ICP registration**<br><sub>Besl & McKay, 1992</sub> | **Normal estimation**<br><sub>Hoppe et al., 1992</sub> |
| ![ICP registration, step by step](docs/media/icp.gif) | ![Normal estimation, step by step](docs/media/normals.gif) |
| **Farthest point sampling**<br><sub>Eldar et al., 1997</sub> | **Voxel downsampling**<br><sub>uniform grid</sub> |
| ![Farthest point sampling, step by step](docs/media/farthest.gif) | ![Voxel downsampling, step by step](docs/media/voxels.gif) |
| **Quadric decimation**<br><sub>Garland & Heckbert, 1997</sub> | **Taubin smoothing**<br><sub>Taubin, 1995</sub> |
| ![Quadric decimation, step by step](docs/media/decimation.gif) | ![Taubin smoothing, step by step](docs/media/smoothing.gif) |
| **Global registration** (FPFH + RANSAC)<br><sub>Rusu et al., 2009</sub> | **Poisson surface reconstruction**<br><sub>Kazhdan et al., 2006</sub> |
| ![Global registration, step by step](docs/media/global.gif) | ![Poisson reconstruction, step by step](docs/media/poisson.gif) |

## 🚀 Quick start

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
sudo apt install clang libglfw3-dev libgl-dev     # Debian and Ubuntu
```

| System | Viewer needs | Status |
|---|---|---|
| 🐧 Linux | `libglfw3-dev`, OpenGL 3.3 | ✅ tested |
| 🍎 macOS 15+, Apple Silicon | Xcode Command Line Tools, `brew install glfw` | 🧪 not yet tested on a Mac |
| 🪟 Windows 10/11 x86-64 | LLVM and Visual Studio Build Tools ([Blood guide](https://github.com/anomalyco/blood/blob/main/docs/windows-bootstrap.md)); GLFW is included | 🧪 experimental, not yet tested on Windows |

Create `package.blood`:

```blood
Package {
    name: "app"
    src: "."
    caps: [.Fs, .Stdio, .Scheduler]
    deps: [
        Dep { name: "redfacet", source: .Git { url: "https://github.com/leomariga/redfacet", tag: "v0.1.0", path: "core" }, caps: [.Fs, .Scheduler] },
        Dep { name: "viz", source: .Git { url: "https://github.com/leomariga/redfacet", tag: "v0.1.0", path: "view" }, caps: [.Fs, .Stdio, .Scheduler], allow_ffi: true },
        // only if your code names matrices or images (math.DMat4, image.Error)
        Dep { name: "math", source: .Blood },
        Dep { name: "image", source: .Blood },
    ]
}
```

And `main.blood`:

```blood
namespace app

pub fn main() needs { std.sys.Stdio } {
    provide { viz.Gpu, std.sys.Host, std.tasks.PoolTasks } {
        try {
            // a ball, sampled into points; try redfacet.read_point_cloud("scan.ply") instead
            let ball = redfacet.TriangleMesh.sphere(1.0, 30u64)
            let cloud = ball.sample_points_uniformly(20000u64, 1u64)?

            let small = cloud.voxel_down_sample(0.05)?
            small.estimate_normals(.Knn { k: 20u64 })
            redfacet.write_point_cloud("ball.ply", small, false)?

            viz.draw([.Cloud(small)])?
        } catch {
            _ => std.sys.Stdio.eprintln("something went wrong"),
        }
    }
}
```

```sh
blood pkg lock
blood run --release app.main
```

## 🧰 Features

| | |
|---|---|
| 📂 **Files** | PLY · PCD · XYZ · PTS · OBJ · STL · OFF |
| ☁️ **Point clouds** | downsampling · normals · outlier removal · DBSCAN · RANSAC · distances · bounding boxes |
| 🔺 **Meshes** | primitives · smoothing · subdivision · decimation · sampling · topology checks · cleanup |
| 🎯 **Search and alignment** | k-d tree · ICP point-to-point and point-to-plane · FPFH global registration |
| 🏗️ **Reconstruction** | Poisson surface reconstruction |
| 🧊 **Also** | voxel grids · line sets |
| 🖼️ **Viewer** | interactive window · off-screen PNG rendering |

<details>
<summary><b>🖱️ Viewer controls</b></summary>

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

</details>

<details>
<summary><b>📸 Rendering without a window</b></summary>

```blood
let renderer = viz.Renderer.open(1280u32, 720u32, [.Mesh(mesh)], viz.Style { show_edges: true })?
let camera = renderer.camera()
camera.orbit(0.4, 0.3)
viz.save_png("mesh.png", renderer.render(camera)?)?
renderer.close()
```

</details>

## 🗺️ Roadmap

- [ ] Viewer verified on real macOS and Windows machines
- [ ] Adaptive (octree) Poisson reconstruction and ball pivoting
- [ ] RGB-D and TSDF integration
- [ ] Ray queries, materials and textures

## 🛠️ Development

Only Docker is needed:

```sh
make build-image && make check test
make media          # animations
make bench          # benchmarks
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

<div align="center">
<sub><a href="LICENSE">MIT</a> © Leonardo Mariga · API design inspired by <a href="https://www.open3d.org">Open3D</a>, an unaffiliated project</sub>
</div>
