package com.opentv.player.data

import android.content.Context
import android.os.Handler
import android.os.Looper
import androidx.media3.common.C
import androidx.media3.common.TrackSelectionParameters
import androidx.media3.exoplayer.DefaultRendererCapabilitiesList
import androidx.media3.exoplayer.RenderersFactory
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.exoplayer.source.MediaSource
import androidx.media3.exoplayer.source.preload.PreloadMediaSource
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector
import androidx.media3.exoplayer.upstream.Allocator
import androidx.media3.exoplayer.upstream.BandwidthMeter

/** Buffers samples on the active player's looper without opening a second decoder. */
@androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
internal class NextChannelPreloader(
    context: Context,
    renderers: RenderersFactory,
    private val allocator: Allocator,
    bandwidthMeter: BandwidthMeter,
    playbackLooper: Looper,
    private val onBuffered: (PreloadMediaSource, Long) -> Unit
) {
    private val main = Handler(Looper.getMainLooper())
    private val playback = Handler(playbackLooper)
    private val capabilities = DefaultRendererCapabilitiesList.Factory(renderers).createRendererCapabilitiesList()
    private val selector = DefaultTrackSelector(context).apply { init({}, bandwidthMeter) }
    private val factory = PreloadMediaSource.Factory(
        DefaultMediaSourceFactory(context),
        object : PreloadMediaSource.PreloadControl {
            private var trackedSource: PreloadMediaSource? = null
            private var firstPositionUs = C.TIME_UNSET

            override fun onSourcePrepared(source: PreloadMediaSource): Boolean = true

            override fun onTracksSelected(source: PreloadMediaSource): Boolean {
                trackedSource = source
                firstPositionUs = C.TIME_UNSET
                return true
            }

            override fun onContinueLoadingRequested(source: PreloadMediaSource, bufferedPositionUs: Long): Boolean {
                if (source !== trackedSource) return false
                if (firstPositionUs == C.TIME_UNSET) firstPositionUs = bufferedPositionUs
                val bufferedMs = (bufferedPositionUs - firstPositionUs) / 1000
                if (bufferedMs < 3_000 && allocator.totalBytesAllocated < 24 * 1024 * 1024) return true
                main.post { onBuffered(source, bufferedMs) }
                return false
            }

            override fun onLoadedToTheEndOfSource(source: PreloadMediaSource) {
                main.post { onBuffered(source, 0) }
            }

            override fun onUsedByPlayer(source: PreloadMediaSource) = Unit
        },
        selector,
        bandwidthMeter,
        capabilities.rendererCapabilities,
        allocator,
        playbackLooper
    )

    fun start(source: MediaSource, parameters: TrackSelectionParameters): PreloadMediaSource {
        selector.setParameters(parameters)
        return factory.createMediaSource(source).also { it.preload(C.TIME_UNSET) }
    }

    fun release() {
        playback.post {
            selector.release()
            capabilities.release()
        }
    }
}
