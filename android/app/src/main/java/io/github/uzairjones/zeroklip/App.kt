package io.github.uzairjones.zeroklip

import android.app.Application
import android.util.Log
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.Future

/** Has the engine: the same Python program as on a computer, inside this app and without a network port. */
class App : Application() {
    /** Ready when the books are open, or when it is known that there are none yet. That takes a few seconds. */
    lateinit var engine: Future<PyObject>
        private set

    override fun onCreate() {
        super.onCreate()
        engine = Executors.newSingleThreadExecutor { Thread(it, "engine") }.submit(Callable {
            SharedFiles.clear(this)
            if (!Python.isStarted()) Python.start(AndroidPlatform(this))
            Python.getInstance().getModule("main").also { it.callAttr("start", File(filesDir, "zeroklip").path) }
        })
    }

    /** Asks the engine something by name, and gets the answer as JSON. Never on the main thread. */
    fun ask(name: String, vararg given: Any?): String = try {
        engine.get().callAttr("call", name, JSONArray(given.toList()).toString()).toString()
    } catch (e: Exception) {
        Log.e(TAG, "$name failed", e)
        throw e
    }

    /** One request of the pages, as a browser would send it to a server. */
    fun request(method: String, address: String, headers: Map<String, String>, body: ByteArray?): Answer {
        val (status, names, data) = engine.get().callAttr("answer", method, address, JSONObject(headers).toString(), body).asList()
        val lines = JSONArray(names.toString())
        return Answer(status.toInt(), (0 until lines.length()).associate { lines.getJSONArray(it).let { line -> line.getString(0) to line.getString(1) } }, data.toJava(ByteArray::class.java))
    }

    class Answer(val status: Int, val headers: Map<String, String>, val data: ByteArray)

    companion object {
        const val TAG = "ZeroKlip"
    }
}
