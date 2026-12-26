package com.anaverse3d.app

import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.google.android.filament.MaterialInstance
import io.github.sceneview.*
import io.github.sceneview.math.Position
import io.github.sceneview.math.Rotation
import org.json.JSONArray
import org.json.JSONObject

class Mark(val entity: Int, val original: MaterialInstance, val copy: MaterialInstance)
class Cam(var x: Float = 0f, var y: Float = 0f, var zoom: Float = 1f)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val names = JSONObject(assets.open("names.json").bufferedReader().readText())
        val organs = runCatching {
            val a = JSONArray(assets.open("organs.json").bufferedReader().readText())
            (0 until a.length()).map { a.getString(it) }.toSet()
        }.getOrDefault(emptySet())
        val allNames = names.keys().asSequence().map { names.getString(it) }.distinct().sorted().toList()
        setContent {
            val engine = rememberEngine()
            val modelLoader = rememberModelLoader(engine)
            val view = rememberView(engine)
            val invalidator = rememberRenderInvalidator()
            val camera = rememberCameraNode(engine) { position = Position(0f, 0f, 1.3f) }
            val model = rememberModelInstance(modelLoader, "models/model.glb")
            val currentModel by rememberUpdatedState(model)
            val cam = remember { Cam() }
            var yaw by remember { mutableFloatStateOf(0f) }
            var pitch by remember { mutableFloatStateOf(0f) }
            var label by remember { mutableStateOf("") }
            var query by remember { mutableStateOf("") }
            var searching by remember { mutableStateOf(false) }
            var viscera by remember { mutableStateOf(true) }
            var bones by remember { mutableStateOf(true) }
            var multiSelect by remember { mutableStateOf(false) }
            val hidden = remember { mutableSetOf<Int>() }
            val isolated = remember { mutableSetOf<Int>() }
            val marks = remember { mutableListOf<Mark>() }

            fun moveCamera() {
                camera.position = Position(cam.x, cam.y, 1.3f)
                view.camera?.setScaling(cam.zoom.toDouble(), cam.zoom.toDouble())
                invalidator.requestRender()
            }
            LaunchedEffect(view, model) {
                view.isShadowingEnabled = false
                view.ambientOcclusionOptions = view.ambientOcclusionOptions.apply { enabled = false }
                view.bloomOptions = view.bloomOptions.apply { enabled = false }
                view.multiSampleAntiAliasingOptions = view.multiSampleAntiAliasingOptions.apply { enabled = false }
                moveCamera()
            }
            SideEffect { invalidator.requestRender() }

            fun nameOf(entity: Int): String? {
                val id = currentModel?.asset?.getName(entity) ?: return null
                return if (names.has(id)) names.getString(id) else null
            }
            fun refresh() {
                val rm = engine.renderableManager
                currentModel?.asset?.renderableEntities?.forEach {
                    val inLayer = if (nameOf(it) in organs) viscera else bones
                    val visible = inLayer && it !in hidden && (isolated.isEmpty() || it in isolated)
                    rm.setLayerMask(rm.getInstance(it), 0xff, if (visible) 0x1 else 0x0)
                }
                invalidator.requestRender()
            }
            fun unmark(mark: Mark) {
                val rm = engine.renderableManager
                rm.setMaterialInstanceAt(rm.getInstance(mark.entity), 0, mark.original)
                engine.destroyMaterialInstance(mark.copy)
                marks.remove(mark)
            }
            fun updateLabel() {
                val chosen = marks.mapNotNull { nameOf(it.entity) }.distinct()
                label = if (chosen.size > 1) "${chosen.size} selected" else chosen.firstOrNull() ?: ""
                invalidator.requestRender()
            }
            fun clear() {
                marks.toList().forEach { unmark(it) }
                updateLabel()
            }
            fun select(name: String) {
                if (!multiSelect) clear()
                val old = marks.filter { nameOf(it.entity) == name }
                if (old.isNotEmpty()) {
                    old.forEach { unmark(it) }
                } else {
                    val rm = engine.renderableManager
                    currentModel?.asset?.renderableEntities?.filter { nameOf(it) == name }?.forEach {
                        val ri = rm.getInstance(it)
                        val original = rm.getMaterialInstanceAt(ri, 0)
                        val copy = MaterialInstance.duplicate(original, "highlight")
                        copy.setParameter("baseColorFactor", 1f, 0.35f, 0f, 1f)
                        rm.setMaterialInstanceAt(ri, 0, copy)
                        marks.add(Mark(it, original, copy))
                        hidden.remove(it)
                        if (isolated.isNotEmpty()) isolated.add(it)
                    }
                    refresh()
                }
                updateLabel()
            }
            fun tap(p: Offset) {
                view.pick(p.x.toInt(), view.viewport.height - p.y.toInt(),
                    Handler(Looper.getMainLooper())) { result ->
                    val name = nameOf(result.renderable)
                    if (name != null) select(name) else if (!multiSelect) clear()
                }
                invalidator.requestRender()
            }
            DisposableEffect(model) { onDispose { clear(); hidden.clear(); isolated.clear() } }

            MaterialTheme(colorScheme = darkColorScheme()) {
                Box(Modifier.fillMaxSize()) {
                    SceneView(
                        modifier = Modifier.fillMaxSize(),
                        engine = engine,
                        modelLoader = modelLoader,
                        view = view,
                        renderInvalidator = invalidator,
                        cameraNode = camera,
                        cameraManipulator = null
                    ) {
                        model?.let {
                            ModelNode(modelInstance = it, scaleToUnits = 0.8f,
                                rotation = Rotation(x = pitch, y = yaw))
                        }
                    }
                    Box(Modifier.fillMaxSize().pointerInput(Unit) {
                        awaitEachGesture {
                            val down = awaitFirstDown()
                            var travelled = 0f
                            var multi = false
                            do {
                                val event = awaitPointerEvent()
                                val fingers = event.changes.count { it.pressed }
                                val move = event.calculatePan()
                                if (fingers >= 2) {
                                    multi = true
                                    cam.zoom = (cam.zoom * event.calculateZoom()).coerceIn(0.8f, 15f)
                                    val unit = 0.85f * 1.3f / size.height / cam.zoom
                                    cam.x = (cam.x - move.x * unit).coerceIn(-0.4f, 0.4f)
                                    cam.y = (cam.y + move.y * unit).coerceIn(-0.5f, 0.5f)
                                    moveCamera()
                                } else if (fingers == 1 && !multi) {
                                    travelled += move.getDistance()
                                    if (travelled > viewConfiguration.touchSlop) {
                                        yaw += move.x * 0.3f
                                        pitch = (pitch + move.y * 0.3f).coerceIn(-89f, 89f)
                                    }
                                }
                                event.changes.forEach { it.consume() }
                            } while (event.changes.any { it.pressed })
                            if (!multi && travelled <= viewConfiguration.touchSlop) tap(down.position)
                        }
                    })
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
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                        horizontalAlignment = Alignment.End) {
                        val small = PaddingValues(horizontal = 12.dp)
                        FilledTonalButton(onClick = { searching = !searching; query = "" },
                            contentPadding = small) { Text(if (searching) "✕" else "🔍") }
                        FilledTonalButton(onClick = { multiSelect = !multiSelect; if (!multiSelect) clear() },
                            contentPadding = small) { Text(if (multiSelect) "Multi ✓" else "Multi") }
                        FilledTonalButton(onClick = { clear(); bones = !bones; refresh() },
                            contentPadding = small) { Text(if (bones) "Bones ✓" else "Bones") }
                        FilledTonalButton(onClick = { clear(); viscera = !viscera; refresh() },
                            contentPadding = small) { Text(if (viscera) "Viscera ✓" else "Viscera") }
                        if (label.isNotEmpty()) {
                            FilledTonalButton(onClick = {
                                hidden.addAll(marks.map { it.entity }); clear(); refresh()
                            }, contentPadding = small) { Text("Hide") }
                            FilledTonalButton(onClick = {
                                isolated.clear(); isolated.addAll(marks.map { it.entity }); refresh()
                            }, contentPadding = small) { Text("Isolate") }
                        }
                        FilledTonalButton(onClick = {
                            bones = true; viscera = true; multiSelect = false
                            hidden.clear(); isolated.clear(); clear(); refresh()
                            yaw = 0f; pitch = 0f; cam.x = 0f; cam.y = 0f; cam.zoom = 1f
                            moveCamera()
                        }, contentPadding = small) { Text("Show all") }
                    }
                    Text("BodyParts3D, © The Database Center for Life Science, CC BY 4.0 (converted)",
                        color = Color.Gray, fontSize = 9.sp,
                        modifier = Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(4.dp))
                }
            }
        }
    }
}
