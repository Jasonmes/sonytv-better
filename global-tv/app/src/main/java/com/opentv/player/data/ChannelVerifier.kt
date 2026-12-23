package com.opentv.player.data

import android.app.ActivityManager
import android.content.Context
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.*
import android.view.Surface
import androidx.annotation.OptIn
import androidx.media3.common.*
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit

/** Six tiny prechecks feed up to two muted decoders; one probe remains active during viewing. */
@OptIn(UnstableApi::class)
object ChannelVerifier {
    private val main = Handler(Looper.getMainLooper())
    private val workers = ThreadPoolExecutor(6, 6, 30, TimeUnit.SECONDS, ArrayBlockingQueue<Runnable>(6)) { work ->
        Thread(work, "channel-network-probe").apply { priority = Thread.MIN_PRIORITY }
    }.apply { allowCoreThreadTimeOut(true) }
    private val gate = ProbeGate(6, 12)
    private val jobs = linkedMapOf<String, Pair<Channel, ProbeTicket>>()
    private val prepared = mutableMapOf<String, Pair<Channel, List<StreamSource>>>()
    private val resume = ArrayDeque<Channel>()
    private val owners = linkedSetOf<String>()
    private val events = ArrayDeque<JSONObject>()
    private var app: Context? = null
    private val slots = ArrayList<DecodeSlot>()
    private var decoderLimit = 2
    private var foregroundPlayers = 0
    private var queue = emptyList<Channel>()
    private var catalog: List<Channel>? = null
    private var cursor = 0
    private val reviews = ArrayDeque<Channel>()
    private var savedReviews = emptySet<String>()
    private var reviewPicks = 0
    private var liveNetwork: Network? = null
    private var benchmarkQueue: ArrayDeque<Channel>? = null
    private var benchmarkStarted = 0L
    private var benchmarkFinished = 0L
    private var peakNetwork = 0
    private var peakDecode = 0
    private var preflightBytes = 0L
    private var lastBudget = 0L
    private var previousCpu = 0L
    private var cpuPercent = 0.0
    private var availableMiB = 0L
    private var thermal = 0
    private var transportFailures = 0
    private var coolUntil = 0L
    private var decoderFailureCooldown = 0L
    var status = "等待空闲时检测"; private set
    val active: Boolean get() = slots.any { it.current != null && it.player != null }
    private val tick = object : Runnable {
        override fun run() {
            val ctx = app ?: return
            if (owners.isEmpty()) { stopResources(); return }
            val network = ctx.getSystemService(ConnectivityManager::class.java).activeNetwork
            if (ChannelHealth.liveCheckStartedAt > 0 && network != liveNetwork) restartLiveCheck(ctx)
            if (!connected(ctx)) {
                stopResources(); status = "恢复网络后继续检测"; schedule(5000); return
            }
            if (!ChannelHealth.ready || GlobalCatalog.channels.isEmpty()) { schedule(500); return }
            if (benchmarkFinished > 0) return
            budget(ctx)
            if (gate.limit == 0) { stopResources(); status = "设备忙碌，稍后继续"; schedule(5000); return }
            if (SystemClock.elapsedRealtime() < decoderFailureCooldown) { schedule(2000); return }
            rebuildQueue()
            if (SystemClock.elapsedRealtime() >= coolUntil) fillPipeline()
            while (slots.size < decoderLimit) slots.add(DecodeSlot())
            for (slot in slots.toList()) { if (slot.current == null) nextPrepared(slot) else slot.inspectDecode() }
            if (benchmarkQueue?.isEmpty() == true && resume.isEmpty() && slots.all { it.current == null } && gate.inFlight == 0 && gate.readyCount == 0) {
                benchmarkFinished = SystemClock.elapsedRealtime(); stopResources(); status = "对照测试完成"; return
            }
            status = "并行预检 ${gate.inFlight}/${gate.limit} · 待试播 ${gate.readyCount} · " +
                ("试播 ${slots.count { it.current != null }}/$decoderLimit" + if (foregroundPlayers > 0) " · 边看边检测" else "")
            schedule(if (slots.all { it.current == null } && gate.inFlight == 0 && gate.readyCount == 0) 2000 else 200)
        }
    }
    fun acquire(ctx: Context, owner: String) {
        app = ctx.applicationContext; owners.add(owner)
        ChannelHealth.load(ctx) { GlobalCatalog.load(ctx) { if (owner in owners) schedule(100) } }
    }
    fun release(owner: String) { owners.remove(owner); if (owners.isEmpty()) { main.removeCallbacks(tick); stopResources(); status = "等待空闲时检测" } }
    fun restartLiveCheck(ctx: Context) {
        liveNetwork = ctx.getSystemService(ConnectivityManager::class.java).activeNetwork
        ChannelHealth.startLiveCheck()
        if (benchmarkQueue != null) return
        stopResources()
        resume.clear()
        catalog = null
        transportFailures = 0
        coolUntil = 0
        schedule(100)
    }

    fun endLiveCheck() {
        ChannelHealth.endLiveCheck()
        reviews.clear()
        savedReviews = emptySet()
    }
    fun playerStarted(ctx: Context) {
        foregroundPlayers++; decoderLimit = 1; retireExtras(1); lastBudget = 0
        acquire(ctx, "playback"); status = "边看边检测"
    }
    fun playerStopped() {
        foregroundPlayers = (foregroundPlayers - 1).coerceAtLeast(0)
        if (foregroundPlayers == 0) release("playback")
        lastBudget = 0; if (owners.isNotEmpty()) schedule(100)
    }
    private fun schedule(delay: Long) { main.removeCallbacks(tick); if (owners.isNotEmpty()) main.postDelayed(tick, delay) }
    private fun connected(ctx: Context): Boolean = ctx.getSystemService(ConnectivityManager::class.java).let {
        it.getNetworkCapabilities(it.activeNetwork)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
    }
    private fun budget(ctx: Context) {
        val now = SystemClock.elapsedRealtime()
        if (now - lastBudget < 2000) return
        val cpu = android.os.Process.getElapsedCpuTime()
        if (lastBudget > 0) cpuPercent = 100.0 * (cpu - previousCpu) / (now - lastBudget)
        previousCpu = cpu; lastBudget = now
        val info = ActivityManager.MemoryInfo(); ctx.getSystemService(ActivityManager::class.java).getMemoryInfo(info)
        availableMiB = info.availMem / (1024 * 1024)
        thermal = runCatching { ctx.getSystemService(PowerManager::class.java).currentThermalStatus }.getOrDefault(0)
        gate.limit = ProbeBudget.concurrency(availableMiB, info.lowMemory, thermal, cpuPercent)
        val viewing = foregroundPlayers > 0 || ctx.getSystemService(AudioManager::class.java).isMusicActive
        decoderLimit = ProbeBudget.decoders(availableMiB, info.lowMemory, thermal, cpuPercent, viewing)
        retireExtras(decoderLimit)
    }
    private fun rebuildQueue() {
        val all = GlobalCatalog.channels
        if (catalog === all) return
        catalog = all
        val watch = WatchStore(app!!)
        val pinned = (GlobalCatalog.featuredIds + watch.recent() + watch.favorites()).toSet()
        val byId = all.associateBy { it.key }
        val countries = all.filter { it.key !in pinned }.groupBy { it.country }.values.map { it.iterator() }
        val interleaved = ArrayList<Channel>()
        while (countries.any { it.hasNext() }) countries.forEach { if (it.hasNext()) interleaved.add(it.next()) }
        queue = pinned.mapNotNull { byId[it] } + interleaved; cursor = 0
        reviews.clear()
        reviewPicks = 0
        if (ChannelHealth.liveCheckStartedAt > 0) {
            savedReviews = watch.favorites() + watch.recent()
            val previous = CatalogLogic.liveOrder(ChannelHealth.sorted(all))
            reviews.addAll(all.filter { it.key in savedReviews })
            reviews.addAll(previous.filter { it.key !in savedReviews })
        }
    }
    private fun canProbe(c: Channel): Boolean =
        !gate.contains(c.key) && slots.none { it.current?.key == c.key } && ChannelHealth.due(c, c.key in savedReviews)

    private fun choose(): Channel? {
        while (resume.isNotEmpty()) {
            val c = resume.removeFirst()
            if (!gate.contains(c.key) && slots.none { it.current?.key == c.key } && (benchmarkQueue != null || ChannelHealth.due(c))) return c
        }
        benchmarkQueue?.let { return it.removeFirstOrNull() }
        // Keep a slot in the rotation for discovery while previously playable channels are rechecked.
        if (++reviewPicks % 4 != 0) {
            while (reviews.isNotEmpty()) {
                val candidate = reviews.removeFirst()
                if (canProbe(candidate)) return candidate
            }
        }
        for (i in queue.indices) {
            val c = queue[cursor]; cursor = (cursor + 1) % queue.size
            if (canProbe(c)) return c
        }
        return null
    }
    private fun fillPipeline() {
        while (gate.room) {
            val c = choose() ?: return
            if (!gate.reserve(c.key)) return
            val epoch = gate.epoch; val ticket = ProbeTicket(); val candidates = WatchStore(app!!).ordered(c)
            jobs[c.key] = c to ticket; peakNetwork = maxOf(peakNetwork, gate.inFlight)
            val timeout = Runnable {
                if (gate.epoch == epoch && jobs[c.key]?.second === ticket) {
                    ticket.cancel(); completePrecheck(c, epoch, PreflightResult(ProbeVerdict.RETRY, emptyList(), 0))
                }
            }
            try {
                ticket.future = workers.submit {
                    val result = StreamPreflight.check(candidates, ticket)
                    main.post { main.removeCallbacks(timeout); completePrecheck(c, epoch, result) }
                }
                main.postDelayed(timeout, 8500)
            } catch (_: java.util.concurrent.RejectedExecutionException) {
                gate.complete(c.key, epoch, false); jobs.remove(c.key); resume.addFirst(c); return
            }
        }
    }
    private fun completePrecheck(c: Channel, epoch: Int, result: PreflightResult) {
        if (!gate.complete(c.key, epoch, result.verdict == ProbeVerdict.CANDIDATE)) return
        jobs.remove(c.key); preflightBytes += result.bytes
        if (result.verdict == ProbeVerdict.CANDIDATE) {
            prepared[c.key] = c to result.sources; transportFailures = 0
        } else if (connected(app!!)) {
            ChannelHealth.failed(app!!, c)
            event(if (result.verdict == ProbeVerdict.REJECTED) "failed:precheck_rejected" else "failed:precheck_network", c)
            if (result.verdict == ProbeVerdict.RETRY && ++transportFailures >= 8) {
                coolUntil = SystemClock.elapsedRealtime() + 15000; transportFailures = 0
            }
        } else resume.addLast(c)
        schedule(50)
    }
    private fun nextPrepared(slot: DecodeSlot) {
        val key = gate.take() ?: return
        val (c, candidates) = prepared.remove(key) ?: return
        val latest = GlobalCatalog.channels.firstOrNull { it.key == c.key } ?: return
        if (ChannelHealth.fingerprint(latest) != ChannelHealth.fingerprint(c)) { resume.addFirst(latest); return }
        slot.start(c, candidates)
    }
    private fun retireExtras(limit: Int) {
        while (slots.size > limit) {
            val slot = slots.removeAt(slots.lastIndex)
            slot.current?.let { resume.addFirst(it) }; slot.release()
        }
    }
    private class DecodeSlot {
        private var output: ProbeSurface? = null
        private var surface: Surface? = null
        var player: ExoPlayer? = null
        var current: Channel? = null
        private var sources = emptyList<StreamSource>()
        private var sourceIndex = 0
        private var generation = 0
        private var started = 0L
        private var firstFrame = 0L
        private var startFrames = 0
        private var advancing = false
        fun start(c: Channel, candidates: List<StreamSource>) {
            current = c; sources = candidates; sourceIndex = 0; started = SystemClock.elapsedRealtime()
            if (surface == null) {
                output = ProbeSurface { s ->
                    if (s == null) { decoderFailureCooldown = SystemClock.elapsedRealtime() + 30000; stopResources(); schedule(5000) }
                    else { surface = s; if (current != null) attempt() }
                }
            } else attempt()
        }
        private fun ensurePlayer(): ExoPlayer {
            player?.let { return it }
            val load = DefaultLoadControl.Builder().setBufferDurationsMs(500, 1800, 250, 500)
                .setTargetBufferBytes(2 * 1024 * 1024).setPrioritizeTimeOverSizeThresholds(false).build()
            return ExoPlayer.Builder(app!!).setLoadControl(load).build().also { p ->
                player = p; p.volume = 0f
                p.trackSelectionParameters = p.trackSelectionParameters.buildUpon().setTrackTypeDisabled(C.TRACK_TYPE_AUDIO, true)
                    .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, true).setMaxVideoSize(854, 480).setMaxVideoBitrate(1_500_000).build()
                p.setVideoSurface(surface)
                p.addAnalyticsListener(object : androidx.media3.exoplayer.analytics.AnalyticsListener {
                    private fun belongs(eventTime: androidx.media3.exoplayer.analytics.AnalyticsListener.EventTime): Boolean {
                        if (player !== p || current == null) return false
                        val timeline = eventTime.timeline
                        val id = if (timeline.isEmpty) p.currentMediaItem?.mediaId else
                            timeline.getWindow(eventTime.windowIndex, Timeline.Window()).mediaItem.mediaId
                        return id == generation.toString()
                    }
                    override fun onRenderedFirstFrame(eventTime: androidx.media3.exoplayer.analytics.AnalyticsListener.EventTime, output: Any, renderTimeMs: Long) {
                        if (belongs(eventTime) && firstFrame == 0L) {
                            firstFrame = SystemClock.elapsedRealtime()
                            p.videoDecoderCounters?.ensureUpdated(); startFrames = p.videoDecoderCounters?.renderedOutputBufferCount ?: 0
                        }
                    }
                    override fun onPlayerError(eventTime: androidx.media3.exoplayer.analytics.AnalyticsListener.EventTime, error: PlaybackException) {
                        if (belongs(eventTime)) failSource(error.errorCodeName)
                    }
                })
            }
        }
        private fun attempt() {
            if (current == null || surface == null || owners.isEmpty()) return
            val p = ensurePlayer()
            generation++; advancing = false; firstFrame = 0; started = SystemClock.elapsedRealtime()
            val source = sources.getOrNull(sourceIndex) ?: run { failSource("no_source"); return }
            p.stop(); p.clearMediaItems()
            p.videoDecoderCounters?.ensureUpdated(); startFrames = p.videoDecoderCounters?.renderedOutputBufferCount ?: 0
            val http = DefaultHttpDataSource.Factory().setConnectTimeoutMs(4000).setReadTimeoutMs(4000)
                .setUserAgent(source.headers["User-Agent"] ?: "GlobalTV/1.2").setDefaultRequestProperties(source.headers)
            val mime = when (source.url.substringBefore('?').substringAfterLast('.').lowercase()) { "m3u8", "m3u" -> MimeTypes.APPLICATION_M3U8; "mpd" -> MimeTypes.APPLICATION_MPD; else -> null }
            val media = MediaItem.Builder().setUri(source.url).setMediaId(generation.toString()).setMimeType(mime).build()
            p.setMediaSource(DefaultMediaSourceFactory(http).createMediaSource(media)); p.prepare(); p.playWhenReady = true
            peakDecode = maxOf(peakDecode, slots.count { it.current != null && it.player != null })
        }
        fun inspectDecode() {
            val p = player ?: return
            val counters = p.videoDecoderCounters; counters?.ensureUpdated()
            val rawFrames = counters?.renderedOutputBufferCount ?: 0
            // Decoder counters may reset after MediaCodec recreation; a fresh first-frame event is also required.
            val frames = if (rawFrames < startFrames) rawFrames else rawFrames - startFrames
            val now = SystemClock.elapsedRealtime(); val size = p.videoSize
            if (firstFrame > 0 && p.isPlaying && HealthPolicy.decoded(frames, size.width, size.height, now - firstFrame)) {
                val c = current!!
                WatchStore(app!!).verifiedSource(c, sources[sourceIndex]); ChannelHealth.passed(app!!, c, firstFrame - started)
                event("passed", c, frames, size.width, size.height, sourceIndex); finishChannel()
            } else if (now - started > 12000) failSource("timeout")
        }
        private fun failSource(reason: String) {
            if (advancing || current == null) return
            advancing = true; val token = generation
            main.post {
                if (token != generation || current == null) return@post
                player?.stop(); sourceIndex++
                if (sourceIndex < sources.size) attempt() else {
                    if (connected(app!!)) { ChannelHealth.failed(app!!, current!!); event("failed:$reason", current!!, source = sourceIndex) }
                    else resume.addLast(current!!)
                    finishChannel(); schedule(50)
                }
            }
        }
        private fun finishChannel() { generation++; player?.stop(); player?.clearMediaItems(); current = null; advancing = false; firstFrame = 0 }
        fun release() { finishChannel(); player?.release(); player = null; output?.release(); output = null; surface = null }
    }
    private fun stopResources() {
        val interrupted = slots.mapNotNull { it.current } + prepared.values.map { it.first } + jobs.values.map { it.first }
        interrupted.distinctBy { it.key }.forEach { if (resume.none { old -> old.key == it.key }) resume.addLast(it) }
        gate.reset(); jobs.values.forEach { it.second.cancel() }; jobs.clear(); prepared.clear(); workers.purge()
        slots.forEach { it.release() }; slots.clear()
    }
    private fun event(kind: String, c: Channel, frames: Int = 0, width: Int = 0, height: Int = 0, source: Int = -1) {
        events.addLast(JSONObject().put("event", kind).put("channelId", c.key).put("at", System.currentTimeMillis())
            .put("frames", frames).put("width", width).put("height", height).put("sourceIndex", source))
        while (events.size > 80) events.removeFirst()
    }
    /** DUMP-only diagnostic caller, catalog IDs only; no arbitrary URLs or bypass of player priority. */
    fun benchmark(ctx: Context, ids: List<String>) {
        stopResources(); resume.clear()
        benchmarkQueue = ArrayDeque(ids.distinct().take(12).mapNotNull { id -> GlobalCatalog.channels.firstOrNull { it.key == id } })
        benchmarkStarted = SystemClock.elapsedRealtime(); benchmarkFinished = 0; peakNetwork = 0; peakDecode = 0; events.clear()
        acquire(ctx, "benchmark")
    }
    fun endBenchmark() { stopResources(); benchmarkQueue = null; benchmarkStarted = 0; benchmarkFinished = 0; resume.clear(); owners.remove("benchmark"); schedule(100) }
    fun snapshot(): JSONObject = JSONObject().put("active", active).put("foregroundPlayers", foregroundPlayers)
        .put("status", status).put("owners", JSONArray(owners.toList())).put("events", JSONArray(events.toList()))
        .put("benchmarkStarted", benchmarkStarted).put("benchmarkFinished", benchmarkFinished)
        .put("networkInFlight", gate.inFlight).put("readyQueue", gate.readyCount).put("networkLimit", gate.limit)
        .put("peakNetwork", peakNetwork).put("peakDecode", peakDecode).put("decoderLimit", decoderLimit).put("decoderActive", slots.count { it.current != null && it.player != null }).put("preflightBytes", preflightBytes)
        .put("cpuOneCorePercent", cpuPercent).put("availableMiB", availableMiB).put("thermalStatus", thermal)
        .put("catalogCount", GlobalCatalog.channels.size).put("passedCount", GlobalCatalog.channels.count { ChannelHealth.visible(it) })
        .put("liveCheckStartedAt", ChannelHealth.liveCheckStartedAt)
        .put("confirmedCount", GlobalCatalog.channels.count { ChannelHealth.confirmed(it) })
        .put("testedCount", GlobalCatalog.channels.count { ChannelHealth.get(it)?.fingerprint == ChannelHealth.fingerprint(it) })
        .put("visibleIds", JSONArray(ChannelHealth.sorted(GlobalCatalog.channels).map { it.key }))
}
