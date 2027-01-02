package io.github.uzairjones.zeroklip

import android.graphics.Bitmap
import android.net.Uri
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream

/**
 * Answers everything the web view asks for: the pages from the app itself, and /api/ from the engine. The web view never gets to the
 * network, and never shows anybody else's page.
 */
class Pages(private val screen: MainActivity, private val bodies: Bodies) : WebViewClient() {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        val url = request.url
        if (!isOwn(url)) return answer(404)
        val path = url.encodedPath.orEmpty()
        if (path.startsWith("/api/")) return ask(request, path)
        val name = path.removePrefix("/")
        val type = TYPES[name.substringAfterLast('.', "")]
        // An address without a name, such as /sales/invoices, belongs to the pages themselves
        return if (request.method != "GET") answer(405) else if (type == null) page("index.html", "text/html") else if (NAME.matches(name)) page(name, type) else answer(404)
    }

    private fun ask(request: WebResourceRequest, path: String): WebResourceResponse {
        val address = path + (request.url.encodedQuery?.let { "?$it" } ?: "")
        val body = request.requestHeaders.entries.firstOrNull { it.key.equals(Bodies.HEADER, true) }?.let { bodies.take(it.value) }
        return try {
            val found = screen.app.request(request.method, address, request.requestHeaders, body)
            val type = found.headers["content-type"].orEmpty()
            answer(found.status, type.substringBefore(';').ifEmpty { "text/plain" }, ByteArrayInputStream(found.data), found.headers)
        } catch (_: Exception) {
            answer(503)
        }
    }

    private fun page(name: String, type: String) = try {
        answer(200, type, screen.assets.open("web/$name"), HEADERS)
    } catch (_: IOException) {
        answer(404)
    }

    private fun answer(status: Int, type: String = "text/plain", data: InputStream = ByteArrayInputStream(ByteArray(0)), headers: Map<String, String> = HEADERS) =
        WebResourceResponse(type, if (type.startsWith("text/") || type == "application/json") "utf-8" else null, status, if (status < 400) "OK" else "Error", headers, data)

    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
        val url = request.url
        if (isOwn(url) && url.encodedPath.orEmpty().startsWith("/api/v1/")) screen.fetch(url.encodedPath + (url.encodedQuery?.let { "?$it" } ?: ""))
        else if (isOwn(url)) return false
        else if (request.hasGesture()) screen.openOutside(url)
        return true
    }

    override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) = screen.moved()

    /** A page that is loaded anew has nothing open on top of it. */
    override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) = screen.layers(0)

    override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
        screen.reopen()
        return true
    }

    companion object {
        private const val HOST = "zeroklip.invalid"         // a name that can't exist on the internet
        const val HOME = "https://$HOST/"
        const val START = "https://$HOST/start.html"

        /** The same rules as the engine gives with its answers (backend/zeroklip/api/middleware.py). */
        private val HEADERS = mapOf(
            "Content-Security-Policy" to "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; font-src 'self'; " +
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'",
            "X-Content-Type-Options" to "nosniff", "Referrer-Policy" to "no-referrer", "Cache-Control" to "no-store",
        )
        private val NAME = Regex("(assets/)?[\\w-][\\w.-]*")
        private val TYPES = mapOf("html" to "text/html", "css" to "text/css", "js" to "text/javascript", "svg" to "image/svg+xml", "woff2" to "font/woff2", "woff" to "font/woff")

        fun isOwn(url: Uri) = url.scheme == "https" && url.host == HOST && url.port == -1
    }
}
