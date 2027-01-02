package io.github.uzairjones.zeroklip

import android.util.Base64
import android.webkit.JavascriptInterface
import java.util.concurrent.Executors

/** What the pages send along with a request. A web view tells about a request, but not what is in it, so phone.js gives that here first. */
class Bodies {
    private val waiting = LinkedHashMap<String, ByteArray>()

    @Synchronized
    fun put(id: String, data: ByteArray) {
        waiting[id] = data
        while (waiting.size > MOST) waiting.remove(waiting.keys.first())
    }

    @Synchronized
    fun take(id: String): ByteArray? = waiting.remove(id)

    companion object {
        const val HEADER = "X-Body"
        private const val MOST = 20
    }
}

/** What the pages can call. Only this app's own pages are ever shown in the web view that has it: see Pages. */
class Bridge(private val screen: MainActivity, private val bodies: Bodies) {
    private val workers = Executors.newFixedThreadPool(2)

    @JavascriptInterface
    fun body(id: String, text: String) = bodies.put(id, text.toByteArray())

    @JavascriptInterface
    fun file(id: String, data: String) = bodies.put(id, Base64.decode(data, Base64.DEFAULT))

    /** One question, answered later by its number. */
    @JavascriptInterface
    fun ask(number: Int, name: String, given: String) {
        workers.execute {
            val answer = try {
                screen.answer(name, given)
            } catch (_: Exception) {
                null
            }
            if (answer == null) screen.run("phoneAnswer($number, null, true)") else screen.run("phoneAnswer($number, ${inScript(answer)})")
        }
    }

    @JavascriptInterface
    fun dark(): Boolean = screen.isDark()

    /** How many menus and dialogs are open on top of the page. */
    @JavascriptInterface
    fun layers(count: Int) = screen.layers(count)

    fun close() = workers.shutdownNow()

    /** JSON is almost JavaScript: these two end a line there. */
    private fun inScript(json: String) = json.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
}
