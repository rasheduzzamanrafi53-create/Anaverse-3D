import io, json, re, subprocess, sys, zipfile
from collections import Counter
from pathlib import Path
import numpy as np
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
            m.visual = trimesh.visual.TextureVisuals(material=bone)
            meshes[key] = m
print("bones:", len(meshes))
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
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Text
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

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val names = JSONObject(assets.open("names.json").bufferedReader().readText())
        setContent {
            val engine = rememberEngine()
            val modelLoader = rememberModelLoader(engine)
            val view = rememberView(engine)
            val model = rememberModelInstance(modelLoader, "models/model.glb")
            val currentModel by rememberUpdatedState(model)
            var label by remember { mutableStateOf("") }
            val highlight = remember { arrayOfNulls<Any>(3) }

            fun clear() {
                val entity = highlight[0] as Int? ?: return
                val rm = engine.renderableManager
                rm.setMaterialInstanceAt(rm.getInstance(entity), 0, highlight[1] as MaterialInstance)
                engine.destroyMaterialInstance(highlight[2] as MaterialInstance)
                highlight.fill(null)
                label = ""
            }
            DisposableEffect(model) { onDispose { clear() } }

            Box(Modifier.fillMaxSize()) {
                SceneView(
                    modifier = Modifier.fillMaxSize(),
                    engine = engine,
                    modelLoader = modelLoader,
                    view = view,
                    onGestureListener = rememberOnGestureListener(onSingleTapConfirmed = { e, _ ->
                        view.pick(e.x.toInt(), view.viewport.height - e.y.toInt(),
                            Handler(Looper.getMainLooper())) { result ->
                            clear()
                            val entity = result.renderable
                            val id = currentModel?.asset?.getName(entity)
                            if (id != null && names.has(id)) {
                                val rm = engine.renderableManager
                                val ri = rm.getInstance(entity)
                                val original = rm.getMaterialInstanceAt(ri, 0)
                                val copy = MaterialInstance.duplicate(original, "highlight")
                                copy.setParameter("baseColorFactor", 1f, 0.35f, 0f, 1f)
                                rm.setMaterialInstanceAt(ri, 0, copy)
                                highlight[0] = entity
                                highlight[1] = original
                                highlight[2] = copy
                                label = names.getString(id)
                            }
                        }
                    })
                ) {
                    model?.let { ModelNode(modelInstance = it, scaleToUnits = 0.8f) }
                }
                Text(label, color = Color.White, fontSize = 22.sp,
                    modifier = Modifier.align(Alignment.TopCenter).safeDrawingPadding().padding(16.dp))
                Text("BodyParts3D, © The Database Center for Life Science, CC BY 4.0 (converted)",
                    color = Color.Gray, fontSize = 11.sp,
                    modifier = Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(8.dp))
            }
        }
    }
}
'''
Path("app/src/main/java/com/anaverse3d/app/MainActivity.kt").write_text(KOTLIN)
