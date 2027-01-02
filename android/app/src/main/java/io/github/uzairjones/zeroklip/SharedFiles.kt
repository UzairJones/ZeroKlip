package io.github.uzairjones.zeroklip

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import android.webkit.MimeTypeMap
import java.io.File
import java.io.FileNotFoundException
import java.util.UUID

/**
 * The documents that the user looks at, shares or saves. Each one is a copy in a folder of its own with a name nobody can guess. No other
 * app can ask for one, except the app that the user shares it with, and that one only gets this document.
 */
class SharedFiles : ContentProvider() {
    override fun onCreate() = true

    private fun file(uri: Uri): File {
        val folder = folder(context!!).canonicalFile
        val file = File(folder, uri.pathSegments.joinToString("/")).canonicalFile
        if (uri.pathSegments.size != 2 || file.parentFile?.parentFile != folder || !file.isFile) throw FileNotFoundException("no such document")
        return file
    }

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        if (mode != "r") throw SecurityException("read only")
        return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun getType(uri: Uri): String = typeOf(uri.lastPathSegment.orEmpty())

    override fun query(uri: Uri, columns: Array<String>?, where: String?, values: Array<String>?, order: String?): Cursor {
        val file = file(uri)
        val asked = (columns ?: arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)).filter { it == OpenableColumns.DISPLAY_NAME || it == OpenableColumns.SIZE }
        return MatrixCursor(asked.toTypedArray(), 1).apply { addRow(asked.map { if (it == OpenableColumns.SIZE) file.length() else file.name }) }
    }

    override fun insert(uri: Uri, values: ContentValues?) = throw UnsupportedOperationException()

    override fun update(uri: Uri, values: ContentValues?, where: String?, given: Array<String>?) = throw UnsupportedOperationException()

    override fun delete(uri: Uri, where: String?, given: Array<String>?) = throw UnsupportedOperationException()

    companion object {
        private fun folder(context: Context) = File(context.cacheDir, "documents")

        /** An empty file with this name, in a folder of its own. */
        fun make(context: Context, name: String): File {
            val folder = File(folder(context), UUID.randomUUID().toString()).apply { mkdirs() }
            return File(folder, name.replace(Regex("[^\\w .()-]"), "_").trim(' ', '.').takeLast(100).ifEmpty { "document" })
        }

        fun address(context: Context, file: File): Uri =
            Uri.Builder().scheme("content").authority("${context.packageName}.documents").appendPath(file.parentFile!!.name).appendPath(file.name).build()

        fun clear(context: Context) = folder(context).deleteRecursively()

        fun typeOf(name: String): String = MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substringAfterLast('.', "").lowercase()) ?: "application/octet-stream"
    }
}
