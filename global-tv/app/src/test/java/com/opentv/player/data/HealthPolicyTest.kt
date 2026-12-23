package com.opentv.player.data

import org.junit.Assert.*
import org.junit.Test

class HealthPolicyTest {
    private val now = 10_000_000L
    private val fingerprint = "current-sources"
    @Test fun unknownAndChangedSourcesAreNeverShown() {
        assertFalse(HealthPolicy.visible(null, fingerprint))
        val pass = HealthPolicy.passed(null, fingerprint, now, 1200)
        assertTrue(HealthPolicy.visible(pass, fingerprint))
        assertFalse(HealthPolicy.visible(pass, "changed"))
        assertTrue(HealthPolicy.due(pass, "changed", now))
    }
    @Test fun failureHiddenUntilActualDecodeSucceedsAgain() {
        val fail = HealthPolicy.failed(null, fingerprint, now)
        assertFalse(HealthPolicy.visible(fail, fingerprint))
        assertFalse(HealthPolicy.due(fail, fingerprint, fail.retryAt - 1))
        assertTrue(HealthPolicy.due(fail, fingerprint, fail.retryAt))
        assertFalse(HealthPolicy.visible(fail, fingerprint)) // timer/HTTP success alone never unhides
        val pass = HealthPolicy.passed(fail, fingerprint, fail.retryAt, 2100)
        assertTrue(HealthPolicy.visible(pass, fingerprint)); assertEquals(0, pass.failures)
    }
    @Test fun successRemainsVisibleWhileAwaitingDailyRecheck() {
        val pass = HealthPolicy.passed(null, fingerprint, now, 1300)
        assertFalse(HealthPolicy.due(pass, fingerprint, pass.retryAt - 1))
        assertTrue(HealthPolicy.due(pass, fingerprint, pass.retryAt))
        assertTrue(HealthPolicy.visible(pass, fingerprint))
        assertTrue(HealthPolicy.due(null, fingerprint, now))
    }
    @Test fun retryBackoffBoundedAndResetForNewSourceSet() {
        var fail = HealthPolicy.failed(null, fingerprint, now)
        assertEquals(30 * 60_000L, fail.retryAt - now)
        repeat(12) { fail = HealthPolicy.failed(fail, fingerprint, now) }
        assertEquals(24 * 3600_000L, fail.retryAt - now)
        assertEquals(1, HealthPolicy.failed(fail, "new", now).failures)
    }

    @Test fun aPreviousSessionPassMustBeDecodedAgainForWatchNow() {
        val previous = HealthPolicy.passed(null, fingerprint, now - 1, 1400)
        assertTrue(HealthPolicy.visible(previous, fingerprint))
        assertFalse(HealthPolicy.confirmed(previous, fingerprint, now, now))
        assertTrue(HealthPolicy.dueForLiveCheck(previous, fingerprint, now, now))
        assertFalse(HealthPolicy.dueForLiveCheck(previous, fingerprint, 0, now))
        val current = HealthPolicy.passed(previous, fingerprint, now, 1100)
        assertTrue(HealthPolicy.confirmed(current, fingerprint, now, now))
        assertFalse(HealthPolicy.confirmed(current, "new source", now, now))
    }

    @Test fun confirmationExpiresAndARecordedFailureRemovesItImmediately() {
        val current = HealthPolicy.passed(null, fingerprint, now, 1100)
        val expires = now + HealthPolicy.CONFIRMATION_MS
        assertTrue(HealthPolicy.confirmed(current, fingerprint, now, expires - 1))
        assertFalse(HealthPolicy.confirmed(current, fingerprint, now, expires))
        assertTrue(HealthPolicy.dueForLiveCheck(current, fingerprint, now, expires))
        val failed = HealthPolicy.failed(current, fingerprint, now + 1)
        assertFalse(HealthPolicy.confirmed(failed, fingerprint, now, now + 1))
        assertFalse(HealthPolicy.dueForLiveCheck(failed, fingerprint, now, now + 1, saved = true))
        assertTrue(HealthPolicy.dueForLiveCheck(failed, fingerprint, now + 2, now + 2, saved = true))
    }
    @Test fun repeatedSuccessRanksBeforeSlowSingleSuccess() {
        val slow = HealthPolicy.passed(null, fingerprint, now, 8000)
        val fast = HealthPolicy.passed(null, fingerprint, now, 1000)
        val stable = HealthPolicy.passed(slow, fingerprint, now, 2500)
        assertTrue(HealthPolicy.rank(stable) < HealthPolicy.rank(fast))
        assertTrue(HealthPolicy.rank(fast) < HealthPolicy.rank(slow))
        assertEquals(0, HealthPolicy.passed(null, fingerprint, now, -10).latencyMs)
        assertEquals(1, HealthPolicy.passed(stable, "new", now, 500).successes)
    }
    @Test fun noVideoOrOneFrameCannotVerifyChannel() {
        assertFalse(HealthPolicy.decoded(0, 1280, 720, 5000))
        assertFalse(HealthPolicy.decoded(1, 1280, 720, 5000))
        assertFalse(HealthPolicy.decoded(12, 0, 0, 5000))
        assertFalse(HealthPolicy.decoded(12, 1280, 0, 5000))
        assertFalse(HealthPolicy.decoded(12, 1280, 720, 500))
        assertTrue(HealthPolicy.decoded(12, 1280, 720, 750))
    }
}
