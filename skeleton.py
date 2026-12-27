# VERSION 11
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
rows, parts = read("isa_element_parts.txt"), read("partof_element_parts.txt")
count = Counter()
for name, fj in rows:
    count[name] += len(fj)

def split(name):
    n = name.lower()
    side = re.search(r"\b(right|left)\b", n)
    return re.sub(r"\b(right|left)\b\s*", "", n).strip(), side.group(1).capitalize() if side else ""

ids, soft_ids, extra = set(), set(), {}
for name, fj in rows:
    n = name.lower()
    if "cartilage" in n and count[name] < 40:
        soft_ids.update(fj)
    if n in ("bone organ", "tooth") or re.search(r"sternum|manubrium|xiphoid|costal cartilage", n):
        ids.update(fj)
for name, fj in parts:
    if re.match(r"\w+ costal cartilage$", split(name)[0]):
        ids.update(fj); soft_ids.update(fj)
        extra.update({f: name for f in fj})

generic = re.compile(r"\b(zone|organ|region|segment|subdivision)\b", re.I)
def rank(x):
    return (bool(generic.search(x)), count[x], -len(x))
names = {}
for name, fj in rows:
    for f in fj:
        if f not in names or rank(name) < rank(names[f]):
            names[f] = name
names.update(extra)

ORGANS = {
    "heart": [190, 40, 45], "lung": [225, 140, 150], "trachea": [180, 220, 245],
    "esophagus": [200, 110, 90], "liver": [125, 50, 35], "gallbladder": [70, 140, 60],
    "stomach": [225, 150, 120], "spleen": [110, 40, 90], "pancreas": [230, 190, 90],
    "small intestine": [235, 165, 140], "large intestine": [190, 130, 100],
    "kidney": [150, 60, 45], "urinary bladder": [220, 200, 90], "ureter": [215, 185, 110],
    "urethra": [210, 160, 120], "brain": [215, 175, 170], "eyeball": [235, 235, 240],
    "ear": [225, 175, 145], "testis": [225, 195, 175], "epididymis": [200, 160, 130],
    "prostate": [170, 110, 90], "seminal vesicle": [205, 170, 120],
    "deferent duct": [220, 200, 160], "penis": [215, 155, 135],
}
SUB = {
    "small intestine": ["duodenum", "jejunum", "ileum"],
    "large intestine": ["cecum", "caecum", "vermiform appendix", "appendix", "ascending colon",
                        "transverse colon", "descending colon", "sigmoid colon", "rectum"],
    "heart": ["right atrium", "left atrium", "right ventricle", "left ventricle"],
    "stomach": ["fundus of stomach", "body of stomach", "pylorus"],
    "brain": ["cerebellum", "pons", "medulla oblongata", "midbrain", "thalamus", "hypothalamus",
              "corpus callosum", "frontal lobe", "parietal lobe", "temporal lobe", "occipital lobe", "spinal cord"],
}
vessel = re.compile(r"\bartery\b|\bvein\b|aorta|arterial|venous|vena cava")
organ_of = {}
def assign(organ, f, title, side):
    if f in ids or (organ not in ("heart", "lung") and vessel.search(names.get(f, "").lower())):
        return
    label = title + (" (" + side + ")" if side else "")
    if side or f not in organ_of or organ_of[f][1].split(" (")[0] != title:
        organ_of[f] = (organ, label)
for organ in ORGANS:
    for name, fj in rows + parts:
        base, side = split(name)
        if base == organ:
            for f in fj:
                assign(organ, f, "Bronchial tree and vessels" if organ == "lung" else organ.capitalize(), side)
found = []
for organ, subs in SUB.items():
    for sub in subs:
        for name, fj in rows + parts:
            base, side = split(name)
            if base == sub:
                for f in fj:
                    assign(organ, f, sub.capitalize(), side)
                found.append(sub)
print("subparts found:", sorted(set(found)))

COLORS = {"Arteries": [200, 30, 35], "Veins": [45, 80, 190], "Lymph": [90, 170, 80], "Muscles": [165, 65, 60]}
muscle_ids = {f for name, fj in rows + parts if name.lower() in ("muscle organ", "skeletal muscle organ") for f in fj}
muscle = re.compile(r"\bmuscle\b|deltoid|gluteus|biceps|triceps|trapezius|pectoralis|latissimus|diaphragm")
for f in muscle_ids:
    names.setdefault(f, "muscle")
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
    elif f in muscle_ids or muscle.search(n):
        system[f] = "Muscles"
print("system parts:", Counter(system.values()))

ORD = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
NTH = "1st 2nd 3rd 4th 5th 6th 7th 8th 9th 10th 11th 12th".split()
def textbook(name):
    n, side = split(name)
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
    return n + (" (" + side + ")" if side else "")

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
                limit = 600 if key in system else 1000
                if len(m.faces) > limit:
                    if key in system:
                        target = len(m.faces) // (6 if system[key] == "Muscles" else 4)
                    else:
                        target = min(len(m.faces) // 2, 5000)
                    m = m.simplify_quadric_decimation(face_count=max(limit, target))
                if key in system:
                    paint(m, COLORS[system[key]])
                elif key in organ_of:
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

final, organ_names, layers = {}, set(), {}
for k in meshes:
    final[k] = organ_of[k][1] if k in organ_of else textbook(names.get(k, k))
    if k in organ_of:
        organ_names.add(final[k])
    if k in system:
        layers[final[k]] = system[k]
pieces = {}
for k in [k for k in meshes if k in system]:
    pieces.setdefault(final[k], []).append(k)
for i, (label, keys) in enumerate(pieces.items()):
    m = trimesh.util.concatenate([meshes[k] for k in keys])
    paint(m, COLORS[layers[label]])
    for k in keys:
        del meshes[k], final[k]
    meshes["VES" + str(i)], final["VES" + str(i)] = m, label

def verts(label):
    found = [meshes[k].vertices for k in meshes if final[k].lower() == label.lower()]
    return np.vstack(found) if found else np.empty((0, 3))
mx = verts("Body of sternum")
mx = mx[:, 0].mean() if len(mx) else 0.0
for side in ("Right", "Left"):
    for num in (8, 9, 10):
        rib = verts(NTH[num - 1] + " rib (" + side + ")")
        own = verts(NTH[num - 1] + " costal cartilage (" + side + ")")
        up = verts(NTH[num - 2] + " costal cartilage (" + side + ")")
        if not len(up):
            up = verts(NTH[num - 2] + " rib (" + side + ")")
        base = own if len(own) else rib
        if not len(base) or not len(up) or cKDTree(up).query(base)[0].min() < 0.006:
            continue
        front = base[base[:, 2] > np.median(base[:, 2])]
        tip = front[np.argmin(np.abs(front[:, 0] - mx))]
        tip = base[np.linalg.norm(base - tip, axis=1) < 0.007].mean(axis=0)
        inner = up[np.abs(up[:, 0] - mx) < abs(tip[0] - mx) - 0.012]
        pool = inner if len(inner) else up
        end = pool[np.argmin(np.linalg.norm(pool - tip, axis=1))]
        ball = trimesh.creation.icosphere(subdivisions=1, radius=0.0038)
        m = trimesh.util.concatenate([trimesh.creation.cylinder(radius=0.0038, segment=[tip, end], sections=8),
                                      ball.copy().apply_translation(tip), ball.copy().apply_translation(end)])
        paint(m, [180, 220, 245])
        key = "CART" + str(num) + side
        meshes[key], final[key] = m, NTH[num - 1] + " costal cartilage (" + side + ")"

# Lungs: same shape, uniform scale only
def lobe_name(side, text):
    if re.search(r"basal|lower lobe|inferior lobe", text):
        part = "lower"
    elif re.search(r"lingul|upper lobe|superior lobe", text):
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
ribs = np.vstack([meshes[k].vertices for k in meshes
                  if k not in system and re.search(r"\brib\b|costal cartilage", final[k].lower())])
rlo, rhi = ribs.min(axis=0), ribs.max(axis=0)
a0 = np.min([m.bounds[0] for m in lobes.values()], axis=0)
b0 = np.max([m.bounds[1] for m in lobes.values()], axis=0)
size = rhi - rlo
scale = np.min(size * [0.8, 0.78, 0.72] / (b0 - a0))
target = (rlo + rhi) / 2
target[1] = rhi[1] - (b0[1] - a0[1]) * scale / 2
for i, (label, m) in enumerate(sorted(lobes.items())):
    m.vertices = (m.vertices - (a0 + b0) / 2) * scale + target
    paint(m, [215, 145, 150])
    meshes["LUNG" + str(i)], final["LUNG" + str(i)] = m, label
    organ_names.add(label)

lung = trimesh.util.concatenate([meshes[k] for k in meshes if k.startswith("LUNG")])
kd, normals = cKDTree(lung.vertices), lung.vertex_normals
mid = lung.bounds[:, 0].mean()
half = (lung.bounds[1][0] - lung.bounds[0][0]) / 2
for key in [k for k in meshes if k in organ_of and organ_of[k][0] == "lung"]:
    m = meshes[key]
    _, near = kd.query(m.vertices)
    outside = np.einsum("ij,ij->i", m.vertices - lung.vertices[near], normals[near]) > -0.002
    keep = ~(outside & (np.abs(m.vertices[:, 0] - mid) > half * 0.25))[m.faces].any(axis=1)
    if keep.any():
        m.update_faces(keep)
        m.remove_unreferenced_vertices()
        paint(m, ORGANS["lung"])
    else:
        del meshes[key], final[key]

if Path("custom_names.txt").exists():
    custom = dict(l.split("=", 1) for l in Path("custom_names.txt").read_text(encoding="utf-8").splitlines() if "=" in l)
    custom = {a.strip().lower(): b.strip() for a, b in custom.items()}
    for k in final:
        old = final[k]
        final[k] = custom.get(old.lower(), old)
        if old in organ_names:
            organ_names.add(final[k])
        if old in layers:
            layers[final[k]] = layers[old]

scene = trimesh.Scene()
for key, m in meshes.items():
    scene.add_geometry(m, node_name=key, geom_name=key)
assets = Path("app/src/main/assets")
(assets / "models/model.glb").write_bytes(trimesh.exchange.gltf.export_glb(scene, include_normals=True))
(assets / "names.json").write_text(json.dumps(final))
(assets / "organs.json").write_text(json.dumps(sorted(organ_names)))
(assets / "layers.json").write_text(json.dumps(layers))
info = Path("info.txt")
(assets / "info.txt").write_text(info.read_text(encoding="utf-8") if info.exists() else "", encoding="utf-8")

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
ui = ui.replace(button, """listOf("Muscles", "Arteries", "Veins", "Lymph").forEach { n ->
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
