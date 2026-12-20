"""Read the three Gmsh 2.2 ASCII meshes. Write a CSV or an SVG to stdout."""

import csv
import math
import sys
from pathlib import Path


def measure(path, angle, width, height, cy):
    lines = path.read_text().splitlines()
    if lines[1] != "2.2 0 8":
        raise ValueError("Generate an ASCII mesh with -format msh2")
    names = {}
    for line in lines[
        lines.index("$PhysicalNames") + 2 : lines.index("$EndPhysicalNames")
    ]:
        dim, tag, name = line.split()
        names[int(dim), int(tag)] = name.strip('"')
    nodes = {}
    for line in lines[lines.index("$Nodes") + 2 : lines.index("$EndNodes")]:
        i, x, y, _ = line.split()
        nodes[int(i)] = (float(x), float(y))
    ring = set()
    edges = []
    area = {"Fluid": 0.0, "EllipseVolume": 0.0}
    vertices = {name: set() for name in area}
    edge_nodes = set()
    labels = set()
    for line in lines[lines.index("$Elements") + 2 : lines.index("$EndElements")]:
        _, kind, ntags, *values = map(int, line.split())
        if kind not in (1, 2):
            raise ValueError("Expected first-order lines and triangles")
        name = names[kind, values[0]]
        labels.add(name)
        points = [nodes[i] for i in values[ntags:]]
        if kind == 2:
            vertices[name].update(values[ntags:])
            (x, y), (a, b), (u, v) = points
            area[name] += abs((a - x) * (v - y) - (b - y) * (u - x)) / 2
        elif name == "EllipseSurface":
            edge_nodes.update(values[ntags:])
            ring.update(points)
            edges.append(points)
    if labels != {"Top", "Walls", "Bottom", "EllipseSurface", *area}:
        raise ValueError("Unexpected physical groups")
    if not edge_nodes or vertices["Fluid"] & vertices["EllipseVolume"] != edge_nodes:
        raise ValueError("The fluid and the solid must share every interface node")
    if len(edges) != len(ring) or not math.isclose(sum(area.values()), width * height):
        raise ValueError("Check boundary connectivity and total area")
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    a, b = width / 8, width / 16
    for px, py in ring:
        x, y = px - width / 2, py - cy
        radius = ((c * x + s * y) / a) ** 2 + ((c * y - s * x) / b) ** 2
        if not math.isclose(radius, 1, abs_tol=1e-5):
            raise ValueError("Check centre, orientation and semiaxes")
    xs = [p[0] for p in ring]
    projected = 2 * math.hypot(a * c, b * s)
    row = (
        angle,
        width,
        height,
        cy,
        len(edges),
        projected,
        (max(xs) - min(xs)),
        100 * projected / width,
        math.pi * a * b,
        area["EllipseVolume"],
    )
    return row, edges


def plot(studies):
    print('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 400" role="img">')
    print("<title>Initial body width as a fraction of channel width</title>")
    print(
        "<desc>Three meshes centred on the particle, each scaled by its channel width. The orange line measures the projected width.</desc>"
    )
    print('<rect width="960" height="400" fill="#f3f8fc"/>')
    print('<g font-family="system-ui, sans-serif" fill="#183750" text-anchor="middle">')
    for index, (row, edges) in enumerate(studies):
        angle, width, _, cy = row[:4]
        cx = 160 + index * 320
        print(f'<text x="{cx}" y="48" font-size="29" font-weight="600">{angle}°</text>')
        print(f'<path d="M{cx - 142} 76v196h284V76" fill="#d9eaf4"/>')
        print(
            f'<path d="M{cx - 142} 76v196 M{cx + 142} 76v196" stroke="#396183" stroke-width="5"/>'
        )

        # A horizontal crop at the initial centre. Both axes have the same scale.
        def screen(p, cx=cx, width=width, cy=cy):
            return f"{cx + 284 * (p[0] / width - 0.5):.2f},{166 - 284 * (p[1] - cy) / width:.2f}"

        for p, q in edges:
            print(
                f'<path d="M{screen(p)} L{screen(q)}" stroke="#00656b" stroke-width="3" stroke-linecap="round"/>'
            )
        span = row[5] * 284 / width
        print(
            f'<path d="M{cx - span / 2:.2f} 246h{span:.2f} M{cx - span / 2:.2f} 236v20 M{cx + span / 2:.2f} 236v20" stroke="#bd4f19" stroke-width="4"/>'
        )
        print(
            f'<text x="{cx}" y="327" font-size="35" font-weight="650">{row[7]:.2f}%</text>'
        )
        print(f'<text x="{cx}" y="368" font-size="24">{row[4]} edges</text>')
    print("</g></svg>")


if __name__ == "__main__":
    studies = [
        measure(Path("falling_ellipse" + suffix + ".msh"), *case)
        for suffix, case in [
            ("_horizontal", (0, 2, 6, 4)),
            ("", (45, 0.4, 2.8, 2.4)),
            ("_vertical", (90, 2, 6, 4)),
        ]
    ]
    if "--svg" in sys.argv:
        plot(studies)
    else:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            [
                "angle_deg",
                "width_cm",
                "height_cm",
                "centre_y_cm",
                "edges",
                "span_cm",
                "mesh_span_cm",
                "blockage_pct",
                "area_cm2",
                "mesh_area_cm2",
            ]
        )
        for row, _ in studies:
            writer.writerow([f"{x:.10g}" for x in row])
