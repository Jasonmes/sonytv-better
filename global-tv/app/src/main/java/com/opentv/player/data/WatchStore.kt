package com.opentv.player.data

import android.content.Context
import org.json.JSONArray

class WatchStore(ctx: Context) {
    private val app = ctx.applicationContext
    private val prefs = ctx.getSharedPreferences("global", 0)
    fun favorites(): Set<String> = prefs.getStringSet("favorites", emptySet())!!.toSet()
    fun toggle(c: Channel): Boolean {
        val set = favorites().toMutableSet(); val added = if (set.remove(c.key)) false else { set.add(c.key); true }
        prefs.edit().putStringSet("favorites", set).apply(); return added
    }
    fun recent(): List<String> = runCatching { val a = JSONArray(prefs.getString("recent", "[]")); (0 until a.length()).map { a.getString(it) } }.getOrDefault(emptyList())
    fun watched(c: Channel) {
        prefs.edit().putString("last", c.key).putString("recent", JSONArray((listOf(c.key) + recent().filter { it != c.key }).take(50)).toString()).apply()
    }
    fun hasPlayed(c: Channel): Boolean = prefs.contains("source:${c.key.hashCode()}") && !hidden(c)
    fun last(): String? = prefs.getString("last", null)
    fun hidden(c: Channel): Boolean = prefs.getLong("failed:${c.key.hashCode()}", 0) > 0
    fun recheckDue(c: Channel): Boolean = prefs.getLong("failed:${c.key.hashCode()}", 0).let { it > 0 && it <= System.currentTimeMillis() }
    fun allowRetry(c: Channel) { prefs.edit().remove("failed:${c.key.hashCode()}").apply() }
    fun failed(c: Channel) { ChannelHealth.failed(app, c); prefs.edit().putLong("failed:${c.key.hashCode()}", System.currentTimeMillis() + 15 * 60_000).apply() }
    fun verifiedSource(c: Channel, source: StreamSource) {
        prefs.edit().remove("failed:${c.key.hashCode()}").putInt("source:${c.key.hashCode()}", source.url.hashCode()).apply()
    }
    fun success(c: Channel, source: StreamSource) { verifiedSource(c, source); watched(c) }
    fun ordered(c: Channel): List<StreamSource> {
        val preferred = prefs.getInt("source:${c.key.hashCode()}", 0)
        return c.variants.sortedWith(compareBy<StreamSource> { if (it.url.hashCode() == preferred) 0 else 1 }
            .thenBy { if (it.origin.endsWith("official")) 0 else 1 }.thenBy { if (it.height > 1080) 1 else 0 }.thenByDescending { it.height }).take(4)
    }
}
