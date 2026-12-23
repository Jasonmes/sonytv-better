package com.opentv.player.data

/** A passed record means decoded video, never just a successful HTTP response. */
data class HealthRecord(val fingerprint: String, val passed: Boolean, val checkedAt: Long,
    val retryAt: Long, val successes: Int, val failures: Int, val latencyMs: Long)

object HealthPolicy {
    const val CONFIRMATION_MS = 15 * 60_000L

    fun visible(record: HealthRecord?, fingerprint: String): Boolean = record != null && record.fingerprint == fingerprint && record.passed
    fun confirmed(record: HealthRecord?, fingerprint: String, since: Long, now: Long): Boolean =
        since > 0 && record != null && visible(record, fingerprint) &&
            record.checkedAt in since..now && now - record.checkedAt < CONFIRMATION_MS

    fun dueForLiveCheck(record: HealthRecord?, fingerprint: String, since: Long, now: Long, saved: Boolean = false): Boolean =
        due(record, fingerprint, now) || (since > 0 && visible(record, fingerprint) &&
            !confirmed(record, fingerprint, since, now)) ||
            (saved && since > 0 && record != null && !record.passed && record.checkedAt < since)

    fun due(record: HealthRecord?, fingerprint: String, now: Long): Boolean = record == null || record.fingerprint != fingerprint || now >= record.retryAt
    fun passed(old: HealthRecord?, fingerprint: String, now: Long, latencyMs: Long): HealthRecord =
        HealthRecord(fingerprint, true, now, now + 24 * 3600_000L,
            (if (old?.fingerprint == fingerprint) old.successes else 0) + 1, 0, latencyMs.coerceAtLeast(0))
    fun failed(old: HealthRecord?, fingerprint: String, now: Long): HealthRecord {
        val failures = (if (old?.fingerprint == fingerprint) old.failures else 0) + 1
        val delay = (30 * 60_000L * (1L shl (failures - 1).coerceAtMost(6))).coerceAtMost(24 * 3600_000L)
        return HealthRecord(fingerprint, false, now, now + delay, 0, failures, 0)
    }
    fun rank(record: HealthRecord): Long = -record.successes.coerceAtMost(10) * 100_000L + record.latencyMs.coerceAtMost(90_000)
    fun decoded(frames: Int, width: Int, height: Int, elapsedMs: Long): Boolean = frames >= 12 && width > 0 && height > 0 && elapsedMs >= 750
}
