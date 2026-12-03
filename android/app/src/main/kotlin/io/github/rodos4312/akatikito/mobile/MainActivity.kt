package io.github.rodos4312.akatikito.mobile

import android.app.Activity
import android.content.ContentValues
import android.content.Intent
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.webkit.MimeTypeMap
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import org.json.JSONObject
import java.io.File
import java.util.Locale
import java.util.concurrent.Executors

/**
 * Clean-room Android bridge that launches the embedded Akatikito Python core
 * natively inside Android via Chaquopy (no root required) and exposes its
 * localhost URL + bearer token and native Android speech recognition to Flutter.
 */
class MainActivity : FlutterActivity() {
    private val channelName = "akatikito/engine"
    private val voiceRequestCode = 4312
    private val executor = Executors.newSingleThreadExecutor()
    private val mainHandler = Handler(Looper.getMainLooper())
    @Volatile
    private var cachedInfo: Map<String, Any>? = null
    private var pendingVoiceResult: MethodChannel.Result? = null
    private var tts: TextToSpeech? = null
    private var ttsReady: Boolean = false

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, channelName)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "startLocalEngine" -> startLocalEngine(result)
                    "engineStatus" -> result.success(cachedInfo ?: mapOf("ok" to false, "running" to false))
                    "startVoiceInput" -> {
                        val lang = call.argument<String>("lang") ?: "el-GR"
                        startVoiceInput(lang, result)
                    }
                    "speakText" -> {
                        val text = call.argument<String>("text") ?: ""
                        val lang = call.argument<String>("lang") ?: "el-GR"
                        speakText(text, lang, result)
                    }
                    "stopSpeaking" -> {
                        tts?.stop()
                        result.success(mapOf("ok" to true))
                    }
                    "saveToDownloads" -> {
                        val sourcePath = call.argument<String>("sourcePath") ?: ""
                        val fileName = call.argument<String>("fileName") ?: ""
                        saveToDownloads(sourcePath, fileName, result)
                    }
                    "openUri" -> {
                        val uriStr = call.argument<String>("uri") ?: ""
                        val share = call.argument<Boolean>("share") ?: false
                        openOrShareUri(uriStr, share, result)
                    }
                    else -> result.notImplemented()
                }
            }
    }

    private fun speakText(text: String, lang: String, result: MethodChannel.Result) {
        val clean = text.trim()
        if (clean.isEmpty()) {
            result.success(mapOf("ok" to false))
            return
        }
        val locale = Locale.forLanguageTag(lang)
        if (tts == null) {
            tts = TextToSpeech(applicationContext) { status ->
                ttsReady = (status == TextToSpeech.SUCCESS)
                if (ttsReady) {
                    tts?.language = locale
                    tts?.speak(clean.take(3500), TextToSpeech.QUEUE_FLUSH, null, "akatikito_tts")
                }
            }
            result.success(mapOf("ok" to true))
            return
        }
        if (ttsReady) {
            tts?.language = locale
            tts?.speak(clean.take(3500), TextToSpeech.QUEUE_FLUSH, null, "akatikito_tts")
            result.success(mapOf("ok" to true))
        } else {
            result.success(mapOf("ok" to false, "error" to "TTS initializing"))
        }
    }

    override fun onDestroy() {
        pendingVoiceResult = null
        tts?.stop()
        tts?.shutdown()
        tts = null
        ttsReady = false
        executor.shutdown()
        super.onDestroy()
    }

    private fun saveToDownloads(sourcePath: String, fileName: String, result: MethodChannel.Result) {
        executor.execute {
            try {
                val src = File(sourcePath)
                if (!src.exists() || !src.isFile) {
                    mainHandler.post { result.success(mapOf("ok" to false, "error" to "Source file not found")) }
                    return@execute
                }
                val safeName = fileName.trim().ifEmpty { src.name }.replace(Regex("[\\\\/:*?\"<>|]"), "_")
                val ext = safeName.substringAfterLast('.', "").lowercase(Locale.US)
                val mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) ?: "application/octet-stream"

                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    val values = ContentValues().apply {
                        put(MediaStore.Downloads.DISPLAY_NAME, safeName)
                        put(MediaStore.Downloads.MIME_TYPE, mime)
                        put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/Akatikito")
                        put(MediaStore.Downloads.IS_PENDING, 1)
                    }
                    val resolver = applicationContext.contentResolver
                    val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                        ?: throw IllegalStateException("MediaStore insert returned null")
                    try {
                        resolver.openOutputStream(uri)?.use { out ->
                            src.inputStream().use { inp -> inp.copyTo(out) }
                        } ?: throw IllegalStateException("Cannot open MediaStore output stream")
                        val done = ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }
                        resolver.update(uri, done, null, null)
                    } catch (e: Exception) {
                        resolver.delete(uri, null, null)
                        throw e
                    }
                    mainHandler.post {
                        result.success(mapOf(
                            "ok" to true,
                            "displayPath" to "Download/Akatikito/$safeName",
                            "uri" to uri.toString(),
                        ))
                    }
                } else {
                    @Suppress("DEPRECATION")
                    val dlDir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "Akatikito")
                    dlDir.mkdirs()
                    val dst = File(dlDir, safeName)
                    src.copyTo(dst, overwrite = true)
                    mainHandler.post {
                        result.success(mapOf(
                            "ok" to true,
                            "displayPath" to "Download/Akatikito/$safeName",
                            "uri" to dst.absolutePath,
                        ))
                    }
                }
            } catch (e: Exception) {
                mainHandler.post {
                    result.success(mapOf("ok" to false, "error" to (e.message ?: e.toString())))
                }
            }
        }
    }

    private fun openOrShareUri(uriStr: String, share: Boolean, result: MethodChannel.Result) {
        try {
            val clean = uriStr.trim()
            if (clean.isEmpty()) {
                result.success(mapOf("ok" to false, "error" to "Κενή διαδρομή αρχείου."))
                return
            }
            val uri = android.net.Uri.parse(clean)
            if (uri.scheme != "content" && uri.scheme != "http" && uri.scheme != "https") {
                result.success(mapOf("ok" to false, "error" to "Το αρχείο αποθηκεύτηκε τοπικά: $clean"))
                return
            }
            val mime = applicationContext.contentResolver.getType(uri) ?: "*/*"
            val intent = if (share) {
                Intent(Intent.ACTION_SEND).apply {
                    type = mime
                    putExtra(Intent.EXTRA_STREAM, uri)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
            } else {
                Intent(Intent.ACTION_VIEW).apply {
                    setDataAndType(uri, mime)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
            }
            val chooser = Intent.createChooser(
                intent,
                if (share) "Κοινοποίηση αρχείου" else "Άνοιγμα αρχείου",
            )
            startActivity(chooser)
            result.success(mapOf("ok" to true))
        } catch (e: Exception) {
            result.success(mapOf("ok" to false, "error" to (e.message ?: e.toString())))
        }
    }

    private fun startVoiceInput(lang: String, result: MethodChannel.Result) {
        try {
            pendingVoiceResult?.success(mapOf("ok" to false, "cancelled" to true))
            pendingVoiceResult = result
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, lang)
                putExtra(RecognizerIntent.EXTRA_PROMPT, "Μίλα στον Ακατίκητο…")
            }
            @Suppress("DEPRECATION")
            startActivityForResult(intent, voiceRequestCode)
        } catch (e: Exception) {
            pendingVoiceResult = null
            result.success(mapOf("ok" to false, "error" to "Δεν βρέθηκε υπηρεσία αναγνώρισης ομιλίας στη συσκευή (${e.message ?: ""})."))
        }
    }

    @Deprecated("Required for FlutterActivity speech intent result")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == voiceRequestCode) {
            val cb = pendingVoiceResult
            pendingVoiceResult = null
            if (cb != null) {
                if (resultCode == Activity.RESULT_OK && data != null) {
                    val matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
                    val text = matches?.firstOrNull()?.trim() ?: ""
                    cb.success(mapOf("ok" to text.isNotEmpty(), "text" to text))
                } else {
                    cb.success(mapOf("ok" to false, "cancelled" to true))
                }
            }
            return
        }
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
    }

    private fun startLocalEngine(result: MethodChannel.Result) {
        val existing = cachedInfo
        if (existing != null && existing["ok"] == true) {
            result.success(existing)
            return
        }
        executor.execute {
            try {
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(applicationContext))
                }
                val py = Python.getInstance()
                val mod = py.getModule("mobile_server")
                val rawJson = mod.callAttr("start_mobile_engine", filesDir.absolutePath).toString()
                val obj = JSONObject(rawJson)
                val map = mapOf(
                    "ok" to obj.optBoolean("ok", false),
                    "running" to obj.optBoolean("ok", false),
                    "url" to obj.optString("url", ""),
                    "token" to obj.optString("token", ""),
                    "workspace" to obj.optString("workspace", ""),
                    "error" to obj.optString("error", "")
                )
                if (map["ok"] == true) {
                    cachedInfo = map
                }
                mainHandler.post { result.success(map) }
            } catch (e: Exception) {
                val err = mapOf(
                    "ok" to false,
                    "running" to false,
                    "error" to (e.message ?: e.toString())
                )
                mainHandler.post { result.success(err) }
            }
        }
    }
}
