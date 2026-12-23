package com.opentv.player.data

import org.junit.Assert.*
import org.junit.Test
import java.net.ServerSocket
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

class StreamPreflightTest {
    private fun serve(status: String, body: String, action: (String) -> Unit) {
        ServerSocket(0).use { server ->
            val thread = Thread {
                server.accept().use { socket ->
                    val reader = socket.getInputStream().bufferedReader()
                    while (reader.readLine()?.isNotEmpty() == true) { }
                    val reply = "HTTP/1.1 $status\r\nContent-Length: ${body.toByteArray().size}\r\nConnection: close\r\n\r\n$body"
                    runCatching { socket.getOutputStream().write(reply.toByteArray()) }
                }
            }.apply { start() }
            action("http://127.0.0.1:${server.localPort}/live.m3u8")
            thread.join(2000)
        }
    }
    @Test fun boundedRealGetAndFallback() {
        serve("200 OK", "#EXTM3U\n" + "#data\n".repeat(1000)) { good ->
            serve("404 Not Found", "missing") { bad ->
                val result = StreamPreflight.check(listOf(StreamSource(bad), StreamSource(good)), ProbeTicket())
                assertEquals(ProbeVerdict.CANDIDATE, result.verdict)
                assertEquals(listOf(good), result.sources.map { it.url })
                assertTrue(result.bytes in 64..1024)
            }
        }
    }
    @Test fun rateLimitRetriedAndHtmlRejected() {
        serve("429 Too Many Requests", "slow down") { url -> assertEquals(ProbeVerdict.RETRY, StreamPreflight.check(listOf(StreamSource(url)), ProbeTicket()).verdict) }
        serve("200 OK", "<html>Login required</html>") { url -> assertEquals(ProbeVerdict.REJECTED, StreamPreflight.check(listOf(StreamSource(url)), ProbeTicket()).verdict) }
    }
    @Test fun redirectsRangeRejectionAndCancelledWorkAreBounded() {
        serve("200 OK", "#EXTM3U\n#EXT-X-VERSION:3") { target ->
            serve("302 Found\r\nLocation: $target", "") { redirect ->
                assertEquals(ProbeVerdict.CANDIDATE, StreamPreflight.check(listOf(StreamSource(redirect)), ProbeTicket()).verdict)
            }
        }
        serve("416 Range Not Satisfiable", "") { url ->
            assertEquals(ProbeVerdict.CANDIDATE, StreamPreflight.check(listOf(StreamSource(url)), ProbeTicket()).verdict)
        }
        assertEquals(ProbeVerdict.REJECTED, StreamPreflight.check(listOf(StreamSource("file:///tmp/invalid")), ProbeTicket()).verdict)
        val cancelled = ProbeTicket().apply { cancel() }
        assertEquals(ProbeVerdict.RETRY, StreamPreflight.check(listOf(StreamSource("http://127.0.0.1:9/invalid")), cancelled).verdict)
        assertEquals(ProbeVerdict.REJECTED, StreamPreflight.check(emptyList(), ProbeTicket()).verdict)
    }
    @Test fun cancellingOutstandingSocketDoesNotReturnCandidate() {
        ServerSocket(0).use { server ->
            val accepted = CountDownLatch(1)
            val pool = Executors.newFixedThreadPool(2)
            val socket = pool.submit<java.net.Socket> { server.accept().also { accepted.countDown() } }
            val ticket = ProbeTicket()
            val result = pool.submit<PreflightResult> { StreamPreflight.check(listOf(StreamSource("http://127.0.0.1:${server.localPort}/wait")), ticket) }
            assertTrue(accepted.await(2, TimeUnit.SECONDS)); ticket.cancel()
            assertEquals(ProbeVerdict.RETRY, result.get(4, TimeUnit.SECONDS).verdict)
            socket.get().close(); pool.shutdownNow()
        }
    }
}
