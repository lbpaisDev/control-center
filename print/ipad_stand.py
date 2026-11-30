# iPad 2 desk stand (landscape) with a cable tunnel. Parametric FreeCAD script.
#
# Run headless:  freecadcmd ipad_stand.py   (or via the freecad MCP execute_code_headless)
# Writes ipad_stand.FCStd and ipad_stand.stl next to this file, then prints the checks.
#
# Coordinates = PRINT POSE = use pose (it prints standing on its base, no supports):
#   X = width (along the iPad's long edge), Y = depth (front y=0 -> back), Z = up.
# Side profile (YZ), extruded along X:
#
#            backrest (leans back TILT deg)
#           /
#      iPad/   brace
#     ____/ ___/        cable tunnel = the hollow triangle under the backrest, open at both ends;
#  lip|  |/   /\        the cable enters at the left end (plug side) and leaves through the
#  ---+--+---+--+---    slot in the brace foot at the back centre.
#
import math
import os
import sys

import FreeCAD as App
import Part

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, r"C:\Users\lbpais\.claude\skills\3d-print-design")
import fdm_checks as fc  # noqa: E402

# ---------------------------------------------------------------- parameters (mm, degrees)
IPAD_W, IPAD_H, IPAD_T = 241.2, 185.7, 8.8   # iPad 2 (Apple spec), landscape: W along X
W = 100.0          # stand width (iPad overhangs ~70 mm each side: the plug on the left is free)
TILT = 20.0        # backrest lean from vertical
BASE_T = 3.6       # base thickness (9 layers)
D = 150.0          # base depth incl. the tail behind the brace (stability against taps)
BRACE_Y = 115.0    # where the brace meets the base (keeps the brace under 45 deg from vertical)
LIP_T = 4.0        # front lip thickness
LIP_H = 10.0       # lip height above the ledge floor (stays below the screen: bezel ~20 mm)
GAP = 10.5         # ledge width between lip and backrest (iPad tilted needs 8.8/cos20 = 9.4)
BACK_T = 5.0       # backrest thickness
BACK_L = 125.0     # backrest length along the incline (~2/3 of the iPad height)
BRACE_T = 3.6      # brace thickness
BRACE_AT = 100.0   # where the brace meets the backrest, along the incline
SLOT_W, SLOT_H = 9.0, 9.0   # cable exit slot in the brace foot (bridge 9 mm, anchored both sides)
CH = 1.5           # chamfer on the lip top

t = math.radians(TILT)
U = App.Vector(0, math.sin(t), math.cos(t))    # up the backrest
N = App.Vector(0, math.cos(t), -math.sin(t))   # backrest normal, pointing back
A = App.Vector(0, LIP_T + GAP, BASE_T)         # foot of the backrest front face on the ledge floor


def prism(pts_yz, width=W):
    """Closed YZ polygon extruded along X from 0 to width."""
    vs = [App.Vector(0, y, z) for y, z in pts_yz]
    face = Part.Face(Part.makePolygon(vs + [vs[0]]))
    return face.extrude(App.Vector(width, 0, 0))


def yz(v):
    return (v.y, v.z)


def build():
    base = prism([(0, 0), (D, 0), (D, BASE_T), (0, BASE_T)])
    lip = prism([(0, 0), (LIP_T, 0), (LIP_T, BASE_T + LIP_H), (CH, BASE_T + LIP_H), (0, BASE_T + LIP_H - CH)])
    # backrest: parallelogram from below the floor (merged into the base) up the incline
    a0 = A - U * (BASE_T / math.cos(t) + 1)
    a1 = A + U * BACK_L
    back = prism([yz(a0), yz(a1), yz(a1 + N * BACK_T), yz(a0 + N * BACK_T)])
    back = back.common(prism([(-1, 0), (D + 1, 0), (D + 1, 400), (-1, 400)]))  # nothing below z=0
    # brace: from the back of the base up to the rear face of the backrest
    top = A + U * BRACE_AT + N * BACK_T
    foot = App.Vector(0, BRACE_Y - BRACE_T * 0.6, 0)
    d = top - foot
    d.normalize()
    perp = App.Vector(0, d.z, -d.y)               # in YZ, perpendicular to the brace
    p0 = foot - d * 2
    p1 = top + d * 1.0                              # a little into the backrest
    brace = prism([yz(p0 - perp * (BRACE_T / 2)), yz(p1 - perp * (BRACE_T / 2)),
                   yz(p1 + perp * (BRACE_T / 2)), yz(p0 + perp * (BRACE_T / 2))])
    brace = brace.common(prism([(-1, 0), (BRACE_Y, 0), (BRACE_Y, 400), (-1, 400)]))
    # keep the brace behind the backrest front face
    behind = prism([yz(A - U * 50), yz(A + U * 400), yz(A + U * 400 + N * 300), yz(A - U * 50 + N * 300)])
    brace = brace.common(behind)
    stand = base.fuse([lip, back, brace]).removeSplitter()
    # cable exit: slot through the brace foot, continuing as a channel through the base tail,
    # so the cable lies flat on the desk all the way out the back
    slot = Part.makeBox(SLOT_W, D - BRACE_Y + 31, SLOT_H + 1, App.Vector(W / 2 - SLOT_W / 2, BRACE_Y - 30, -1))
    stand = stand.cut(slot).removeSplitter()
    return stand


def ipad_mock():
    """The iPad resting on the ledge floor, back flat on the backrest, centred on the stand."""
    box = Part.makeBox(IPAD_W, IPAD_T, IPAD_H)          # x width, y thickness, z height
    box.translate(App.Vector(0, -IPAD_T, 0))              # back face at y=0
    box.rotate(App.Vector(0, 0, 0), App.Vector(1, 0, 0), -TILT)   # lean back
    box.translate(App.Vector(W / 2 - IPAD_W / 2, A.y, A.z))
    return box


if __name__ in ("__main__", "ipad_stand") or True:
    stand = build()
    ipad = ipad_mock()
    print("valid:", stand.isValid(), "solids:", len(stand.Solids))
    bb = stand.BoundBox
    print("size: %.1f x %.1f x %.1f mm" % (bb.XLength, bb.YLength, bb.ZLength), "zmin %.3f" % bb.ZMin)
    print("volume: %.1f cm3" % (stand.Volume / 1000))
    print("floating islands:", fc.floating_islands(stand))
    oh = fc.overhang_by_height(stand)
    print("overhang >45deg by z (mm2):", {k: round(v, 1) for k, v in sorted(oh.items())})
    print("iPad overlap: %.3f mm3, min distance: %.3f mm" % (stand.common(ipad).Volume, stand.distToShape(ipad)[0]))
    # clearance at the ledge: lip inner face vs iPad front face, at the floor and at the lip top
    fy_floor = A.y - IPAD_T * math.cos(t)
    print("ledge: iPad front-bottom corner %.2f mm behind the lip; at lip top %.2f mm"
          % (fy_floor - LIP_T, fy_floor + (LIP_H - IPAD_T * math.sin(t)) * math.tan(t) - LIP_T))
    # thinnest walls
    print("walls: base %.1f, lip %.1f, backrest %.1f, brace %.1f; slot bridge %.1f mm" %
          (BASE_T, LIP_T, BACK_T, BRACE_T, SLOT_W))
    # stability: iPad 601 g; push at the top of the iPad needed to tip it backwards
    com = A + U * (IPAD_H / 2) - N * (IPAD_T / 2)
    stand_g = stand.Volume / 1000 * 1.24 * 0.6   # PLA, ~60 % effective fill
    m = 0.601 + stand_g / 1000
    top_z = (A + U * IPAD_H).z
    f_tip = m * 9.81 * (D - com.y) / top_z
    print("iPad CoM y=%.1f z=%.1f; tipping back needs %.1f N horizontal at the iPad top (z=%.0f)" % (com.y, com.z, f_tip, top_z))
    # backrest root stress from the iPad's lean (load across layers in this orientation)
    lean = 0.601 * 9.81 * math.sin(t)
    sec = W * BACK_T ** 2 / 6
    print("backrest root bending: %.2f MPa (lean force %.2f N at %.0f mm)" % (lean * IPAD_H / 2 / sec, lean, IPAD_H / 2))

    doc = App.newDocument("ipad_stand")
    doc.addObject("Part::Feature", "Stand").Shape = stand
    doc.addObject("Part::Feature", "iPad_mock").Shape = ipad
    doc.saveAs(os.path.join(HERE, "ipad_stand.FCStd"))
    stand.exportStl(os.path.join(HERE, "ipad_stand.stl"))
    print("saved", os.path.join(HERE, "ipad_stand.stl"))
