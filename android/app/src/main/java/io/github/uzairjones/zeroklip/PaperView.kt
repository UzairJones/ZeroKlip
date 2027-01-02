package io.github.uzairjones.zeroklip

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.pdf.PdfRenderer
import android.os.Handler
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import android.widget.OverScroller
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import kotlin.math.max
import kotlin.math.min

/** The pages of a PDF below each other. Two fingers, or a double tap, make them larger. */
@SuppressLint("ViewConstructor")       // it is never used from a layout file
class PaperView(context: Context, file: File) : View(context) {
    /** A page, in points, and where it is when the paper is as wide as the screen. */
    private class Page(val width: Int, val height: Int) {
        val place = RectF()
        var picture: Bitmap? = null
        var asked = false
    }

    private val renderer = PdfRenderer(ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY))
    private val pages = (0 until renderer.pageCount).map { number -> renderer.openPage(number).use { Page(it.width, it.height) } }
    private val worker = Executors.newSingleThreadExecutor { Thread(it, "paper") }      // a PdfRenderer can only do one thing at a time
    private val main = Handler(Looper.getMainLooper())
    private val smooth = Paint(Paint.FILTER_BITMAP_FLAG)
    private val white = Paint().apply { color = Color.WHITE }
    private val space = 8 * resources.displayMetrics.density

    private var zoom = 1f
    private var left = 0f
    private var top = 0f
    private var total = 0f

    private var sharp: Bitmap? = null       // what is on the screen, drawn at exactly this size once everything stands still
    private val sharpen = Runnable { drawSharp() }

    val count get() = pages.size

    private val scroller = OverScroller(context)
    private val larger = ScaleGestureDetector(context, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScale(detector: ScaleGestureDetector): Boolean {
            zoomTo(zoom * detector.scaleFactor, detector.focusX, detector.focusY)
            return true
        }
    })
    private val moves = GestureDetector(context, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent) = true.also { scroller.forceFinished(true) }

        override fun onScroll(first: MotionEvent?, now: MotionEvent, x: Float, y: Float) = true.also { moveTo(left + x, top + y) }

        override fun onFling(first: MotionEvent?, now: MotionEvent, x: Float, y: Float): Boolean {
            scroller.fling(left.toInt(), top.toInt(), -x.toInt(), -y.toInt(), 0, farthestLeft().toInt(), 0, farthestTop().toInt())
            postInvalidateOnAnimation()
            return true
        }

        override fun onDoubleTap(e: MotionEvent) = true.also { zoomTo(if (zoom > 1.2f) 1f else 2.5f, e.x, e.y) }
    })

    override fun onSizeChanged(width: Int, height: Int, oldWidth: Int, oldHeight: Int) {
        var y = space
        for (page in pages) {
            val wide = width - 2 * space
            page.place.set(space, y, space + wide, y + wide * page.height / page.width)
            page.picture = null
            page.asked = false
            y = page.place.bottom + space
        }
        total = y
        moveTo(left, if (oldWidth > 0) top * width / oldWidth else 0f)
    }

    private fun farthestLeft() = max(0f, width * zoom - width)

    private fun farthestTop() = max(0f, total * zoom - height)

    private fun moveTo(x: Float, y: Float) {
        left = x.coerceIn(0f, farthestLeft())
        top = y.coerceIn(0f, farthestTop())
        sharp = null
        main.removeCallbacks(sharpen)
        main.postDelayed(sharpen, 120)
        invalidate()
    }

    private fun zoomTo(wanted: Float, x: Float, y: Float) {
        val now = wanted.coerceIn(1f, 6f)
        val changed = now / zoom
        zoom = now
        moveTo((left + x) * changed - x, (top + y) * changed - y)
    }

    override fun computeScroll() {
        if (scroller.computeScrollOffset()) moveTo(scroller.currX.toFloat(), scroller.currY.toFloat())
    }

    @SuppressLint("ClickableViewAccessibility")     // there is nothing to click: it only moves
    override fun onTouchEvent(event: MotionEvent): Boolean {
        larger.onTouchEvent(event)
        if (!larger.isInProgress) moves.onTouchEvent(event)
        return true
    }

    private fun onScreen(page: Page) = RectF(page.place.left * zoom - left, page.place.top * zoom - top, page.place.right * zoom - left, page.place.bottom * zoom - top)

    override fun onDraw(canvas: Canvas) {
        sharp?.let { return canvas.drawBitmap(it, 0f, 0f, null) }
        for (page in pages) {
            val place = onScreen(page)
            if (place.bottom < -height || place.top > 2 * height) {
                page.picture = null
                page.asked = false
                continue
            }
            canvas.drawRect(place, white)
            val picture = page.picture
            if (picture != null) canvas.drawBitmap(picture, null, place, smooth) else ask(page)
        }
    }

    /** A picture of a whole page, as wide as the screen. It is shown while the paper moves. */
    private fun ask(page: Page) {
        if (page.asked) return
        page.asked = true
        val width = page.place.width().toInt()
        val height = page.place.height().toInt()
        if (width <= 0 || height <= 0) return
        draw { renderer ->
            val made = Bitmap.createBitmap(width, min(height, 4 * width), Bitmap.Config.ARGB_8888).apply { eraseColor(Color.WHITE) }
            renderer.openPage(pages.indexOf(page)).use { it.render(made, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY) }
            main.post {
                if (page.asked) page.picture = made
                invalidate()
            }
        }
    }

    private fun drawSharp() {
        if (width <= 0 || height <= 0 || !scroller.isFinished || larger.isInProgress) return
        val seen = pages.withIndex().map { (number, page) -> Triple(number, page, onScreen(page)) }.filter { it.third.bottom > 0 && it.third.top < height }
        val (x, y, size) = Triple(left, top, zoom)
        val screen = Rect(0, 0, width, height)
        draw { renderer ->
            val made = Bitmap.createBitmap(screen.width(), screen.height(), Bitmap.Config.ARGB_8888)
            val canvas = Canvas(made)
            for ((number, page, place) in seen) {
                canvas.drawRect(place, white)
                val clip = Rect().also { place.roundOut(it) }
                if (!clip.intersect(screen)) continue
                val scale = place.width() / page.width
                renderer.openPage(number).use {
                    it.render(made, clip, Matrix().apply { setScale(scale, scale); postTranslate(place.left, place.top) }, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                }
            }
            main.post {
                if (x == left && y == top && size == zoom && screen.width() == width) {
                    sharp = made
                    invalidate()
                }
            }
        }
    }

    private fun draw(work: (PdfRenderer) -> Unit) {
        try {
            worker.execute { work(renderer) }
        } catch (_: RejectedExecutionException) {
            // It was closed in the meantime
        }
    }

    fun close() {
        main.removeCallbacks(sharpen)
        worker.execute { renderer.close() }
        worker.shutdown()
    }
}
