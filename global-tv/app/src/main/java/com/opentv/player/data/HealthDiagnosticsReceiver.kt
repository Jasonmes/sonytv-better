package com.opentv.player.data

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import java.io.File

/** DUMP-only diagnostics. Optional bounded benchmark accepts existing catalog IDs only. */
class HealthDiagnosticsReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val pending = goAsync()
        ChannelHealth.load(context) { GlobalCatalog.load(context) {
            if (intent.getBooleanExtra("benchmark_stop", false)) ChannelVerifier.endBenchmark()
            intent.getStringExtra("benchmark_ids")?.let { ChannelVerifier.benchmark(context, it.split(",")) }
            File(context.getExternalFilesDir(null), "channel-health.json").writeText(ChannelVerifier.snapshot().put("recent", org.json.JSONArray(WatchStore(context).recent())).put("favorites", org.json.JSONArray(WatchStore(context).favorites().toList())).toString())
            pending.finish()
        } }
    }
}
