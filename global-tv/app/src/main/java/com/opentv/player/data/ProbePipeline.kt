package com.opentv.player.data

/** All access is serialized on the UI looper. Reserve output space before submitting I/O. */
class ProbeGate(var limit: Int = 4, private val capacity: Int = 8) {
    var epoch = 0; private set
    private val pending = linkedSetOf<String>()
    private val ready = ArrayDeque<String>()
    val inFlight: Int get() = pending.size
    val readyCount: Int get() = ready.size
    val room: Boolean get() = pending.size < limit && pending.size + ready.size < capacity
    fun contains(key: String): Boolean = key in pending || key in ready
    fun reserve(key: String): Boolean = if (!room || contains(key)) false else pending.add(key)
    fun complete(key: String, ticket: Int, candidate: Boolean): Boolean {
        if (ticket != epoch || !pending.remove(key)) return false
        if (candidate) ready.addLast(key)
        return true
    }
    fun take(): String? = ready.removeFirstOrNull()
    fun reset() { epoch++; pending.clear(); ready.clear() }
}
object ProbeBudget {
    fun concurrency(availableMiB: Long, lowMemory: Boolean, thermal: Int, cpuOneCorePercent: Double): Int = when {
        lowMemory || availableMiB < 96 || thermal >= 3 -> 0
        availableMiB < 192 || thermal >= 2 || cpuOneCorePercent >= 80 -> 2
        else -> 6
    }
    fun decoders(availableMiB: Long, lowMemory: Boolean, thermal: Int, cpuOneCorePercent: Double, viewing: Boolean): Int = when {
        concurrency(availableMiB, lowMemory, thermal, cpuOneCorePercent) == 0 -> 0
        viewing || availableMiB < 384 || thermal >= 2 || cpuOneCorePercent >= 80 -> 1
        else -> 2
    }
}
enum class ProbeVerdict { CANDIDATE, REJECTED, RETRY }
object ProbeSniff {
    fun classify(status: Int, prefix: ByteArray): ProbeVerdict {
        if (status == 429 || status >= 500) return ProbeVerdict.RETRY
        if (status !in 200..299) return ProbeVerdict.REJECTED
        if (prefix.isEmpty()) return ProbeVerdict.RETRY
        val text = prefix.toString(Charsets.UTF_8).trimStart('\uFEFF', ' ', '\n', '\r', '\t')
        if (text.startsWith("#EXTM3U") || text.contains("<MPD") || prefix[0] == 0x47.toByte() ||
            (prefix.size > 8 && String(prefix, 4, 4) == "ftyp")) return ProbeVerdict.CANDIDATE
        if (text.startsWith("<html", true) || text.startsWith("<!doctype html", true)) return ProbeVerdict.REJECTED
        return ProbeVerdict.CANDIDATE // Unknown binary still needs a decoder; never promote to playable here.
    }
}
