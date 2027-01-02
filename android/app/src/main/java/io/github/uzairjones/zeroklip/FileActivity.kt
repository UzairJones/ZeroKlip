package io.github.uzairjones.zeroklip

import android.app.Activity
import android.content.ClipData
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.text.TextUtils
import android.text.format.Formatter
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import java.io.File

/** Shows a document, such as an invoice, and lets the user share or save it. */
class FileActivity : Activity() {
    private lateinit var file: File
    private var paper: PaperView? = null
    private val saver = Saver(this, true)

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        file = File(intent.getStringExtra(FILE).orEmpty())
        if (!file.isFile) return finish()       // it was deleted when the app started again
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(getColor(R.color.night))
            addView(bar())
            addView(content(), LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(buttons())
            keepClearOfBars(this)
        })
    }

    private fun size(dp: Int) = (dp * resources.displayMetrics.density).toInt()

    private fun bar() = LinearLayout(this).apply {
        gravity = Gravity.CENTER_VERTICAL
        addView(TextView(context).apply {
            text = "‹"
            textSize = 30f
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            contentDescription = getString(R.string.back)
            isFocusable = true
            setOnClickListener { finish() }
        }, LinearLayout.LayoutParams(size(56), size(52)))
        addView(TextView(context).apply {
            text = file.name
            textSize = 16f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.WHITE)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.MIDDLE
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginEnd = size(16) })
    }

    private fun content(): View {
        val type = SharedFiles.typeOf(file.name)
        try {
            if (type == "application/pdf") return PaperView(this, file).also {
                paper = it
                it.contentDescription = resources.getQuantityString(R.plurals.pages, it.count, file.name, it.count)
            }
            if (type.startsWith("image/")) picture()?.let { return it }
        } catch (_: Exception) {
            // It can't be shown, but it can still be saved
        }
        return FrameLayout(this).apply {
            addView(TextView(context).apply {
                text = getString(R.string.no_preview, file.name, Formatter.formatShortFileSize(context, file.length()))
                textSize = 16f
                gravity = Gravity.CENTER
                setTextColor(Color.WHITE)
                setPadding(size(32), 0, size(32), 0)
            }, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.CENTER))
        }
    }

    private fun picture(): View? {
        val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.path, options)
        var smaller = 1
        while (maxOf(options.outWidth, options.outHeight) / smaller > 2400) smaller *= 2
        val bitmap = BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = smaller }) ?: return null
        return ImageView(this).apply {
            setImageBitmap(bitmap)
            contentDescription = file.name
        }
    }

    private fun buttons() = LinearLayout(this).apply {
        setPadding(size(12), size(10), size(12), size(10))
        for ((label, filled, action) in listOf(Triple(R.string.share, true, ::share), Triple(R.string.save, false, ::save))) {
            addView(TextView(context).apply {
                setText(label)
                textSize = 16f
                typeface = Typeface.DEFAULT_BOLD
                gravity = Gravity.CENTER
                minHeight = size(48)
                setTextColor(getColor(if (filled) R.color.night else R.color.bright))
                background = GradientDrawable().apply {
                    cornerRadius = size(24).toFloat()
                    if (filled) setColor(getColor(R.color.bright)) else setStroke(size(2), getColor(R.color.bright))
                }
                isFocusable = true
                setOnClickListener { action() }
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = size(6); marginEnd = size(6) })
        }
    }

    private fun share() {
        val address = SharedFiles.address(this, file)
        val send = Intent(Intent.ACTION_SEND).setType(SharedFiles.typeOf(file.name)).putExtra(Intent.EXTRA_STREAM, address).putExtra(Intent.EXTRA_SUBJECT, file.nameWithoutExtension)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        send.clipData = ClipData.newRawUri(file.name, address)
        startActivity(Intent.createChooser(send, file.name))
    }

    private fun save() = saver.save(file, file.name, SharedFiles.typeOf(file.name)) { }

    @Deprecated("The newer way needs a library")
    override fun onActivityResult(request: Int, result: Int, data: Intent?) = saver.chosen(request, result, data)

    override fun onDestroy() {
        paper?.close()
        super.onDestroy()
    }

    companion object {
        const val FILE = "file"
    }
}
