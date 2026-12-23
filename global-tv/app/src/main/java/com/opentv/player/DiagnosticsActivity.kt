package com.opentv.player

import android.app.Activity
import android.os.Bundle
import com.opentv.player.data.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** Shell-only entry (android.permission.DUMP); accepts catalog IDs, never arbitrary stream URLs. */
class DiagnosticsActivity : Activity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        GlobalCatalog.load(this) {
            val channels = GlobalCatalog.channels
            val summary = JSONObject().put("channels", channels.size)
                .put("countries", channels.map { it.country }.filter { it.isNotBlank() }.distinct().size)
                .put("languages", channels.flatMap { it.languages }.distinct().size)
                .put("multiSource", channels.count { it.variants.size > 1 })
                .put("favorites", JSONArray(WatchStore(this).favorites().toList()))
                .put("recent", JSONArray(WatchStore(this).recent()))
                .put("status", GlobalCatalog.status)
            File(getExternalFilesDir(null), "catalog-info.json").writeText(summary.toString())
            val id = intent.getStringExtra("channel_id")
            val c = channels.firstOrNull { it.key == id }
            if (c != null) {
                PlaybackSession.select(GlobalCatalog.featuredIds.mapNotNull { key -> channels.firstOrNull { it.key == key } })
                val playback = PlayerActivity.intent(this, c.url, c.name, c.group, c.playlist, c.tvgId)
                playback.putExtra("test_failover", intent.getBooleanExtra("test_failover", false))
                startActivity(playback)
            }
            finish()
        }
    }
}
