package io.github.uzairjones.zeroklip

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.widget.Toast
import java.io.File
import java.io.IOException

/** Puts a file in the place that the user chooses. With [says], it tells when that worked; the pages say so themselves. */
class Saver(private val from: Activity, private val says: Boolean) {
    private var file: File? = null
    private var then: (Boolean) -> Unit = {}

    fun save(file: File, name: String, type: String, then: (Boolean) -> Unit) {
        this.file = file
        this.then = then
        try {
            @Suppress("DEPRECATION")
            from.startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(type).putExtra(Intent.EXTRA_TITLE, name), REQUEST)
        } catch (_: ActivityNotFoundException) {
            end(false, R.string.no_files_app)
        }
    }

    fun chosen(request: Int, result: Int, data: Intent?) {
        if (request != REQUEST) return
        val place = data?.data
        val what = file
        if (result != Activity.RESULT_OK || place == null) return end(false, 0)
        if (what == null) return end(false, R.string.not_saved)        // Android ended the app while the window was open
        Thread {
            val done = try {
                from.contentResolver.openOutputStream(place, "wt")!!.use { out -> what.inputStream().use { it.copyTo(out) } }
                true
            } catch (_: IOException) {
                false
            } catch (_: SecurityException) {
                false
            }
            from.runOnUiThread { end(done, if (!done) R.string.not_saved else if (says) R.string.saved else 0) }
        }.start()
    }

    private fun end(done: Boolean, say: Int) {
        if (say != 0) Toast.makeText(from, say, Toast.LENGTH_LONG).show()
        then(done)
        file = null
        then = {}
    }

    private companion object {
        const val REQUEST = 11
    }
}
