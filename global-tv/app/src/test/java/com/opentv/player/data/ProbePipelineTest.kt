package com.opentv.player.data

import org.junit.Assert.*
import org.junit.Test

class ProbePipelineTest {
    @Test fun defaultsHaveBoundedEmptyQueue() { val g = ProbeGate(); assertEquals(4, g.limit); assertEquals(0, g.readyCount) }
    @Test fun boundedReservationsAndCancellationRejectLateResults() {
        val gate = ProbeGate(4, 3)
        val epoch = gate.epoch
        assertTrue(gate.reserve("a")); assertFalse(gate.reserve("a"))
        assertTrue(gate.reserve("b")); assertTrue(gate.reserve("c"))
        assertFalse(gate.reserve("d")) // ready capacity is reserved before starting network work
        assertTrue(gate.complete("a", epoch, true)); assertFalse(gate.reserve("a")); assertEquals("a", gate.take())
        assertTrue(gate.reserve("d"))
        gate.reset()
        assertFalse(gate.complete("b", epoch, true)); assertNull(gate.take())
        assertTrue(gate.reserve("b")); assertEquals(1, gate.inFlight)
    }
    @Test fun parallelismChangesApplyBeforeMoreRequestsStart() {
        val gate = ProbeGate(4, 8)
        repeat(4) { assertTrue(gate.reserve("$it")) }
        assertFalse(gate.reserve("4"))
        gate.limit = 2
        assertTrue(gate.complete("0", gate.epoch, false))
        assertTrue(gate.complete("1", gate.epoch, true))
        assertFalse(gate.reserve("4"))
        assertTrue(gate.complete("2", gate.epoch, false)); assertTrue(gate.reserve("4"))
        assertEquals("1", gate.take()); assertNull(gate.take())
        assertFalse(gate.complete("missing", gate.epoch, true))
    }
    @Test fun resourcePressureReducesOrStopsPrechecks() {
        assertEquals(6, ProbeBudget.concurrency(400, false, 0, 30.0))
        assertEquals(2, ProbeBudget.concurrency(170, false, 0, 30.0))
        assertEquals(2, ProbeBudget.concurrency(400, false, 2, 30.0))
        assertEquals(2, ProbeBudget.concurrency(400, false, 0, 85.0))
        assertEquals(0, ProbeBudget.concurrency(400, true, 0, 0.0))
        assertEquals(0, ProbeBudget.concurrency(400, false, 3, 0.0))
        assertEquals(0, ProbeBudget.concurrency(90, false, 0, 0.0))
    }
    @Test fun playbackKeepsOneProbeAndBrowsingUsesTwo() {
        assertEquals(1, ProbeBudget.decoders(800, false, 0, 30.0, true))
        assertEquals(2, ProbeBudget.decoders(800, false, 0, 30.0, false))
        assertEquals(1, ProbeBudget.decoders(300, false, 0, 30.0, false))
        assertEquals(1, ProbeBudget.decoders(800, false, 2, 30.0, false))
        assertEquals(1, ProbeBudget.decoders(800, false, 0, 90.0, false))
        assertEquals(0, ProbeBudget.decoders(80, false, 0, 30.0, true))
    }
    @Test fun reachableManifestIsOnlyCandidateNotPlaybackPass() {
        assertEquals(ProbeVerdict.CANDIDATE, ProbeSniff.classify(200, "#EXTM3U\n#EXT-X-VERSION:3".toByteArray()))
        assertEquals(ProbeVerdict.CANDIDATE, ProbeSniff.classify(206, "<?xml version=\"1\"?><MPD></MPD>".toByteArray()))
        assertEquals(ProbeVerdict.REJECTED, ProbeSniff.classify(404, byteArrayOf()))
        assertEquals(ProbeVerdict.RETRY, ProbeSniff.classify(429, byteArrayOf()))
        assertEquals(ProbeVerdict.RETRY, ProbeSniff.classify(503, byteArrayOf()))
        assertEquals(ProbeVerdict.REJECTED, ProbeSniff.classify(200, "<html>Denied</html>".toByteArray()))
        assertEquals(ProbeVerdict.REJECTED, ProbeSniff.classify(200, "<!DOCTYPE html><html>error</html>".toByteArray()))
        assertEquals(ProbeVerdict.RETRY, ProbeSniff.classify(200, byteArrayOf()))
        assertEquals(ProbeVerdict.CANDIDATE, ProbeSniff.classify(200, byteArrayOf(0x47, 0, 0, 0)))
        assertEquals(ProbeVerdict.CANDIDATE, ProbeSniff.classify(200, byteArrayOf(0,0,0,12,102,116,121,112,0)))
        assertEquals(ProbeVerdict.CANDIDATE, ProbeSniff.classify(200, byteArrayOf(1,2,3))) // unknown binary needs decoder, not premature rejection
    }
}
