import importlib, io, json, re, subprocess, sys, zipfile
from collections import Counter
from pathlib import Path
import numpy as np

subprocess.run([sys.executable, "-m", "pip", "install", "--break-system-packages", "fast-simplification"], check=True)
importlib.invalidate_caches()
import trimesh

BASE = "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/"
ZIPS = ["isa_BP3D_4.0_obj_99.zip", "partof_BP3D_4.0_obj_99.zip"]
for f in ["isa_element_parts.txt", "partof_element_parts.txt"] + ZIPS:
    subprocess.run(["curl", "-fL", "--retry", "3", "-o", f, BASE + f], check=True)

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

ORGANS = {
    "heart": [190, 40, 45], "lung": [225, 140, 150], "trachea": [180, 220, 245],
    "esophagus": [200, 110, 90], "liver": [125, 50, 35], "gallbladder": [70, 140, 60],
    "stomach": [225, 150, 120], "spleen": [110, 40, 90], "pancreas": [230, 190, 90],
    "small intestine": [235, 165, 140], "large intestine": [190, 130, 100],
    "kidney": [150, 60, 45], "urinary bladder": [220, 200, 90],
}
organ_of, found = {}, set()
for organ in ORGANS:
    for name, fj in rows + parts:
        n = name.lower()
        side = re.search(r"\b(right|left)\b", n)
        if re.sub(r"\b(right|left)\b\s*", "", n).strip() == organ:
            label = organ.capitalize() + (" (" + side.group(1).capitalize() + ")" if side else "")
            for f in fj:
                if f not in ids and (side or f not in organ_of or organ_of[f][0] != organ):
                    organ_of[f] = (organ, label)
            found.add(organ)
print("organs found:", sorted(found))
print("organs MISSING:", sorted(set(ORGANS) - found))
if not ids:
    sys.exit("No bones found")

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
        code = v.group(2)[0].upper() + str(ORD.index(v.group(1)) + 1)
        n = {"C1": "atlas (C1)", "C2": "axis (C2)"}.get(code, code + " vertebra")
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
scene = trimesh.Scene()
for key, m in meshes.items():
    m.apply_transform(S @ T)
    scene.add_geometry(m, node_name=key, geom_name=key)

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

assets = Path("app/src/main/assets")
(assets / "models/model.glb").write_bytes(
    trimesh.exchange.gltf.export_glb(scene, include_normals=True))
(assets / "names.json").write_text(json.dumps(final))
(assets / "organs.json").write_text(json.dumps(sorted(organ_names)))

KOTLIN = r'''package com.anaverse3d.app

import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.google.android.filament.MaterialInstance
import io.github.sceneview.*
import org.json.JSONArray
import org.json.JSONObject

class Mark(val entity: Int, val original: MaterialInstance, val copy: MaterialInstance)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val names = JSONObject(assets.open("names.json").bufferedReader().readText())
        val organList = JSONArray(assets.open("organs.json").bufferedReader().readText())
        val organs = (0 until organList.length()).map { organList.getString(it) }.toSet()
        val allNames = names.keys().asSequence().map { names.getString(it) }.distinct().sorted().toList()
        setContent {
            val engine = rememberEngine()
            val modelLoader = rememberModelLoader(engine)
            val view = rememberView(engine)
            val invalidator = rememberRenderInvalidator()
            SideEffect {
                view.isShadowingEnabled = false
                view.ambientOcclusionOptions = view.ambientOcclusionOptions.apply { enabled = false }
                view.bloomOptions = view.bloomOptions.apply { enabled = false }
                invalidator.requestRender()
            }
            val model = rememberModelInstance(modelLoader, "models/model.glb")
            val currentModel by rememberUpdatedState(model)
            var label by remember { mutableStateOf("") }
            var query by remember { mutableStateOf("") }
            var searching by remember { mutableStateOf(false) }
            var viscera by remember { mutableStateOf(true) }
            var bones by remember { mutableStateOf(true) }
            val marks = remember { mutableListOf<Mark>() }

            fun nameOf(entity: Int): String? {
                val id = currentModel?.asset?.getName(entity) ?: return null
                return if (names.has(id)) names.getString(id) else null
            }
            fun clear() {
                val rm = engine.renderableManager
                marks.forEach {
                    rm.setMaterialInstanceAt(rm.getInstance(it.entity), 0, it.original)
                    engine.destroyMaterialInstance(it.copy)
                }
                marks.clear()
                label = ""
                invalidator.requestRender()
            }
            fun show(visible: (Int) -> Boolean) {
                val rm = engine.renderableManager
                currentModel?.asset?.renderableEntities?.forEach {
                    rm.setLayerMask(rm.getInstance(it), 0xff, if (visible(it)) 0x1 else 0x0)
                }
                invalidator.requestRender()
            }
            fun layers() = show { if (nameOf(it) in organs) viscera else bones }
            fun select(name: String) {
                clear()
                val rm = engine.renderableManager
                currentModel?.asset?.renderableEntities?.filter { nameOf(it) == name }?.forEach {
                    val ri = rm.getInstance(it)
                    val original = rm.getMaterialInstanceAt(ri, 0)
                    val copy = MaterialInstance.duplicate(original, "highlight")
                    copy.setParameter("baseColorFactor", 1f, 0.35f, 0f, 1f)
                    rm.setMaterialInstanceAt(ri, 0, copy)
                    rm.setLayerMask(ri, 0xff, 0x1)
                    marks.add(Mark(it, original, copy))
                }
                label = name
                invalidator.requestRender()
            }
            DisposableEffect(model) { onDispose { clear() } }

            MaterialTheme(colorScheme = darkColorScheme()) {
                Box(Modifier.fillMaxSize()) {
                    SceneView(
                        modifier = Modifier.fillMaxSize(),
                        engine = engine,
                        modelLoader = modelLoader,
                        view = view,
                        renderInvalidator = invalidator,
                        onGestureListener = rememberOnGestureListener(onSingleTapConfirmed = { e, _ ->
                            view.pick(e.x.toInt(), view.viewport.height - e.y.toInt(),
                                Handler(Looper.getMainLooper())) { result ->
                                val name = nameOf(result.renderable)
                                if (name != null) select(name) else clear()
                            }
                            invalidator.requestRender()
                        })
                    ) {
                        model?.let { ModelNode(modelInstance = it, scaleToUnits = 0.8f) }
                    }
                    Column(Modifier.align(Alignment.TopCenter).safeDrawingPadding().padding(12.dp),
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        if (searching) {
                            OutlinedTextField(query, { query = it }, singleLine = true,
                                placeholder = { Text("Search") },
                                modifier = Modifier.fillMaxWidth().background(Color(0xDD000000)))
                            if (query.length >= 2) {
                                allNames.filter { it.contains(query.trim(), ignoreCase = true) }.take(6).forEach { n ->
                                    Text(n, color = Color.White,
                                        modifier = Modifier.fillMaxWidth().background(Color(0xFF222222))
                                            .clickable { select(n); query = ""; searching = false }
                                            .padding(12.dp))
                                }
                            }
                        }
                        if (label.isNotEmpty()) {
                            Text(label, color = Color(0xFFFFD54F), fontSize = 18.sp, fontWeight = FontWeight.Bold,
                                modifier = Modifier.padding(top = 6.dp)
                                    .background(Color(0xF20B1B3A), RoundedCornerShape(12.dp))
                                    .padding(horizontal = 14.dp, vertical = 8.dp))
                        }
                    }
                    Column(Modifier.align(Alignment.CenterEnd).safeDrawingPadding().padding(end = 6.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                        horizontalAlignment = Alignment.End) {
                        val small = PaddingValues(horizontal = 12.dp)
                        FilledTonalButton(onClick = { searching = !searching; query = "" },
                            contentPadding = small) { Text(if (searching) "✕" else "🔍") }
                        FilledTonalButton(onClick = { clear(); bones = !bones; layers() },
                            contentPadding = small) { Text(if (bones) "Bones ✓" else "Bones") }
                        FilledTonalButton(onClick = { clear(); viscera = !viscera; layers() },
                            contentPadding = small) { Text(if (viscera) "Viscera ✓" else "Viscera") }
                        if (label.isNotEmpty()) {
                            FilledTonalButton(onClick = {
                                val s = marks.map { it.entity }.toSet(); show { it !in s && (if (nameOf(it) in organs) viscera else bones) }; clear()
                            }, contentPadding = small) { Text("Hide") }
                            FilledTonalButton(onClick = {
                                val s = marks.map { it.entity }.toSet(); show { it in s }
                            }, contentPadding = small) { Text("Isolate") }
                        }
                        FilledTonalButton(onClick = { bones = true; viscera = true; clear(); show { true } },
                            contentPadding = small) { Text("Show all") }
                    }
                    Text("BodyParts3D, © The Database Center for Life Science, CC BY 4.0 (converted)",
                        color = Color.Gray, fontSize = 9.sp,
                        modifier = Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(4.dp))
                }
            }
        }
    }
}
'''
Path("app/src/main/java/com/anaverse3d/app/MainActivity.kt").write_text(KOTLIN)

with open("app/build.gradle.kts", "a") as f:
    f.write('\nandroid { buildTypes { getByName("debug") { isDebuggable = false } } }\n')
if Path("MainActivity.kt").exists():
    Path("app/src/main/java/com/anaverse3d/app/MainActivity.kt").write_text(Path("MainActivity.kt").read_text())Path("app/src/main/assets/info.txt").write_text(Path("info.txt").read_text(encoding="utf-8"), encoding="utf-8")
ui = Path("app/src/main/java/com/anaverse3d/app/MainActivity.kt")
code = ui.read_text()
mark = "val marks = remember { mutableListOf<Mark>() }\n"
credit = 'Text("BodyParts3D,'
assert mark in code and credit in code
code = code.replace("import androidx.compose.foundation.clickable\n", """import androidx.compose.foundation.clickable
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
""")
code = code.replace(mark, mark + """            var showInfo by remember { mutableStateOf(false) }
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
code = code.replace(credit, """if (label.isNotEmpty()) {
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
ui.write_text(code)
