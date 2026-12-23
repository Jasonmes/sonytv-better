package com.opentv.player.data

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.SystemClock
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.TransferListener
import java.io.IOException

/** Shell-authorized fault injection only; normal playback never sets blockedUntil. */
@androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
object NetworkGate {
    @Volatile var blockedUntil = 0L
    fun factory(base: DataSource.Factory): DataSource.Factory = DataSource.Factory {
        val delegate = base.createDataSource()
        object : DataSource {
            private fun check() { if (SystemClock.elapsedRealtime() < blockedUntil) throw IOException("Controlled network interruption") }
            override fun addTransferListener(listener: TransferListener) = delegate.addTransferListener(listener)
            override fun open(spec: DataSpec): Long { check(); return delegate.open(spec) }
            override fun read(buffer: ByteArray, offset: Int, length: Int): Int { check(); return delegate.read(buffer, offset, length) }
            override fun getUri(): Uri? = delegate.uri
            override fun getResponseHeaders(): Map<String, List<String>> = delegate.responseHeaders
            override fun close() = delegate.close()
        }
    }
}
class NetworkTestReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val seconds = intent.getIntExtra("seconds", 0).coerceIn(0, 45)
        NetworkGate.blockedUntil = SystemClock.elapsedRealtime() + seconds * 1000L
        PlaybackEvidence.event(context, "controlled_network_interruption", mapOf("durationSeconds" to seconds))
    }
}
