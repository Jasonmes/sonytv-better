package com.opentv.player.data

import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Future

class ProbeTicket {
    @Volatile var cancelled = false; private set
    @Volatile var connection: HttpURLConnection? = null
    @Volatile var future: Future<*>? = null
    fun cancel() { cancelled = true; connection?.disconnect(); future?.cancel(true) }
}
data class PreflightResult(val verdict: ProbeVerdict, val sources: List<StreamSource>, val bytes: Int)

/** Tiny GETs only: max 1024 bytes per source, four sources, bounded redirects and timeouts. */
object StreamPreflight {
    fun check(sources: List<StreamSource>, ticket: ProbeTicket): PreflightResult {
        var received = 0
        var retry = false
        val rejected = mutableSetOf<StreamSource>()
        val deadline = System.nanoTime() + 8_000_000_000L
        for (source in sources.take(4)) {
            if (ticket.cancelled || System.nanoTime() >= deadline) { retry = true; break }
            val (verdict, bytes) = request(source, ticket, deadline); received += bytes
            when (verdict) {
                ProbeVerdict.CANDIDATE -> return PreflightResult(verdict, listOf(source) + sources.filter { it != source && it !in rejected }, received)
                ProbeVerdict.REJECTED -> rejected.add(source)
                ProbeVerdict.RETRY -> retry = true
            }
        }
        return PreflightResult(if (retry) ProbeVerdict.RETRY else ProbeVerdict.REJECTED, emptyList(), received)
    }
    private fun request(source: StreamSource, ticket: ProbeTicket, deadline: Long): Pair<ProbeVerdict, Int> {
        var url = source.url
        var received = 0
        repeat(4) {
            if (ticket.cancelled || System.nanoTime() >= deadline) return ProbeVerdict.RETRY to received
            var conn: HttpURLConnection? = null
            try {
                val parsed = URL(url)
                if (parsed.protocol !in listOf("http", "https")) return ProbeVerdict.REJECTED to received
                conn = parsed.openConnection() as HttpURLConnection
                ticket.connection = conn
                if (ticket.cancelled) return ProbeVerdict.RETRY to received
                val timeout = ((deadline - System.nanoTime()) / 1_000_000).coerceIn(1, 3000).toInt()
                conn.connectTimeout = timeout; conn.readTimeout = timeout; conn.instanceFollowRedirects = false
                source.headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
                if (!source.headers.containsKey("User-Agent")) conn.setRequestProperty("User-Agent", "GlobalTV/1.2")
                conn.setRequestProperty("Range", "bytes=0-1023")
                val code = conn.responseCode
                if (code in listOf(301, 302, 303, 307, 308)) {
                    url = URL(parsed, conn.getHeaderField("Location") ?: return ProbeVerdict.REJECTED to received).toString()
                } else if (code !in 200..299) {
                    // Some stream servers reject byte ranges but accept ordinary Media3 GETs.
                    return (if (code == 416) ProbeVerdict.CANDIDATE else ProbeSniff.classify(code, byteArrayOf())) to received
                } else {
                    val prefix = conn.inputStream.use { input ->
                        val buffer = ByteArray(1024); var size = 0
                        while (size < buffer.size && !ticket.cancelled && System.nanoTime() < deadline) {
                            val n = input.read(buffer, size, buffer.size - size); if (n < 0) break; size += n
                            if (size >= 64) break
                        }
                        buffer.copyOf(size)
                    }
                    received += prefix.size
                    return (if (ticket.cancelled) ProbeVerdict.RETRY else ProbeSniff.classify(code, prefix)) to received
                }
            } catch (_: Exception) { return ProbeVerdict.RETRY to received }
            finally { conn?.disconnect(); ticket.connection = null }
        }
        return ProbeVerdict.RETRY to received
    }
}
