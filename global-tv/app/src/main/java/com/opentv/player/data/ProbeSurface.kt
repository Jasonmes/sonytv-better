package com.opentv.player.data

import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.view.Surface
import androidx.annotation.OptIn
import androidx.media3.common.util.EGLSurfaceTexture
import androidx.media3.common.util.UnstableApi

/** A real offscreen output, continuously drained by Media3's EGL helper. No window or overlay. */
@OptIn(UnstableApi::class)
class ProbeSurface(private val ready: (Surface?) -> Unit) {
    private val thread = HandlerThread("channel-probe-surface").apply { start() }
    private val handler = Handler(thread.looper)
    private var egl: EGLSurfaceTexture? = null
    private var surface: Surface? = null
    @Volatile private var closed = false
    init {
        handler.post {
            val result = runCatching {
                egl = EGLSurfaceTexture(handler).also { it.init(EGLSurfaceTexture.SECURE_MODE_NONE) }
                Surface(egl!!.surfaceTexture).also { surface = it }
            }.getOrNull()
            Handler(Looper.getMainLooper()).post { if (!closed) ready(result) }
        }
    }
    fun release() {
        if (closed) return
        closed = true
        handler.post { surface?.release(); egl?.release(); thread.quitSafely() }
    }
}
