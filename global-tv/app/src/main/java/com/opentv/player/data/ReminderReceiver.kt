// Global TV adaptation, modified 2026-11-26; upstream Apache-2.0 license retained.
package com.opentv.player.data

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Global TV modification: legacy reminder component is unregistered and intentionally inert. No notifications or alarm permissions. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = Unit
}
