# VERSION 6
import importlib, io, json, re, subprocess, sys, time, zipfile
from collections import Counter
from pathlib import Path
import numpy as np

subprocess.run([sys.executable, "-m", "pip", "install", "--break-system-packages", "fast-simplification"], check=True)
importlib.invalidate_caches()
import trimesh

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

ids, soft_ids = set(), set()
for name, fj in rows:
    n = name.lower()
    if "cartilage" in n and count[name] < 40:
        soft_ids.update(fj)
    if n in ("bone organ", "tooth") or re.search(r"sternum|manubrium|xiphoid|costal cartilage", n):
        ids.update(fj)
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
def material(rgb):
    return mats.setdefault(tuple(rgb), trimesh.visual.material.PBRMaterial(
        baseColorFactor=list(rgb) + [255], metallicFactor=0.0, roughnessFactor=0.7))

meshes = {}
wanted = ids | set(organ_of)
for zname in ZIPS:
    with zipfile.ZipFile(zname) as z:
        for path in z.namelist():
            key = Path(path).stem
            if path.endswith(".obj") and key in wanted and key not in meshes:
                m = trimesh.load(io.BytesIO(z.read(path)), file_type="obj", force="mesh")
                m.merge_vertices(merge_norm=True, merge_tex=True)
                if len(m.faces) > 1000:
                    m = m.simplify_quadric_decimation(face_count=max(1000, min(len(m.faces) // 2, 6000)))
                if key in organ_of:
                    rgb = ORGANS[organ_of[key][0]]
                elif key in soft_ids:
                    rgb = [180, 220, 245]
                else:
                    rgb = [232, 218, 184]
                m.visual = trimesh.visual.TextureVisuals(material=material(rgb))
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
final, organ_names = {}, set()
for k in meshes:
    n = organ_of[k][1] if k in organ_of else textbook(names.get(k, k))
    final[k] = custom.get(n.lower(), n)
    if k in organ_of:
        organ_names.add(final[k])

# Lung lobes from HuBMAP, fitted around the bronchial tree
hra = trimesh.load("lung.glb", force="scene")
lobes = []
for node in hra.graph.nodes_geometry:
    mat4, geom = hra.graph[node]
    text = (node + " " + geom).lower().replace("_", " ")
    print("HRA node:", node)
    if re.search(r"bronch(?!opulmonary)|trachea|arter|vein|hilum|pleura", text):
        continue
    m = hra.geometry[geom].copy()
    m.apply_transform(mat4)
    side = "Right" if re.search(r"right| r ", text) else "Left" if re.search(r"left| l ", text) else ""
    lobe = re.search(r"(upper|superior|middle|lower|inferior) lobe", text)
    if lobe:
        word = {"superior": "upper", "inferior": "lower"}.get(lobe.group(1), lobe.group(1))
        label = side + " lung, " + word + " lobe"
    else:
        label = node.replace("VH_M_", "").replace("_", " ")
    lobes.append((side, label.strip().capitalize(), m))
tree = [meshes[k] for k in meshes if k in organ_of and organ_of[k][0] == "lung"]
if lobes and tree:
    r = [m.centroid[0] for s, _, m in lobes if s == "Right"]
    l = [m.centroid[0] for s, _, m in lobes if s == "Left"]
    if r and l and np.mean(r) > np.mean(l):
        flip = trimesh.transformations.rotation_matrix(np.pi, [0, 1, 0])
        for _, _, m in lobes:
            m.apply_transform(flip)
    a = np.min([m.bounds[0] for _, _, m in lobes], axis=0)
    b = np.max([m.bounds[1] for _, _, m in lobes], axis=0)
    c = np.min([m.bounds[0] for m in tree], axis=0)
    d = np.max([m.bounds[1] for m in tree], axis=0)
    scale = (d - c) * 1.12 / (b - a)
    for i, (_, label, m) in enumerate(lobes):
        m.vertices = (m.vertices - (a + b) / 2) * scale + (c + d) / 2
        if len(m.faces) > 5000:
            m = m.simplify_quadric_decimation(face_count=5000)
        m.visual = trimesh.visual.TextureVisuals(material=material([215, 145, 150]))
        key = "LUNG" + str(i)
        meshes[key] = m
        final[key] = custom.get(label.lower(), label)
        organ_names.add(final[key])
else:
    sys.exit("No lung lobes found")

scene = trimesh.Scene()
for key, m in meshes.items():
    scene.add_geometry(m, node_name=key, geom_name=key)

assets = Path("app/src/main/assets")
(assets / "models/model.glb").write_bytes(
    trimesh.exchange.gltf.export_glb(scene, include_normals=True))
(assets / "names.json").write_text(json.dumps(final))
(assets / "organs.json").write_text(json.dumps(sorted(organ_names)))
info_file = Path("info.txt")
(assets / "info.txt").write_text(
    info_file.read_text(encoding="utf-8") if info_file.exists() else "", encoding="utf-8")

ui = Path("MainActivity.kt").read_text(encoding="utf-8")
mark = "val marks = remember { mutableListOf<Mark>() }\n"
credit = 'Text("BodyParts3D,'
if mark not in ui or credit not in ui:
    sys.exit("MainActivity.kt is not the expected version")
ui = ui.replace("CC BY 4.0 (converted)", "CC BY 4.0 · Lungs: HuBMAP HRA, CC BY 4.0 (fitted)")
ui = ui.replace("import androidx.compose.foundation.clickable\n", """import androidx.compose.foundation.clickable
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
""")
ui = ui.replace(mark, mark + """            var showInfo by remember { mutableStateOf(false) }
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
                        Column(Modifier.align(Alignment.BottomStart).safeDrawingPadding().padding(8.dp, 24.dp)) {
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
