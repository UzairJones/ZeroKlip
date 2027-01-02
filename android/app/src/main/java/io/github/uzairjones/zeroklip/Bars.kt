package io.github.uzairjones.zeroklip

import android.app.Activity
import android.os.Build
import android.view.View
import android.view.WindowInsets

/** Android 15 and newer draw apps under the bars at the top and bottom. This keeps what is in a window clear of them, and of the keyboard. */
fun Activity.keepClearOfBars(view: View) {
    if (Build.VERSION.SDK_INT < 30) return          // there, Android does it by itself
    @Suppress("DEPRECATION")       // from Android 15 on, it is always so
    window.setDecorFitsSystemWindows(false)
    view.setOnApplyWindowInsetsListener { it, insets ->
        val room = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
        it.setPadding(room.left, room.top, room.right, room.bottom)
        WindowInsets.CONSUMED
    }
}
