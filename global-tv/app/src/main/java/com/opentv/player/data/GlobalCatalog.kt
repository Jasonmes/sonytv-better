package com.opentv.player.data

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.AtomicFile
import android.util.JsonReader
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream

/** Global TV: single catalog worker, atomic offline cache, no server and no background service. */
object GlobalCatalog {
    const val PRIMARY = "https://iptv-org.github.io/iptv/index.m3u"
    const val BACKUP = "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8"
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    @Volatile var channels: List<Channel> = emptyList(); private set
    @Volatile var updating = false; private set
    @Volatile var status = "正在载入本地频道"; private set
    val featuredIds = listOf("DW.de@English", "NHKWorldJapan.jp@HD", "AlJazeera.qa@English", "France24.fr@Spanish", "CGTNDocumentary.cn@SD", "TraceAfrica.fr@SD")
    fun load(context: Context, done: () -> Unit) {
        val ctx = context.applicationContext
        if (channels.isNotEmpty()) { main.post(done); return }
        worker.execute {
            try { if (channels.isEmpty()) {
                val cache = File(ctx.filesDir, "global-catalog.json.gz")
                channels = runCatching { GZIPInputStream(AtomicFile(cache).openRead()).bufferedReader().use { CatalogLogic.decode(it.readText()) } }.getOrElse {
                    val text = ctx.assets.open("iptv-seed.bin").use { GZIPInputStream(it).bufferedReader().readText() }
                    val meta = ctx.assets.open("iptv-metadata.bin").use { GZIPInputStream(it).bufferedReader().readText() }
                    val metadata = decodeMetadata(meta)
                    CatalogLogic.merge((officialEntries() + M3uParser.parse(text, "IPTV-org")).mapNotNull { CatalogLogic.enrich(it, metadata) })
                }
                if (!cache.exists()) runCatching { writeCache(ctx, channels) }
                status = "本地目录就绪 · 在线更新每日一次"
            } } catch (_: Exception) { status = "本地目录读取失败，请更新应用后重试" }
            main.post(done)
        }
    }
    fun refresh(ctx: Context, force: Boolean = false, done: () -> Unit = {}) {
        val app = ctx.applicationContext
        val prefs = app.getSharedPreferences("global", 0)
        if (updating || (!force && System.currentTimeMillis() - prefs.getLong("updated", 0) < 86400000L)) return
        // Main-thread callers serialize this flag before submitting one task.
        updating = true
        status = "正在更新频道，仍可播放缓存频道"
        worker.execute {
            var freshPrimary = false; var freshBackup = false
            val rawPrimary = File(app.filesDir, "primary.m3u")
            val rawBackup = File(app.filesDir, "backup.m3u")
            try {
                val text = download(PRIMARY, 8 * 1024 * 1024)
                require(M3uParser.parse(text).size > 100)
                atomicText(rawPrimary, text); freshPrimary = true
            } catch (_: Exception) { /* Keep the last valid cache. */ }
            try {
                val text = download(BACKUP, 4 * 1024 * 1024)
                require(M3uParser.parse(text).size > 10)
                atomicText(rawBackup, text); freshBackup = true
            } catch (_: Exception) { }
            try {
                val primaryText = if (hasAtomic(rawPrimary)) readAtomic(rawPrimary) else app.assets.open("iptv-seed.bin").use { GZIPInputStream(it).bufferedReader().readText() }
                val parsed = M3uParser.parse(primaryText, "IPTV-org") + if (hasAtomic(rawBackup)) M3uParser.parse(readAtomic(rawBackup), "Free-TV") else emptyList()
                val metaFile = File(app.filesDir, "metadata.json")
                val oldMeta = if (hasAtomic(metaFile)) readAtomic(metaFile) else app.assets.open("iptv-metadata.bin").use { GZIPInputStream(it).bufferedReader().readText() }
                var metadata = decodeMetadata(oldMeta)
                if (freshPrimary) runCatching {
                    val ids = parsed.mapNotNull { it.tvgId }.toSet()
                    val newMeta = fetchMetadata(ids)
                    require(newMeta.size > 100)
                    metadata = newMeta
                    atomicText(metaFile, encodeMetadata(newMeta))
                }
                val result = CatalogLogic.merge((officialEntries() + parsed).mapNotNull { CatalogLogic.enrich(it, metadata) })
                require(result.isNotEmpty())
                writeCache(app, result)
                channels = result
                if (freshPrimary && freshBackup) prefs.edit().putLong("updated", System.currentTimeMillis()).apply()
                // A failed source gets a bounded retry window, not another fetch on every keypress.
                else prefs.edit().putLong("updated", System.currentTimeMillis() - 23 * 3600000L).apply()
                status = when {
                    freshPrimary && freshBackup -> "IPTV-org / Free-TV 已更新"
                    freshPrimary || freshBackup -> "部分来源更新成功 · 其余沿用缓存"
                    else -> "网络暂不可用 · 使用本地缓存"
                }
            } catch (_: Exception) { status = "更新失败 · 已保留原目录" }
            updating = false
            main.post(done)
        }
    }
    private fun writeCache(ctx: Context, result: List<Channel>) {
        val atomic = AtomicFile(File(ctx.filesDir, "global-catalog.json.gz"))
        val out = atomic.startWrite()
        try {
            val gz = GZIPOutputStream(out); gz.write(CatalogLogic.encode(result).toByteArray()); gz.finish()
            atomic.finishWrite(out)
        } catch (e: Exception) { atomic.failWrite(out); throw e }
    }
    private fun officialEntries(): List<Channel> = listOf(
        Channel("DW English", "https://dwamdstream102.akamaized.net/hls/live/2015525/dwstream102/index.m3u8", tvgId = "DW.de@English", country = "DE", languages = listOf("eng"), categories = listOf("news"), playlist = "DW official"),
        Channel("NHK WORLD JAPAN", "https://media-osa.hls.nhkworld.jp/hls/w/live/master.m3u8", tvgId = "NHKWorldJapan.jp@HD", country = "JP", languages = listOf("eng"), categories = listOf("news", "culture"), playlist = "NHK official")
    )
    private fun fetchMetadata(ids: Set<String>): Map<String, CatalogLogic.Meta> {
        val baseIds = ids.map { it.substringBefore('@') }.toSet()
        val bases = HashMap<String, CatalogLogic.Meta>()
        readObjects("https://iptv-org.github.io/api/channels.json") { item ->
            val id = item.optString("id")
            if (id in baseIds) bases[id] = CatalogLogic.Meta(item.optString("country"), emptyList(), item.arrayStrings("categories"), item.arrayStrings("alt_names"), item.optBoolean("is_nsfw"))
        }
        val result = HashMap<String, CatalogLogic.Meta>()
        result.putAll(bases)
        readObjects("https://iptv-org.github.io/api/feeds.json") { item ->
            val base = item.optString("channel"); val id = "$base@${item.optString("id")}"; val meta = bases[base]
            if (meta != null) {
                if (id in ids) result[id] = meta.copy(languages = item.arrayStrings("languages"))
                if (item.optBoolean("is_main")) result[base] = meta.copy(languages = item.arrayStrings("languages"))
            }
        }
        return result
    }
    private fun readObjects(url: String, each: (JSONObject) -> Unit) {
        // Stream each object; never materialize an 8 MB, 45k-object JSON array on the TV heap.
        val text = download(url, 16 * 1024 * 1024)
        JsonReader(text.reader()).use { r ->
            r.beginArray()
            while (r.hasNext()) {
                val o = JSONObject(); r.beginObject()
                while (r.hasNext()) {
                    val key = r.nextName()
                    when (key) {
                        "id", "channel", "country" -> if (r.peek() == android.util.JsonToken.STRING) o.put(key, r.nextString()) else r.skipValue()
                        "is_nsfw", "is_main" -> if (r.peek() == android.util.JsonToken.BOOLEAN) o.put(key, r.nextBoolean()) else r.skipValue()
                        "languages", "categories", "alt_names" -> {
                            val a = org.json.JSONArray(); r.beginArray(); while (r.hasNext()) a.put(r.nextString()); r.endArray(); o.put(key, a)
                        }
                        else -> r.skipValue()
                    }
                }
                r.endObject(); each(o)
            }
            r.endArray()
        }
    }
    private fun decodeMetadata(text: String): Map<String, CatalogLogic.Meta> {
        val o = JSONObject(text)
        return o.keys().asSequence().associateWith { key -> val m = o.getJSONObject(key)
            CatalogLogic.Meta(m.optString("country"), m.arrayStrings("languages"), m.arrayStrings("categories"), m.arrayStrings("aliases"), m.optBoolean("adult")) }
    }
    private fun encodeMetadata(meta: Map<String, CatalogLogic.Meta>): String = JSONObject().apply {
        meta.forEach { (id, m) -> put(id, JSONObject().apply {
            put("country", m.country); put("languages", org.json.JSONArray(m.languages)); put("categories", org.json.JSONArray(m.categories)); put("aliases", org.json.JSONArray(m.aliases)); put("adult", m.adult)
        }) }
    }.toString()
    fun download(url: String, maxBytes: Int): String {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.connectTimeout = 10000; conn.readTimeout = 10000
        conn.setRequestProperty("User-Agent", "GlobalTV/1.0 (Android TV; OpenTVPlayer)")
        try {
            require(conn.responseCode in 200..299) { "HTTP ${conn.responseCode}" }
            require(conn.contentLength <= maxBytes)
            val end = System.nanoTime() + 60_000_000_000L
            val out = java.io.ByteArrayOutputStream()
            conn.inputStream.use { input ->
                val buf = ByteArray(16384)
                while (true) {
                    val n = input.read(buf); if (n < 0) break
                    require(out.size() + n <= maxBytes && System.nanoTime() < end) { "Download limit" }
                    out.write(buf, 0, n)
                }
            }
            return out.toString("UTF-8")
        } finally { conn.disconnect() }
    }
    private fun hasAtomic(file: File): Boolean = file.exists() || File(file.path + ".bak").exists()
    private fun readAtomic(file: File): String = AtomicFile(file).openRead().bufferedReader().use { it.readText() }
    private fun atomicText(file: File, text: String) {
        val atomic = AtomicFile(file); val out = atomic.startWrite()
        try { out.write(text.toByteArray()); atomic.finishWrite(out) } catch (e: Exception) { atomic.failWrite(out); throw e }
    }
}
