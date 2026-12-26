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
for name, fj in rows:
    n = name.lower()
    if n in ("bone organ", "tooth") or re.search(pattern, n):
        ids.update(fj)
if not ids:
    sys.exit("No bones found")

names = {}
for name, fj in rows:
    for f in fj:
        old = names.get(f)
        if old is None or (count[name], -len(name)) < (count[old], -len(old)):
            names[f] = name

bone = trimesh.visual.material.PBRMaterial(
    baseColorFactor=[235, 222, 190, 255], metallicFactor=0.0, roughnessFactor=0.7)

meshes = {}
with zipfile.ZipFile("isa_BP3D_4.0_obj_99.zip") as z:
    for path in z.namelist():
        key = Path(path).stem
        if path.endswith(".obj") and key in ids:
            m = trimesh.load(io.BytesIO(z.read(path)), file_type="obj", force="mesh")
            if len(m.faces) > 400:
                m = m.simplify_quadric_decimation(face_count=max(400, len(m.faces) // 4))
            m.visual = trimesh.visual.TextureVisuals(material=bone)
            meshes[key] = m
print("bones:", len(meshes), "faces:", sum(len(m.faces) for m in meshes.values()))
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

assets = Path("app/src/main/assets")
(assets / "models/model.glb").write_bytes(
    trimesh.exchange.gltf.export_glb(scene, include_normals=True))
(assets / "names.json").write_text(
    json.dumps({k: names.get(k, k).capitalize() for k in meshes}))

KOTLIN = r'''package com.anaverse3d.app

import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.google.android.filament.MaterialInstance
import io.github.sceneview.SceneView
import io.github.sceneview.rememberEngine
import io.github.sceneview.rememberModelInstance
import io.github.sceneview.rememberModelLoader
import io.github.sceneview.rememberOnGestureListener
import io.github.sceneview.rememberView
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
            SideEffect {
                view.isShadowingEnabled = false
                view.ambientOcclusionOptions = view.ambientOcclusionOptions.apply { enabled = false }
                view.bloomOptions = view.bloomOptions.apply { enabled = false }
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
            }
            fun show(visible: (Int) -> Boolean) {
                val rm = engine.renderableManager
                currentModel?.asset?.renderableEntities?.forEach {
                    rm.setLayerMask(rm.getInstance(it), 0xff, if (visible(it)) 0x1 else 0x0)
                }
            }
            DisposableEffect(model) { onDispose { clear() } }

            MaterialTheme(colorScheme = darkColorScheme()) {
                Box(Modifier.fillMaxSize()) {
                    SceneView(
                        modifier = Modifier.fillMaxSize(),
                        engine = engine,
                        modelLoader = modelLoader,
                        view = view,
                        onGestureListener = rememberOnGestureListener(onSingleTapConfirmed = { e, _ ->
                            view.pick(e.x.toInt(), view.viewport.height - e.y.toInt(),
                                Handler(Looper.getMainLooper())) { result ->
                                val name = nameOf(result.renderable)
                                if (name != null) select(name) else clear()
                            }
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
                                allNames.filter { it.contains(query, ignoreCase = true) }.take(6).forEach { n ->
                                    Text(n, color = Color.White,
                                        modifier = Modifier.fillMaxWidth().background(Color(0xFF222222))
                                            .clickable { select(n); query = ""; searching = false }
                                            .padding(12.dp))
                                }
                            }
                        }
                        Text(label, color = Color.White, fontSize = 18.sp, modifier = Modifier.padding(4.dp))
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
