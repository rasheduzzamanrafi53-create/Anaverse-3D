import importlib, io, json, re, subprocess, sys, zipfile
from collections import Counter
from pathlib import Path
import numpy as np

subprocess.run([sys.executable, "-m", "pip", "install", "--break-system-packages", "fast-simplification"], check=True)
importlib.invalidate_caches()
import trimesh

BASE = "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/"

def get(name):
    subprocess.run(["curl", "-fL", "--retry", "3", "-o", name, BASE + name], check=True)

get("isa_element_parts.txt")
get("isa_BP3D_4.0_obj_99.zip")

ID = re.compile(r"^(FMA|BP|FJ)\d+M?$")
rows = []
for line in open("isa_element_parts.txt", encoding="utf-8", errors="ignore"):
    cols = [c.strip() for c in line.split("\t")]
    fj = re.findall(r"FJ\d+M?", line)
    texts = [c for c in cols if c and not ID.match(c)]
    if fj and texts:
        rows.append((texts[0], fj))

count = Counter()
for name, fj in rows:
    count[name] += len(fj)

pattern = r"sternum|manubrium|xiphoid|costal cartilage"
ids = set()
soft_ids = set()
for name, fj in rows:
    n = name.lower()
    if "cartilage" in n:
        soft_ids.update(fj) if count[name] < 40 else None
    if n in ("bone organ", "tooth") or re.search(pattern, n):
        ids.update(fj)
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

def material(rgb):
    return trimesh.visual.material.PBRMaterial(
        baseColorFactor=rgb + [255], metallicFactor=0.0, roughnessFactor=0.7)

bone = material([232, 218, 184])
cartilage = material([180, 220, 245])

meshes = {}
with zipfile.ZipFile("isa_BP3D_4.0_obj_99.zip") as z:
    for path in z.namelist():
        key = Path(path).stem
        if path.endswith(".obj") and key in ids:
            m = trimesh.load(io.BytesIO(z.read(path)), file_type="obj", force="mesh")
            m.merge_vertices(merge_norm=True, merge_tex=True)
            if len(m.faces) > 1000:
                m = m.simplify_quadric_decimation(face_count=len(m.faces) // 2)
            soft = key in soft_ids or "cartilage" in names.get(key, "").lower()
            m.visual = trimesh.visual.TextureVisuals(material=cartilage if soft else bone)
            meshes[key] = m
print("bones:", len(meshes), "cartilage:", len(soft_ids & set(meshes)))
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

final = {}
for k in meshes:
    n = textbook(names.get(k, k))
    final[k] = custom.get(n.lower(), n)

assets = Path("app/src/main/assets")
(assets / "models/model.glb").write_bytes(
    trimesh.exchange.gltf.export_glb(scene, include_normals=True))
(assets / "names.json").write_text(json.dumps(final))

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
import org.json.JSONObject

class Mark(val entity: Int, val original: MaterialInstance, val copy: MaterialInstance)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val names = JSONObject(assets.open("names.json").bufferedReader().readText())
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
            fun show(visible: (Int) -> Boolean) {
                val rm = engine.renderableManager
                currentModel?.asset?.renderableEntities?.forEach {
                    rm.setLayerMask(rm.getInstance(it), 0xff, if (visible(it)) 0x1 else 0x0)
                }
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
                                placeholder = { Text("Search bone") },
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
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                        horizontalAlignment = Alignment.End) {
                        val small = PaddingValues(horizontal = 12.dp)
                        FilledTonalButton(onClick = { searching = !searching; query = "" },
                            contentPadding = small) { Text(if (searching) "✕" else "🔍") }
                        if (label.isNotEmpty()) {
                            FilledTonalButton(onClick = {
                                val s = marks.map { it.entity }.toSet(); show { it !in s }; clear()
                            }, contentPadding = small) { Text("Hide") }
                            FilledTonalButton(onClick = {
                                val s = marks.map { it.entity }.toSet(); show { it in s }
                            }, contentPadding = small) { Text("Isolate") }
                        }
                        FilledTonalButton(onClick = { show { true }; clear() },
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
