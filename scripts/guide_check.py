"""Copies the Blood examples of docs/guide.md into a package, so that they can be compiled and run.

`make check-docs` runs it next to copies of `core` and `view`, outside the workspace.
"""
import os
import re
import shutil

OUT = "build/guide-check"

# `first_steps` is called by the guide's own `main`; these call every other function.
RUNNER = """
pub fn run_all() needs { viz.Gpu, std.sys.Fs, std.sys.Stdio, std.tasks.Tasks } fails { std.sys.IoError, redfacet.Error, viz.Error, image.Error } {
    first_steps()?
    redfacet.write_triangle_mesh("part.stl", redfacet.TriangleMesh.torus(1.0, 0.4, 40u64, 20u64), false)?
    convert()?
    let ball = redfacet.TriangleMesh.torus(1.0, 0.4, 60u64, 30u64)
    let cloud = ball.sample_points_uniformly(8000u64, 1u64)?
    let cleaned = clean(cloud)?
    assert cleaned.has_normals()
    assert split_scene(cloud)? > 0u64
    let other = ball.sample_points_uniformly(8000u64, 2u64)?
    other.estimate_normals(.Knn { k: 20u64 })
    assert align(cleaned, other)?.fitness > 0.5
    let light = lighten(mut ball)?
    assert measure(light)? > 0.0
    assert surface(cleaned)?.triangles.len() > 0u64
    snapshot(move light)?
    std.sys.Stdio.eprintln("guide examples ran")
}
"""


def main():
    text = open("docs/guide.md").read()
    blocks = re.findall(r"```blood\n(.*?)```", text, re.S)
    code = [b for b in blocks if not b.startswith("Package")]
    source = "\n".join(code).replace("std.sys.Host, std.tasks.PoolTasks } {", "viz.Gpu, std.sys.Host, std.tasks.PoolTasks } {")
    source = source.replace("first_steps()?\n        } catch", "run_all()?\n        } catch")
    source = source.replace('_ => std.sys.Stdio.eprintln("something went wrong"),',
                            '_ => { std.sys.Stdio.eprintln("something went wrong"); assert false }')
    package = [b for b in blocks if b.startswith("Package")][0]
    # check against the code in this checkout, not against the released tag
    package = re.sub(r'\.Git \{[^}]*path: "(core|view)" \}', r'.Path { path: "../\1" }', package)
    package = package.replace('name: "app"', 'name: "app"\n    test_caps: [.Fs]')
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    open(f"{OUT}/package.blood", "w").write(package)
    open(f"{OUT}/main.blood", "w").write(source + RUNNER)


if __name__ == "__main__":
    main()
