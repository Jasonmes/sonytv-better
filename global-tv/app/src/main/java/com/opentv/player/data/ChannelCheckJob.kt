package com.opentv.player.data

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.os.Handler
import android.os.Looper

/** OS-controlled network batches, including while other apps are in use, no foreground service or permanent wake lock. */
class ChannelCheckJob : JobService() {
    private val main = Handler(Looper.getMainLooper())
    override fun onStartJob(params: JobParameters): Boolean {
        ChannelVerifier.acquire(this, "job")
        main.postDelayed({ ChannelVerifier.release("job"); jobFinished(params, false) }, 8 * 60_000)
        return true
    }
    override fun onStopJob(params: JobParameters): Boolean { main.removeCallbacksAndMessages(null); ChannelVerifier.release("job"); return false }
    override fun onDestroy() { main.removeCallbacksAndMessages(null); ChannelVerifier.release("job"); super.onDestroy() }
    companion object {
        const val ID = 47021
        fun schedule(ctx: Context) {
            val scheduler = ctx.getSystemService(JobScheduler::class.java)
            if (scheduler.getPendingJob(ID) == null || (scheduler.getPendingJob(ID)!!.isRequireDeviceIdle || scheduler.getPendingJob(ID)!!.intervalMillis != 15 * 60_000L)) scheduler.schedule(JobInfo.Builder(ID, ComponentName(ctx, ChannelCheckJob::class.java))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setRequiresDeviceIdle(false)
                .setPeriodic(15 * 60_000L).setPersisted(true).build())
        }
    }
}
