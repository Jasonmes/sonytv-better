package com.opentv.player.data

import android.content.Context
import android.os.SystemClock
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

/** Local, bounded playback evidence. Never writes stream URLs, headers or proxy information. */
object PlaybackEvidence {
    private val io = Executors.newSingleThreadExecutor()
    private var events = JSONArray()
    private var state = JSONObject()
    private var lastWrite = 0L
    fun reset(ctx: Context, c: Channel) {
        events = JSONArray(); state = JSONObject().put("channelId", c.key).put("name", c.name).put("country", c.country)
            .put("categories", JSONArray(c.categories)).put("startedElapsedMs", SystemClock.elapsedRealtime())
        event(ctx, "tune")
    }
    fun event(ctx: Context, type: String, fields: Map<String, Any> = emptyMap()) {
        val item = JSONObject().put("event", type).put("elapsedMs", SystemClock.elapsedRealtime())
        fields.forEach { (key, value) -> item.put(key, value); state.put(key, value) }
        if (events.length() >= 100) { val copy = JSONArray(); for (i in 1 until events.length()) copy.put(events.get(i)); events = copy }
        events.put(item); save(ctx)
    }
    fun sample(ctx: Context, fields: Map<String, Any>) {
        fields.forEach { (key, value) -> state.put(key, value) }
        if (SystemClock.elapsedRealtime() - lastWrite >= 5000) save(ctx)
    }
    private fun save(ctx: Context) {
        lastWrite = SystemClock.elapsedRealtime()
        val file = File(ctx.getExternalFilesDir(null), "playback-evidence.json")
        val snapshot = JSONObject(state.toString()).put("events", JSONArray(events.toString())).put("sampleElapsedMs", lastWrite).toString()
        io.execute { runCatching { val temp = File(file.parentFile, file.name + ".tmp"); temp.writeText(snapshot); temp.renameTo(file) } }
    }
}
