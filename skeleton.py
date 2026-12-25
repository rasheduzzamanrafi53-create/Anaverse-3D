import io, re, subprocess, sys, zipfile
from pathlib import Path
import numpy as np
import trimesh

BASE = "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/"

def get(name):
    subprocess.run(["curl", "-fL", "--retry", "3", "-o", name, BASE + name], check=True)

get("isa_element_parts.txt")
get("isa_BP3D_4.0_obj_99.zip")

ids = set()
pattern = r"sternum|manubrium|xiphoid|costal cartilage"
for line in open("isa_element_parts.txt", encoding="utf-8", errors="ignore"):
    cols = [c.strip().lower() for c in line.split("\t")]
    if any(c in ("bone organ", "tooth") or re.search(pattern, c) for c in cols):
        ids.update(re.findall(r"FJ\d+M?", line))

if not ids:
    sys.exit("No bones found")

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

out = Path("app/src/main/assets/models/model.glb")
out.write_bytes(trimesh.exchange.gltf.export_glb(scene, include_normals=True))

main = Path("app/src/main/java/com/anaverse3d/app/MainActivity.kt")
code = main.read_text()
code = code.replace("import android.os.Bundle", """import android.os.Bundle
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color""")
code = code.replace("            SceneView(", "            Box(Modifier.fillMaxSize()) {\n            SceneView(")
code = code.replace("scaleToUnits = 1.0f) }\n            }", """scaleToUnits = 0.8f) }
            }
            Text(
                "BodyParts3D, © The Database Center for Life Science, CC BY 4.0 (converted)",
                color = Color.Gray,
                modifier = Modifier.align(Alignment.BottomCenter).safeDrawingPadding()
            )
            }""")
main.write_text(code)
