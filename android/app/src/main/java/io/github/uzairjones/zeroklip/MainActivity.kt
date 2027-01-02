package io.github.uzairjones.zeroklip

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.app.KeyguardManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.print.PrintAttributes
import android.print.PrintManager
import android.provider.OpenableColumns
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.webkit.JsResult
import android.webkit.MimeTypeMap
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.TextView
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import androidx.webkit.ProxyConfig
import androidx.webkit.ProxyController
import androidx.webkit.WebViewFeature
import java.io.File
import java.io.IOException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.CountDownLatch
import org.json.JSONArray
import org.json.JSONObject

/** The window with the pages. */
class MainActivity : Activity() {
    val app get() = application as App
    private lateinit var frame: FrameLayout
    private var view: WebView? = null
    private var bridge: Bridge? = null
    private var inside = false
    private var layers = 0      // menus and dialogs that are open on top of the page
    private var last: String? = null        // the page that was open when Android ended the app
    private val saver = Saver(this, false)
    private var picking: ((Uri?) -> Unit)? = null
    private var attaching: ValueCallback<Array<Uri>>? = null
    private var unlocking: ((Boolean) -> Unit)? = null
    private val goBack by lazy { if (Build.VERSION.SDK_INT >= 33) OnBackInvokedCallback { back() } else null }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        last = state?.getString("page")
        frame = FrameLayout(this).apply { setBackgroundColor(getColor(R.color.night)) }
        setContentView(frame)
        keepClearOfBars(frame)
        open()
    }

    @SuppressLint("SetJavaScriptEnabled")       // these are this app's own pages: see Pages
    private fun open() {
        val newest = try {
            Regex("Chrome/(\\d+)").find(WebSettings.getDefaultUserAgent(this))?.groupValues?.get(1)?.toInt() ?: 0
        } catch (_: Exception) {        // there is no web view, or it is being updated right now
            0
        }
        if (newest < OLDEST) return say(getString(R.string.old_web_view))
        if (BuildConfig.DEBUG) WebView.setWebContentsDebuggingEnabled(true)        // for the tests
        val made = WebView(this)
        made.setBackgroundColor(getColor(R.color.night))
        made.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true        // the theme and the open part of the menu
            allowFileAccess = false
            allowContentAccess = false
            setSupportMultipleWindows(false)
            setGeolocationEnabled(false)
            @Suppress("DEPRECATION")
            savePassword = false
        }
        val bodies = Bodies()
        made.webViewClient = Pages(this, bodies)
        made.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(view: WebView, chosen: ValueCallback<Array<Uri>>, wanted: FileChooserParams): Boolean {
                attach(chosen, wanted)
                return true
            }

            // As Android shows it, but without the made-up address of the pages in the title
            override fun onJsConfirm(view: WebView, url: String, message: String, result: JsResult): Boolean {
                AlertDialog.Builder(this@MainActivity).setMessage(message)
                    .setPositiveButton(android.R.string.ok) { _, _ -> result.confirm() }
                    .setNegativeButton(android.R.string.cancel) { _, _ -> result.cancel() }
                    .setOnCancelListener { result.cancel() }.show()
                return true
            }
        }
        bridge = Bridge(this, bodies).also { made.addJavascriptInterface(it, "phone") }
        frame.removeAllViews()
        frame.addView(made, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        view = made
        shutOff { if (view === made) made.loadUrl(Pages.START) }       // it asks how far the engine is, and goes on from there
    }

    /**
     * Leaves the web view no way out. The pages don't need one: Pages answers everything. But by itself, it asks Google about the
     * fields it sees in them. Nothing can listen at the address where this leads to, because apps don't get ports below 1024.
     */
    private fun shutOff(done: Runnable) {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)) return done.run()
        ProxyController.getInstance().setProxyOverride(ProxyConfig.Builder().addProxyRule("127.0.0.1:9").removeImplicitRules().build(), ::runOnUiThread, done)
    }

    private fun shut() {
        bridge?.close()
        view?.let { frame.removeView(it); it.destroy() }
        view = null
    }

    fun reopen() {
        last = view?.url
        shut()
        if (!isFinishing) open()
    }

    private fun say(text: String) {
        val space = (24 * resources.displayMetrics.density).toInt()
        frame.removeAllViews()
        frame.addView(TextView(this).apply {
            this.text = text
            textSize = 17f
            gravity = Gravity.CENTER
            setTextColor(getColor(R.color.bright))
            setPadding(space, space, space, space)
        }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    }

    /** Runs a line of script in the pages. */
    fun run(script: String) = runOnUiThread { view?.evaluateJavascript(script, null) }

    fun isDark() = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES

    override fun onConfigurationChanged(now: Configuration) {
        super.onConfigurationChanged(now)
        run("window.phoneTheme && phoneTheme(${isDark()})")
    }

    // ------------------------------------------------------------ what the pages ask

    /** Called on a worker thread, and may take as long as it needs. */
    fun answer(name: String, given: String): String {
        val first = JSONArray(given).opt(0)
        return when (name) {
            // The file window of Android 7 opens a zip like a folder, unless it is held
            "state" -> JSONObject(app.ask(name)).put("hold", Build.VERSION.SDK_INT < Build.VERSION_CODES.O).toString()
            "about" -> JSONObject(app.ask(name)).put("version", BuildConfig.VERSION_NAME).toString()
            "notice" -> JSONObject.quote(listOf("NOTICE", "licences-engine.txt", "licences.txt").joinToString("\n\n\n") { assets.open("licences/$it").bufferedReader().use { file -> file.readText() } })
            "setup" -> app.ask(name, first)
            "pick" -> pick(first as String)
            "restore" -> restore(first as String)
            "open" -> {
                app.ask("opened")
                runOnUiThread {
                    val page = last?.takeIf { Pages.isOwn(Uri.parse(it)) && it != Pages.START } ?: Pages.HOME
                    last = null
                    view?.loadUrl(page)
                }
                "true"
            }
            "file" -> fetch(first as String).let { "true" }
            "backup" -> backup()
            "key" -> key()
            "forgotten" -> forgotten(first as String, JSONArray(given).getString(1))
            "print" -> print().let { "true" }
            "source" -> runOnUiThread { openOutside(Uri.parse("https://github.com/UzairJones/ZeroKlip/releases")) }.let { "true" }
            else -> throw IllegalArgumentException(name)
        }
    }

    /** Gets a document from the engine and shows it. */
    fun fetch(address: String) {
        if (!address.startsWith("/api/v1/")) return
        Thread {
            val found = try {
                app.request("GET", address, emptyMap(), null)
            } catch (_: Exception) {
                null
            }
            if (found == null || found.status != 200) {
                val why = try {
                    JSONObject(String(found!!.data)).getString("detail")
                } catch (_: Exception) {
                    getString(R.string.not_opened)
                }
                return@Thread run("phoneToast(${JSONObject.quote(why)})")
            }
            val name = NAME.find(found.headers["content-disposition"].orEmpty())?.groupValues?.get(1)
            val file = SharedFiles.make(this, name ?: "document.${MimeTypeMap.getSingleton().getExtensionFromMimeType(found.headers["content-type"]?.substringBefore(';')) ?: "bin"}")
            file.writeBytes(found.data)
            runOnUiThread { startActivity(Intent(this, FileActivity::class.java).putExtra(FileActivity.FILE, file.path)) }
        }.start()
    }

    fun openOutside(url: Uri) {
        if (url.scheme !in listOf("https", "http", "mailto", "tel")) return
        try {
            startActivity(Intent(if (url.scheme == "tel") Intent.ACTION_DIAL else Intent.ACTION_VIEW, url))
        } catch (_: ActivityNotFoundException) {
            // There is no app for it
        }
    }

    private fun print() = runOnUiThread {
        val page = view ?: return@runOnUiThread
        val name = page.title.orEmpty().ifEmpty { "ZeroKlip" }
        try {
            (getSystemService(Context.PRINT_SERVICE) as PrintManager).print(name, page.createPrintDocumentAdapter(name), PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.ISO_A4).build())
        } catch (_: RuntimeException) {
            run("phoneToast(${JSONObject.quote(getString(R.string.no_printing))})")
        }
    }

    // ------------------------------------------------------------ backups and the key

    private fun <T> onScreen(ask: ((T) -> Unit) -> Unit): T {
        val done = CountDownLatch(1)
        var answer: T? = null
        runOnUiThread { ask { answer = it; done.countDown() } }
        done.await()
        @Suppress("UNCHECKED_CAST")
        return answer as T
    }

    private fun backup(): String {
        val file = SharedFiles.make(this, "zeroklip-backup-${SimpleDateFormat("yyyyMMdd-HHmm", Locale.ROOT).format(Date())}.zip")
        if (app.ask("backup", file.path) != "true") return "false"
        val saved = onScreen { then -> saver.save(file, file.name, "application/zip", then) }
        file.delete()
        if (saved) app.ask("saved", "backup")
        return saved.toString()
    }

    private fun key(): String {
        val path = JSONArray("[${app.ask("key")}]").getString(0)
        if (path.isEmpty()) return "false"
        val saved = onScreen { then -> saver.save(File(path), "zeroklip-data.key", "application/octet-stream", then) }
        if (saved) app.ask("saved", "key")
        return saved.toString()
    }

    /** A new password for someone who forgot it. Whoever can unlock this phone may set one. */
    private fun forgotten(email: String, password: String): String {
        @Suppress("DEPRECATION")        // the newer way is only there since Android 11
        val lock = (getSystemService(KEYGUARD_SERVICE) as KeyguardManager).createConfirmDeviceCredentialIntent(getString(R.string.app_name), getString(R.string.confirm))
            ?: return JSONObject().put("done", false).put("error", getString(R.string.no_lock)).toString()
        val known = onScreen<Boolean> { then ->
            unlocking = then
            @Suppress("DEPRECATION")
            startActivityForResult(lock, UNLOCK)
        }
        return if (known) app.ask("forgotten", email, password) else JSONObject().put("done", false).toString()
    }

    private val archive get() = File(cacheDir, "restore.zip")

    /** Lets the user choose a backup, which is kept here until it is put in place, or a key, which is text. */
    private fun pick(what: String): String {
        val place = onScreen<Uri?> { then ->
            picking = then
            try {
                @Suppress("DEPRECATION")
                startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), PICK)
            } catch (_: ActivityNotFoundException) {
                picking = null
                then(null)
            }
        } ?: return "null"
        return try {
            contentResolver.openInputStream(place)!!.use { from ->
                if (what == "key") return JSONObject().put("name", nameOf(place)).put("text", String(from.readNBytesUpTo(1000))).toString()
                archive.outputStream().use { from.copyTo(it) }
            }
            JSONObject().put("name", nameOf(place)).toString()
        } catch (_: IOException) {
            JSONObject().put("error", getString(R.string.not_read)).toString()
        } catch (_: SecurityException) {
            JSONObject().put("error", getString(R.string.not_read)).toString()
        }
    }

    private fun java.io.InputStream.readNBytesUpTo(most: Int): ByteArray {
        val data = ByteArray(most)
        var size = 0
        while (size < most) {
            val more = read(data, size, most - size)
            if (more < 0) break
            size += more
        }
        return data.copyOf(size)
    }

    /** Another app answers which file was chosen. It could name one of this app, which only this app can read. */
    private fun isFromOutside(place: Uri?) = place?.scheme == "content" && place.authority != "$packageName.documents"

    private fun nameOf(place: Uri) = contentResolver.query(place, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null } ?: "file"

    private fun restore(key: String): String {
        if (!archive.isFile) return JSONObject().put("error", getString(R.string.choose_first)).toString()
        val answer = app.ask("restore", archive.path, key)
        if (JSONObject(answer).isNull("error")) archive.delete()
        return answer
    }

    /** A file for a page, such as a receipt or a bank statement. */
    private fun attach(chosen: ValueCallback<Array<Uri>>, wanted: WebChromeClient.FileChooserParams) {
        attaching?.onReceiveValue(null)
        attaching = chosen
        val types = wanted.acceptTypes.flatMap { it.split(",") }.map { it.trim() }.filter { it.isNotEmpty() }
            .mapNotNull { if (it.startsWith(".")) MimeTypeMap.getSingleton().getMimeTypeFromExtension(it.drop(1).lowercase()) else it }.distinct()
        // A bank's file often has a type of its own making, so those are looked for among all files
        val all = types.isEmpty() || wanted.acceptTypes.any { it.contains("ofx") || it.contains("csv") }
        val open = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, wanted.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE)
        if (!all) open.putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray())
        try {
            @Suppress("DEPRECATION")
            startActivityForResult(open, ATTACH)
        } catch (_: ActivityNotFoundException) {
            attaching = null
            chosen.onReceiveValue(null)
        }
    }

    @Deprecated("The newer way needs a library")
    override fun onActivityResult(request: Int, result: Int, data: Intent?) {
        when (request) {
            UNLOCK -> unlocking?.invoke(result == RESULT_OK).also { unlocking = null }
            PICK -> picking?.invoke(data?.data.takeIf { result == RESULT_OK && isFromOutside(it) }).also { picking = null }
            ATTACH -> {
                val several = data?.clipData?.let { clip -> (0 until clip.itemCount).map { clip.getItemAt(it).uri } }
                attaching?.onReceiveValue(if (result == RESULT_OK) (several ?: listOfNotNull(data?.data)).filter(::isFromOutside).toTypedArray() else null)
                attaching = null
            }
            else -> saver.chosen(request, result, data)
        }
    }

    // ------------------------------------------------------------ the back button

    /** The pages went somewhere: is there something to go back to now? */
    fun moved() {
        val now = layers > 0 || view?.canGoBack() == true && view?.url != Pages.START && !isStart(-1)
        if (Build.VERSION.SDK_INT >= 33 && now != inside) {
            val callback = goBack!!
            if (now) onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback)
            else onBackInvokedDispatcher.unregisterOnBackInvokedCallback(callback)
        }
        inside = now
    }

    /** Back closes what is open on top of the page first. */
    fun layers(count: Int) = runOnUiThread {
        layers = count
        moved()
    }

    private fun isStart(step: Int): Boolean {
        val history = view?.copyBackForwardList() ?: return true
        return history.currentIndex + step < 0 || history.getItemAtIndex(history.currentIndex + step)?.url == Pages.START
    }

    private fun back() {
        if (layers > 0) run("zeroklipPhone.close()") else view?.goBack()
    }

    @SuppressLint("GestureBackNavigation")      // newer ones use the callback
    @Deprecated("Only used before Android 13")
    override fun onBackPressed() {
        @Suppress("DEPRECATION")
        if (inside) back() else super.onBackPressed()
    }

    override fun onSaveInstanceState(state: Bundle) {
        super.onSaveInstanceState(state)
        state.putString("page", view?.url ?: last)
    }

    override fun onDestroy() {
        shut()
        super.onDestroy()
    }

    private companion object {
        const val PICK = 1
        const val ATTACH = 2
        const val UNLOCK = 3
        const val OLDEST = 74       // of Chromium, in which the pages were tested
        val NAME = Regex("filename=\"?([^\";]+)\"?", RegexOption.IGNORE_CASE)
    }
}
