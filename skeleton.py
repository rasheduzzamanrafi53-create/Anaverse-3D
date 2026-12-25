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
            val model = rememberModelInstance(modelLoader, "models/model.glb")
            val currentModel by rememberUpdatedState(model)
            var label by remember { mutableStateOf("") }
            var query by remember { mutableStateOf("") }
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
                        OutlinedTextField(query, { query = it }, singleLine = true,
                            placeholder = { Text("হাড় খুঁজুন (English)") },
                            modifier = Modifier.fillMaxWidth())
                        if (query.length >= 2) {
                            allNames.filter { it.contains(query, ignoreCase = true) }.take(6).forEach { n ->
                                Text(n, color = Color.White,
                                    modifier = Modifier.fillMaxWidth().background(Color(0xFF222222))
                                        .clickable { select(n); query = "" }.padding(12.dp))
                            }
                        }
                        Text(label, color = Color.White, fontSize = 22.sp, modifier = Modifier.padding(8.dp))
                    }
                    Column(Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(8.dp),
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(onClick = { val s = marks.map { it.entity }.toSet(); show { it !in s }; clear() },
                                enabled = label.isNotEmpty()) { Text("লুকাও") }
                            Button(onClick = { val s = marks.map { it.entity }.toSet(); show { it in s } },
                                enabled = label.isNotEmpty()) { Text("একা দেখো") }
                            Button(onClick = { show { true }; clear() }) { Text("সব দেখাও") }
                        }
                        Text("BodyParts3D, © The Database Center for Life Science, CC BY 4.0 (converted)",
                            color = Color.Gray, fontSize = 10.sp)
                    }
                }
            }
        }
    }
}
'''
Path("app/src/main/java/com/anaverse3d/app/MainActivity.kt").write_text(KOTLIN)
