package com.opentv.player

import android.app.Activity
import android.app.Application
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import com.opentv.player.data.ChannelCheckJob
import com.opentv.player.data.ChannelVerifier

class OpenTvApplication : Application(), Application.ActivityLifecycleCallbacks {
    private val handler = Handler(Looper.getMainLooper())
    private var visibleActivities = 0
    private var foreground = false
    private val leaveForeground = Runnable {
        foreground = false
        ChannelVerifier.endLiveCheck()
    }

    override fun onCreate() {
        super.onCreate()
        registerActivityLifecycleCallbacks(this)
        ChannelCheckJob.schedule(this)
    }

    override fun onActivityStarted(activity: Activity) {
        handler.removeCallbacks(leaveForeground)
        visibleActivities++
        if (!foreground) {
            foreground = true
            ChannelVerifier.restartLiveCheck(this)
        }
    }

    override fun onActivityStopped(activity: Activity) {
        visibleActivities--
        if (visibleActivities == 0) handler.postDelayed(leaveForeground, 350)
    }

    override fun onActivityCreated(activity: Activity, state: Bundle?) = Unit
    override fun onActivityResumed(activity: Activity) = Unit
    override fun onActivityPaused(activity: Activity) = Unit
    override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) = Unit
    override fun onActivityDestroyed(activity: Activity) = Unit
}
