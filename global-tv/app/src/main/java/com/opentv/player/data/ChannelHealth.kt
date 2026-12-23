package com.opentv.player.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.os.Handler
import android.os.Looper
import java.security.MessageDigest
import java.util.concurrent.Executors

/** Bounded per-channel SQLite rows; scan results do not change favorites, last channel or recents. */
object ChannelHealth {
    private val main = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor()
    private val records = HashMap<String, HealthRecord>()
    private val fingerprints = HashMap<String, Pair<Channel, String>>()
    private val callbacks = mutableListOf<() -> Unit>()
    private val listeners = linkedSetOf<() -> Unit>()
    private var db: Db? = null
    private var loading = false
    var ready = false; private set
    private var changes = 0
    private var nextExpiry = Long.MAX_VALUE
    var liveCheckStartedAt = 0L; private set
    val revision: Int get() {
        val now = System.currentTimeMillis()
        if (now >= nextExpiry) {
            nextExpiry = records.values.asSequence()
                .filter { it.passed && it.checkedAt >= liveCheckStartedAt }
                .map { it.checkedAt + HealthPolicy.CONFIRMATION_MS }
                .filter { it > now }.minOrNull() ?: Long.MAX_VALUE
            changes++
        }
        return changes
    }

    fun startLiveCheck() {
        liveCheckStartedAt = System.currentTimeMillis() + 1
        nextExpiry = Long.MAX_VALUE
        changes++
        listeners.toList().forEach { it() }
    }

    fun endLiveCheck() {
        liveCheckStartedAt = 0
        nextExpiry = Long.MAX_VALUE
        changes++
    }
    private class Db(ctx: Context) : SQLiteOpenHelper(ctx, "channel-health.db", null, 1) {
        override fun onCreate(db: SQLiteDatabase) { db.execSQL("CREATE TABLE health (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, passed INTEGER, checked INTEGER, retry INTEGER, successes INTEGER, failures INTEGER, latency INTEGER)") }
        override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) = Unit
    }
    fun load(ctx: Context, done: () -> Unit) {
        if (ready) { done(); return }
        callbacks.add(done)
        if (loading) return
        loading = true; db = Db(ctx.applicationContext)
        io.execute {
            val loaded = mutableMapOf<String, HealthRecord>()
            runCatching { db!!.readableDatabase.rawQuery("SELECT * FROM health", null).use { c ->
                while (c.moveToNext()) loaded[c.getString(0)] = HealthRecord(c.getString(1), c.getInt(2) == 1, c.getLong(3), c.getLong(4), c.getInt(5), c.getInt(6), c.getLong(7))
            } }
            main.post { loaded.forEach { (k, v) -> records.putIfAbsent(k, v) }; ready = true; loading = false
                val waiting = callbacks.toList(); callbacks.clear(); waiting.forEach { it() } }
        }
    }
    fun fingerprint(c: Channel): String {
        fingerprints[c.key]?.let { if (it.first === c) return it.second }
        val value = c.variants.joinToString("\n") { it.url + "\n" + it.headers.toSortedMap().toString() }
        val hex = "0123456789abcdef"
        val digest = buildString { MessageDigest.getInstance("SHA-256").digest(value.toByteArray()).forEach { b ->
            val v = b.toInt() and 255; append(hex[v ushr 4]); append(hex[v and 15])
        } }
        fingerprints[c.key] = c to digest
        return digest
    }
    fun get(c: Channel): HealthRecord? = records[c.key]
    fun visible(c: Channel): Boolean = HealthPolicy.visible(get(c), fingerprint(c))
    fun confirmed(c: Channel, now: Long = System.currentTimeMillis()): Boolean =
        HealthPolicy.confirmed(get(c), fingerprint(c), liveCheckStartedAt, now)
    fun availabilityLabel(c: Channel): String = when {
        confirmed(c) -> "现在可看"
        visible(c) -> "待复查"
        get(c)?.fingerprint == fingerprint(c) -> "暂不可播"
        else -> "待检测"
    }
    fun due(c: Channel, saved: Boolean = false): Boolean =
        HealthPolicy.dueForLiveCheck(get(c), fingerprint(c), liveCheckStartedAt, System.currentTimeMillis(), saved)
    fun sorted(channels: List<Channel>): List<Channel> = channels.filter { visible(it) }.sortedBy { HealthPolicy.rank(get(it)!!) }
    fun passed(ctx: Context, c: Channel, latencyMs: Long) { load(ctx) { save(c, HealthPolicy.passed(get(c), fingerprint(c), System.currentTimeMillis(), latencyMs)) } }
    fun failed(ctx: Context, c: Channel) { load(ctx) { save(c, HealthPolicy.failed(get(c), fingerprint(c), System.currentTimeMillis())) } }
    private fun save(c: Channel, r: HealthRecord) {
        records[c.key] = r; changes++
        if (liveCheckStartedAt > 0 && r.passed && r.checkedAt >= liveCheckStartedAt) {
            nextExpiry = minOf(nextExpiry, r.checkedAt + HealthPolicy.CONFIRMATION_MS)
        }
        io.execute { runCatching { db!!.writableDatabase.insertWithOnConflict("health", null, ContentValues().apply {
            put("id", c.key); put("fingerprint", r.fingerprint); put("passed", if (r.passed) 1 else 0); put("checked", r.checkedAt)
            put("retry", r.retryAt); put("successes", r.successes); put("failures", r.failures); put("latency", r.latencyMs)
        }, SQLiteDatabase.CONFLICT_REPLACE) } }
        listeners.toList().forEach { it() }
    }
    fun addListener(listener: () -> Unit) { listeners.add(listener) }
    fun removeListener(listener: () -> Unit) { listeners.remove(listener) }
    fun summary(channels: List<Channel>): String {
        val now = System.currentTimeMillis()
        val good = channels.count { confirmed(it, now) }
        val pending = channels.count { visible(it) } - good
        return "现在可看 $good 台 · 待复查 $pending 台 · ${ChannelVerifier.status}"
    }
}
