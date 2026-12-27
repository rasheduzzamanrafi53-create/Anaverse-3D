# VERSION 9
import importlib, io, json, re, subprocess, sys, time, zipfile
from collections import Counter
from pathlib import Path
import numpy as np

subprocess.run([sys.executable, "-m", "pip", "install", "--break-system-packages", "fast-simplification"], check=True)
importlib.invalidate_caches()
import trimesh
from scipy.spatial import cKDTree

def get(url, f):
    for attempt in range(40):
        code = subprocess.run(["curl", "-fsSL", "--http1.1", "-C", "-", "-o", f, url]).returncode
        if code == 0:
            return
        if code == 33:
            Path(f).unlink(missing_ok=True)
        print("retry", f, attempt + 1, flush=True)
        time.sleep(5)
    sys.exit("Download failed: " + f)

BASE = "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/"
ZIPS = ["isa_BP3D_4.0_obj_99.zip", "partof_BP3D_4.0_obj_99.zip"]
for f in ["isa_element_parts.txt", "partof_element_parts.txt"] + ZIPS:
    get(BASE + f, f)
get("https://ccf-ontology.hubmapconsortium.org/objects/v1.2/VH_M_Lung.glb", "lung.glb")

ID = re.compile(r"^(FMA|BP|FJ)\d+M?$")
def read(path):
    out = []
    for line in open(path, encoding="utf-8", errors="ignore"):
        cols = [c.strip() for c in line.split("\t")]
        fj = re.findall(r"FJ\d+M?", line)
        texts = [c for c in cols if c and not ID.match(c)]
        if fj and texts:
            out.append((texts[0], fj))
    return out

rows = read("isa_element_parts.txt")
parts = read("partof_element_parts.txt")
count = Counter()
for name, fj in rows:
    count[name] += len(fj)

ids, soft_ids, extra = set(), set(), {}
for name, fj in rows:
    n = name.lower()
    if "cartilage" in n and count[name] < 40:
        soft_ids.update(fj)
    if n in ("bone organ", "tooth") or re.search(r"sternum|manubrium|xiphoid|costal cartilage", n):
        ids.update(fj)
for name, fj in parts:
    if re.match(r"(right |left )?\w+ costal cartilage$", name.lower()):
        ids.update(fj)
        soft_ids.update(fj)
        extra.update({f: name for f in fj})
if not ids:
    sys.exit("No bones found")

ORGANS = {
    "heart": [190, 40, 45], "lung": [225, 140, 150], "trachea": [180, 220, 245],
    "esophagus": [200, 110, 90], "liver": [125, 50, 35], "gallbladder": [70, 140, 60],
    "stomach": [225, 150, 120], "spleen": [110, 40, 90], "pancreas": [230, 190, 90],
    "small intestine": [235, 165, 140], "large intestine": [190, 130, 100],
    "kidney": [150, 60, 45], "urinary bladder": [220, 200, 90],
}
organ_of = {}
for organ in ORGANS:
    for name, fj in rows + parts:
        n = name.lower()
        side = re.search(r"\b(right|left)\b", n)
        if re.sub(r"\b(right|left)\b\s*", "", n).strip() == organ:
            title = "Bronchial tree and vessels" if organ == "lung" else organ.capitalize()
            label = title + (" (" + side.group(1).capitalize() + ")" if side else "")
            for f in fj:
                if f not in ids and (side or f not in organ_of or organ_of[f][0] != organ):
                    organ_of[f] = (organ, label)

generic = re.compile(r"\b(zone|organ|region|segment|subdivision)\b", re.I)
def rank(x):
    return (bool(generic.search(x)), count[x], -len(x))
names = {}
for name, fj in rows:
    for f in fj:
        if f not in names or rank(name) < rank(names[f]):
            names[f] = name
names.update(extra)

COLORS = {"Arteries": [200, 30, 35], "Veins": [45, 80, 190], "Lymph": [90, 170, 80]}
system = {}
for f, n in names.items():
    n = n.lower()
    if f in ids or f in organ_of:
        continue
    if re.search(r"lymph|thoracic duct|cisterna chyli|thymus|tonsil", n):
        system[f] = "Lymph"
    elif re.search(r"\bartery\b|aorta|arterial", n):
        system[f] = "Arteries"
    elif re.search(r"\bvein\b|vena cava|venous", n):
        system[f] = "Veins"
print("vessel parts:", Counter(system.values()))

ORD = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
NTH = "1st 2nd 3rd 4th 5th 6th 7th 8th 9th 10th 11th 12th".split()
def textbook(name):
    n = name.lower().strip()
    side = re.search(r"\b(right|left)\b", n)
    n = re.sub(r"\b(right|left)\b\s*", "", n).strip()
    v = re.match(r"(\w+) (cervical|thoracic|lumbar) vertebra$", n)
    if v and v.group(1) in ORD:
        c = v.group(2)[0].upper() + str(ORD.index(v.group(1)) + 1)
        n = {"C1": "atlas (C1)", "C2": "axis (C2)"}.get(c, c + " vertebra")
    r = re.match(r"(\w+) (rib|costal cartilage)$", n)
    if r and r.group(1) in ORD:
        n = NTH[ORD.index(r.group(1))] + " " + r.group(2)
    n = re.sub(r"\b(scaphoid|lunate|triquetral|pisiform|trapezium|trapezoid|capitate|hamate|cuboid|navicular) bone( of foot)?", r"\1", n)
    n = n.replace("big toe", "great toe")
    if n == "manubrium":
        n = "manubrium sterni"
    n = n[:1].upper() + n[1:]
    return n + (" (" + side.group(1).capitalize() + ")" if side else "")

mats = {}
def paint(m, rgb):
    mat = mats.setdefault(tuple(rgb), trimesh.visual.material.PBRMaterial(
        baseColorFactor=list(rgb) + [255], metallicFactor=0.0, roughnessFactor=0.7))
    m.visual = trimesh.visual.TextureVisuals(material=mat)

meshes = {}
wanted = ids | set(organ_of) | set(system)
for zname in ZIPS:
    with zipfile.ZipFile(zname) as z:
        for path in z.namelist():
            key = Path(path).stem
            if path.endswith(".obj") and key in wanted and key not in meshes:
                m = trimesh.load(io.BytesIO(z.read(path)), file_type="obj", force="mesh")
                m.merge_vertices(merge_norm=True, merge_tex=True)
                if key in system:
                    if len(m.faces) > 600:
                        m = m.simplify_quadric_decimation(face_count=max(600, len(m.faces) // 4))
                    paint(m, COLORS[system[key]])
                else:
                    if len(m.faces) > 1000:
                        m = m.simplify_quadric_decimation(face_count=max(1000, min(len(m.faces) // 2, 6000)))
                    if key in organ_of:
                        paint(m, ORGANS[organ_of[key][0]])
                    else:
                        paint(m, [180, 220, 245] if key in soft_ids else [232, 218, 184])
                meshes[key] = m
if not meshes:
    sys.exit("OBJ files not matched")

lo = np.min([m.bounds[0] for m in meshes.values()], axis=0)
hi = np.max([m.bounds[1] for m in meshes.values()], axis=0)
T = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])
T = T @ trimesh.transformations.translation_matrix(-(lo + hi) / 2)
S = np.diag([0.001, 0.001, 0.001, 1.0])
for m in meshes.values():
    m.apply_transform(S @ T)

custom = {}
if Path("custom_names.txt").exists():
    for line in Path("custom_names.txt").read_text(encoding="utf-8").splitlines():
        if "=" in line:
            old, new = line.split("=", 1)
            custom[old.strip().lower()] = new.strip()
final, organ_names, layers = {}, set(), {}
for k in meshes:
    n = organ_of[k][1] if k in organ_of else textbook(names.get(k, k))
    final[k] = custom.get(n.lower(), n)
    if k in organ_of:
        organ_names.add(final[k])
    if k in system:
        layers[final[k]] = system[k]

# join vessel pieces that share a name (fewer objects, less lag)
pieces = {}
for k in [k for k in meshes if k in system]:
    pieces.setdefault(final[k], []).append(k)
for i, (label, keys) in enumerate(pieces.items()):
    m = trimesh.util.concatenate([meshes[k] for k in keys])
    paint(m, COLORS[layers[label]])
    for k in keys:
        del meshes[k]
        del final[k]
    meshes["VES" + str(i)] = m
    final["VES" + str(i)] = label

# Costal arch: join cartilages 8, 9, 10 to the one above
def verts(label):
    found = [meshes[k].vertices for k in meshes if final[k].lower() == label.lower()]
    return np.vstack(found) if found else np.empty((0, 3))

def tube(p, c, q, radius=0.0038, steps=14, sides=8):
    t = np.linspace(0, 1, steps)[:, None]
    path = (1 - t) ** 2 * p + 2 * (1 - t) * t * c + t ** 2 * q
    v, faces = [], []
    for i in range(steps):
        d = path[min(i + 1, steps - 1)] - path[max(i - 1, 0)]
        d = d / np.linalg.norm(d)
        u = np.cross(d, [0, 0, 1])
        u = u / np.linalg.norm(u)
        w = np.cross(d, u)
        for j in range(sides):
            a = 2 * np.pi * j / sides
            v.append(path[i] + radius * (np.cos(a) * u + np.sin(a) * w))
    for i in range(steps - 1):
        for j in range(sides):
            a, b = i * sides + j, i * sides + (j + 1) % sides
            faces += [[a, b, a + sides], [b, b + sides, a + sides]]
    return trimesh.Trimesh(np.array(v), np.array(faces), process=False)

mx = verts("Body of sternum")
mx = mx[:, 0].mean() if len(mx) else 0.0
for side in ("Right", "Left"):
    for num in (8, 9, 10):
        rib = verts(NTH[num - 1] + " rib (" + side + ")")
        own = verts(NTH[num - 1] + " costal cartilage (" + side + ")")
        up = verts(NTH[num - 2] + " costal cartilage (" + side + ")")
        if not len(up):
            up = verts(NTH[num - 2] + " rib (" + side + ")")
        if not len(rib) or not len(up):
            continue
        base = own if len(own) else rib
        if cKDTree(up).query(base)[0].min() < 0.006:
            continue
        front = base[base[:, 2] > np.median(base[:, 2])]
        tip = front[np.argmin(np.abs(front[:, 0] - mx))]
        tip = base[np.linalg.norm(base - tip, axis=1) < 0.007].mean(axis=0)
        inner = up[np.abs(up[:, 0] - mx) < abs(tip[0] - mx) - 0.012]
        pool = inner if len(inner) else up
        end = pool[np.argmin(np.linalg.norm(pool - tip, axis=1))]
        ctrl = (tip + end) / 2 - [0, 0.25 * abs(end[1] - tip[1]), 0]
        m = tube(tip, ctrl, end)
        paint(m, [180, 220, 245])
        key = "CART" + str(num) + side
        meshes[key] = m
        final[key] = NTH[num - 1] + " costal cartilage (" + side + ")"

# Rib cage inner wall
ribs = np.vstack([meshes[k].vertices for k in meshes
                  if k not in system and re.search(r"\brib\b|costal cartilage", final[k].lower())])
rlo, rhi = ribs.min(axis=0), ribs.max(axis=0)
cx, cz = (rlo[0] + rhi[0]) / 2, (rlo[2] + rhi[2]) / 2
H, A = 24, 36
def cells(v):
    h = np.clip(((v[:, 1] - rlo[1]) / (rhi[1] - rlo[1]) * H).astype(int), 0, H - 1)
    a = ((np.arctan2(v[:, 2] - cz, v[:, 0] - cx) + np.pi) / (2 * np.pi) * A).astype(int) % A
    return h, a
radius = np.hypot(ribs[:, 0] - cx, ribs[:, 2] - cz)
h, a = cells(ribs)
limit = np.full((H, A), np.nan)
for i in range(H):
    for j in range(A):
        r = radius[(h == i) & (a == j)]
        if len(r):
            limit[i, j] = np.percentile(r, 10) * 0.95
idx = np.arange(A)
for i in range(H):
    ok = ~np.isnan(limit[i])
    if ok.any():
        limit[i] = np.interp(idx, idx[ok], limit[i][ok], period=A)
for j in range(A):
    ok = ~np.isnan(limit[:, j])
    limit[:, j] = np.interp(np.arange(H), np.arange(H)[ok], limit[:, j][ok])

# Lung lobes from HuBMAP
def lobe_name(side, text):
    if "basal" in text or "lower lobe" in text or "inferior lobe" in text:
        part = "lower"
    elif "lingul" in text or "upper lobe" in text or "superior lobe" in text:
        part = "upper"
    elif "middle" in text:
        part = "middle"
    elif "superior" in text:
        part = "lower"
    elif side == "Right" and re.search(r"lateral|medial", text):
        part = "middle"
    else:
        part = "upper"
    return side + " lung, " + part + " lobe"

hra = trimesh.load("lung.glb", force="scene")
groups = {}
for node in hra.graph.nodes_geometry:
    mat4, geom = hra.graph[node]
    text = (node + " " + geom).lower().replace("_", " ")
    if re.search(r"bronch(?!opulmonary)|arter|vein", text) or not re.search(r"segment|lobe|lingul", text):
        continue
    side = "Right" if "right" in text else "Left" if "left" in text else ""
    if side:
        m = hra.geometry[geom].copy()
        m.apply_transform(mat4)
        groups.setdefault(lobe_name(side, text), []).append(m)
if not groups:
    sys.exit("No lung lobes found")
lobes = {k: trimesh.util.concatenate(v) for k, v in groups.items()}

right = np.mean([m.centroid[0] for k, m in lobes.items() if k.startswith("Right")])
left = np.mean([m.centroid[0] for k, m in lobes.items() if k.startswith("Left")])
if right > left:
    for m in lobes.values():
        m.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [0, 1, 0]))
a0 = np.min([m.bounds[0] for m in lobes.values()], axis=0)
b0 = np.max([m.bounds[1] for m in lobes.values()], axis=0)
size = rhi - rlo
low = np.array([cx - size[0] * 0.43, rlo[1] + size[1] * 0.2, cz - size[2] * 0.42])
high = np.array([cx + size[0] * 0.43, rhi[1] + size[1] * 0.02, cz + size[2] * 0.42])
for i, (label, m) in enumerate(sorted(lobes.items())):
    m.vertices = low + (m.vertices - a0) / (b0 - a0) * (high - low)
    m.merge_vertices(merge_norm=True, merge_tex=True)
    if len(m.faces) > 6000:
        m = m.simplify_quadric_decimation(face_count=6000)
    v = m.vertices.copy()
    hh, aa = cells(v)
    r = np.hypot(v[:, 0] - cx, v[:, 2] - cz)
    k = np.minimum(1.0, limit[hh, aa] / np.maximum(r, 1e-9))
    v[:, 0] = cx + (v[:, 0] - cx) * k
    v[:, 2] = cz + (v[:, 2] - cz) * k
    m.vertices = v
    paint(m, [215, 145, 150])
    key = "LUNG" + str(i)
    meshes[key] = m
    final[key] = custom.get(label.lower(), label)
    organ_names.add(final[key])

# Trim bronchi and vessels that stick out of the lungs
lung = trimesh.util.concatenate([meshes[k] for k in meshes if k.startswith("LUNG")])
kd = cKDTree(lung.vertices)
normals = lung.vertex_normals
mid = (lung.bounds[0][0] + lung.bounds[1][0]) / 2
half = (lung.bounds[1][0] - lung.bounds[0][0]) / 2
for key in [k for k in meshes if k in organ_of and organ_of[k][0] == "lung"]:
    m = meshes[key]
    _, near = kd.query(m.vertices)
    outside = np.einsum("ij,ij->i", m.vertices - lung.vertices[near], normals[near]) > -0.002
    away = np.abs(m.vertices[:, 0] - mid) > half * 0.25
    keep = ~(outside & away)[m.faces].any(axis=1)
    if keep.any():
        m.update_faces(keep)
        m.remove_unreferenced_vertices()
        paint(m, ORGANS["lung"])
    else:
        del meshes[key]
        del final[key]

scene = trimesh.Scene()
for key, m in meshes.items():
    scene.add_geometry(m, node_name=key, geom_name=key)

assets = Path("app/src/main/assets")
(assets / "models/model.glb").write_bytes(
    trimesh.exchange.gltf.export_glb(scene, include_normals=True))
(assets / "names.json").write_text(json.dumps(final))
(assets / "organs.json").write_text(json.dumps(sorted(organ_names)))
(assets / "layers.json").write_text(json.dumps(layers))
info_file = Path("info.txt")
(assets / "info.txt").write_text(
    info_file.read_text(encoding="utf-8") if info_file.exists() else "", encoding="utf-8")

ui = Path("MainActivity.kt").read_text(encoding="utf-8")
mark = "val marks = remember { mutableListOf<Mark>() }\n"
credit = 'Text("BodyParts3D,'
vis = "val inLayer = if (nameOf(it) in organs) viscera else bones"
button = "FilledTonalButton(onClick = { clear(); viscera = !viscera; refresh() },"
reset = "bones = true; viscera = true; multiSelect = false"
column = "Modifier.align(Alignment.CenterEnd).safeDrawingPadding().padding(end = 6.dp)"
for anchor in (mark, credit, vis, button, reset, column):
    if anchor not in ui:
        sys.exit("MainActivity.kt is not the expected version: " + anchor)
ui = ui.replace(vis, """val layer = layers[nameOf(it)]
                    val inLayer = if (layer != null) layer !in off else if (nameOf(it) in organs) viscera else bones""")
ui = ui.replace(button, """listOf("Arteries", "Veins", "Lymph").forEach { n ->
                            FilledTonalButton(onClick = { clear(); if (n in off) off.remove(n) else off.add(n); refresh() },
                                contentPadding = small) { Text(if (n in off) n else "$n ✓") }
                        }
                        """ + button)
ui = ui.replace(reset, "off.clear(); " + reset)
ui = ui.replace(column, column + ".verticalScroll(rememberScrollState())")
ui = ui.replace("CC BY 4.0 (converted)", "CC BY 4.0 · Lungs: HuBMAP HRA, CC BY 4.0 (fitted)")
ui = ui.replace("import androidx.compose.foundation.clickable\n", """import androidx.compose.foundation.clickable
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
""")
ui = ui.replace(mark, mark + """            val off = remember { mutableStateListOf<String>() }
            val layers = remember {
                val json = JSONObject(assets.open("layers.json").bufferedReader().readText())
                json.keys().asSequence().associateWith { json.getString(it) }
            }
            var showInfo by remember { mutableStateOf(false) }
            val info = remember {
                val map = mutableMapOf<String, String>()
                var key = ""
                assets.open("info.txt").bufferedReader().forEachLine {
                    if (it.startsWith("[")) key = it.trim('[', ']', ' ').lowercase()
                    else map[key] = (map[key] ?: "") + it + "\\n"
                }
                map
            }
""")
ui = ui.replace(credit, """if (label.isNotEmpty()) {
                        Column(Modifier.align(Alignment.BottomStart).safeDrawingPadding().padding(8.dp, 56.dp)) {
                            if (showInfo) {
                                Text(info[label.substringBefore(" (").lowercase()] ?: "No details added yet",
                                    color = Color.White, fontSize = 13.sp,
                                    modifier = Modifier.fillMaxWidth().heightIn(max = 280.dp)
                                        .background(Color(0xF20B1B3A), RoundedCornerShape(12.dp))
                                        .verticalScroll(rememberScrollState()).padding(12.dp))
                            }
                            FilledTonalButton(onClick = { showInfo = !showInfo }) {
                                Text(if (showInfo) "Close" else "ℹ Info")
                            }
                        }
                    }
                    """ + credit)
Path("app/src/main/java/com/anaverse3d/app/MainActivity.kt").write_text(ui, encoding="utf-8")

with open("app/build.gradle.kts", "a") as f:
    f.write('\nandroid { buildTypes { getByName("debug") { isDebuggable = false } } }\n')
