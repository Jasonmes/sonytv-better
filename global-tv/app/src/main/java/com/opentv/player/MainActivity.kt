// Global TV adaptation, modified 2026-11-26; upstream Apache-2.0 license retained.
package com.opentv.player

import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.KeyEvent
import android.view.View
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.opentv.player.data.*
import com.opentv.player.ui.ChannelAdapter
import com.opentv.player.ui.GroupAdapter
import com.opentv.player.ui.Ui

/** Global TV modification: preconfigured offline global library; reuses OpenTV's remote-friendly views. */
class MainActivity : AppCompatActivity() {
    private lateinit var store: WatchStore
    private lateinit var list: RecyclerView
    private lateinit var rail: RecyclerView
    private lateinit var watchNow: View
    private var mode = "国家 / 地区"
    private var selected = WATCH_NOW
    private var visibleChannels = emptyList<Channel>()
    private var browseOrder = emptyList<Channel>()
    private var groups = emptyList<Pair<String, List<Channel>>>()
    private val handler = Handler(Looper.getMainLooper())
    private var resumed = false
    private var healthRevision = -1
    private val healthChanged: () -> Unit = { updateStatus() }
    private val healthUi = object : Runnable {
        override fun run() {
            if (!resumed) return
            if (healthRevision != ChannelHealth.revision) { render(); healthRevision = ChannelHealth.revision }
            updateStatus(); handler.postDelayed(this, 5000)
        }
    }
    private val periodic = object : Runnable {
        override fun run() { GlobalCatalog.refresh(this@MainActivity) { if (!isDestroyed) render() }; render(); handler.postDelayed(this, 300000) }
    }
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setContentView(R.layout.activity_main)
        store = WatchStore(this)
        watchNow = findViewById(R.id.btnWatchNow)
        list = findViewById(R.id.channelList); list.layoutManager = LinearLayoutManager(this)
        rail = findViewById(R.id.groupRail); rail.layoutManager = LinearLayoutManager(this)
        list.setHasFixedSize(true); rail.setHasFixedSize(true)
        list.itemAnimator = null; rail.itemAnimator = null
        list.addOnScrollListener(object : RecyclerView.OnScrollListener() {
            override fun onScrolled(recyclerView: RecyclerView, dx: Int, dy: Int) { updatePosition() }
        })
        findViewById<View>(R.id.btnSearch).setOnClickListener { startActivity(Intent(this, SearchActivity::class.java)) }
        findViewById<View>(R.id.btnGuide).setOnClickListener { changeMode("国家 / 地区") }
        findViewById<View>(R.id.btnPlaylists).setOnClickListener { changeMode("语言") }
        findViewById<View>(R.id.btnSettings).setOnClickListener { changeMode("节目类型") }
        watchNow.setOnClickListener { selectGroup(WATCH_NOW) }
        findViewById<View>(R.id.btnRefresh).setOnClickListener {
            ChannelVerifier.restartLiveCheck(this)
            selected = WATCH_NOW
            render()
            watchNow.requestFocus()
            GlobalCatalog.refresh(this, true) { if (!isDestroyed) render() }
        }
        findViewById<View>(R.id.btnRefresh).setOnLongClickListener { about(); true }
        findViewById<TextView>(R.id.statusRight).text = "长按确认收藏 · 菜单：说明"
        findViewById<View>(R.id.progress).visibility = View.VISIBLE
        GlobalCatalog.load(this) { ChannelHealth.load(this) {
            if (!isDestroyed) {
                findViewById<View>(R.id.progress).visibility = View.GONE
                if (GlobalCatalog.channels.isEmpty()) findViewById<TextView>(R.id.emptyView).apply { visibility = View.VISIBLE; text = GlobalCatalog.status }
                render(); watchNow.requestFocus(); if (resumed) ChannelVerifier.acquire(this, "browse")
                GlobalCatalog.refresh(this) { if (!isDestroyed) render() }
            }
        } }
    }
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (intent.action == Intent.ACTION_MAIN) {
            selectGroup(WATCH_NOW, focusList = false)
            watchNow.requestFocus()
        }
    }

    private fun changeMode(value: String) {
        mode = value
        selected = WATCH_NOW
        render()
        rail.requestFocus()
    }

    private fun selectGroup(group: String, focusList: Boolean = true) {
        selected = group
        showGroup()
        (rail.adapter as? GroupAdapter)?.selected = groups.indexOfFirst { it.first == selected } - 1
        list.scrollToPosition(0)
        if (focusList && visibleChannels.isNotEmpty()) list.post {
            list.findViewHolderForAdapterPosition(0)?.itemView?.requestFocus() ?: list.requestFocus()
        }
    }
    private fun render() {
        if (!::store.isInitialized || GlobalCatalog.channels.isEmpty()) return
        val focusedIndex = currentFocus?.let { list.findContainingViewHolder(it) }?.bindingAdapterPosition?.takeIf { it >= 0 }
        val focusedKey = focusedIndex?.let { visibleChannels.getOrNull(it)?.key }
        val layout = list.layoutManager as LinearLayoutManager
        val anchorIndex = layout.findFirstVisibleItemPosition()
        val anchorKey = visibleChannels.getOrNull(anchorIndex)?.key
        val anchorOffset = layout.findViewByPosition(anchorIndex)?.top?.minus(list.paddingTop) ?: 0
        val railFocused = rail.hasFocus()
        val all = GlobalCatalog.channels
        val ranked = ChannelHealth.sorted(all)
        val rankedByKey = ranked.associateBy { it.key }
        val previousKeys = browseOrder.mapTo(HashSet()) { it.key }
        // Append within each language block and restore the focused channel by key below.
        browseOrder = CatalogLogic.liveOrder(
            browseOrder.mapNotNull { rankedByKey[it.key] } + ranked.filter { it.key !in previousKeys }
        )
        val now = System.currentTimeMillis()
        val available = browseOrder.filter { ChannelHealth.confirmed(it, now) }
        val pending = browseOrder.filterNot { ChannelHealth.confirmed(it, now) }
        val favorites = store.favorites(); val recent = store.recent()
        val byId = all.associateBy { it.key }
        val grouped = linkedMapOf<String, MutableList<Channel>>()
        for (c in available) {
            val keys = when (mode) {
                "语言" -> c.languages.ifEmpty { listOf("") }.map { CatalogLogic.languageName(it) }
                "节目类型" -> c.categories.ifEmpty { listOf("未分类") }.map { CatalogLogic.categoryNames[it.lowercase()] ?: it }
                else -> listOf(CatalogLogic.countryName(c.country))
            }
            keys.distinct().forEach { grouped.getOrPut(it) { mutableListOf() }.add(c) }
        }
        groups = listOf(WATCH_NOW to available, REVIEW to pending,
            "★ 收藏" to CatalogLogic.liveOrder(all.filter { it.key in favorites }),
            "最近观看" to recent.mapNotNull { byId[it] }) +
            grouped.entries.sortedBy { it.key }.map { it.key to it.value.toList() }
        if (groups.none { it.first == selected }) selected = WATCH_NOW
        val adapter = GroupAdapter(groups.drop(1).map { Library.GroupInfo(it.first, it.second.size) }.toMutableList(), false) { _, group ->
            selectGroup(group.name)
        }
        rail.adapter = adapter
        adapter.selected = groups.indexOfFirst { it.first == selected } - 1
        showGroup(); updateStatus()
        val newAnchor = visibleChannels.indexOfFirst { it.key == anchorKey }
        if (newAnchor >= 0) layout.scrollToPositionWithOffset(newAnchor, anchorOffset)
        if (focusedKey != null) {
            val index = visibleChannels.indexOfFirst { it.key == focusedKey }.takeIf { it >= 0 }
                ?: focusedIndex.coerceIn(0, (visibleChannels.size - 1).coerceAtLeast(0))
            if (newAnchor < 0) layout.scrollToPositionWithOffset(index, 0)
            list.post {
                if (visibleChannels.isEmpty()) watchNow.requestFocus()
                else list.findViewHolderForAdapterPosition(index)?.itemView?.requestFocus()
                updatePosition(index)
            }
        } else if (railFocused) {
            val index = adapter.selected.coerceAtLeast(0)
            rail.scrollToPosition(index); rail.post { rail.findViewHolderForAdapterPosition(index)?.itemView?.requestFocus() }
        }
    }
    private fun showGroup() {
        visibleChannels = Library.withNumbers(groups.firstOrNull { it.first == selected }?.second ?: emptyList())
        findViewById<TextView>(R.id.headerTitle).text =
            if (selected == WATCH_NOW || selected == REVIEW) selected else "$mode  /  $selected"
        updatePosition(0)
        list.adapter = ChannelAdapter(visibleChannels.toMutableList(), { null }, { it.key in store.favorites() }, true,
            { play(it) }, { channel ->
                Ui.toast(this, if (store.toggle(channel)) "已收藏" else "已取消收藏")
                render()
            }, onFocused = { index, _ -> updatePosition(index) },
            availabilityOf = if (selected == WATCH_NOW) null else ChannelHealth::availabilityLabel)
        list.post { updatePosition() }
        findViewById<TextView>(R.id.emptyView).apply {
            visibility = if (visibleChannels.isEmpty()) View.VISIBLE else View.GONE
            text = when (selected) {
                "★ 收藏" -> "长按频道确认键即可收藏"
                "最近观看" -> "成功播放后会记录在这里"
                REVIEW -> "暂无待复查频道"
                else -> "正在用当前网络试播，通过后会自动加入列表"
            }
        }
    }
    private fun updatePosition(index: Int? = null) {
        val focused = currentFocus?.let { list.findContainingViewHolder(it) }?.bindingAdapterPosition?.takeIf { it >= 0 }
        val firstVisible = (list.layoutManager as LinearLayoutManager).findFirstVisibleItemPosition().coerceAtLeast(0)
        findViewById<TextView>(R.id.headerSub).text = if (visibleChannels.isEmpty()) "" else {
            val position = ((index ?: focused ?: firstVisible) + 1).coerceIn(1, visibleChannels.size)
            "第 $position / ${visibleChannels.size} 台"
        }
    }
    private fun play(c: Channel) {
        if (selected == WATCH_NOW && !ChannelHealth.confirmed(c)) {
            render()
            return
        }
        PlaybackSession.select(visibleChannels, liveDirectory = selected == WATCH_NOW)
        startActivity(PlayerActivity.intent(this, c.url, c.name, c.group, c.playlist, c.tvgId))
    }
    private fun updateStatus() { findViewById<TextView>(R.id.statusLeft).text = ChannelHealth.summary(GlobalCatalog.channels) }
    private fun about() {
        AlertDialog.Builder(this).setTitle("全球电视").setMessage(
            "现在可看：本次打开后实际出画、且最近 15 分钟确认过的频道。\n" +
            "待复查：上次可播，等待当前网络再次试播。先复查收藏和最近观看。\n" +
            "重新检测：换了代理节点后，可立即用当前线路复查。\n\n" +
            "观看时，下键切下一台，左键打开频道列表，右键或确认键打开播放控制。\n\n" +
            "基于 OpenTVPlayer 1.5.3（Apache-2.0），播放引擎 Media3。目录来自 IPTV-org（Unlicense）及 Free-TV，节目版权归各电视台。"
        ).setPositiveButton("知道了", null).show()
    }
    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_MENU) { about(); return true }
        return super.onKeyDown(keyCode, event)
    }
    override fun onResume() { super.onResume(); resumed = true
        ChannelHealth.addListener(healthChanged); ChannelVerifier.acquire(this, "browse")
        if (::store.isInitialized && GlobalCatalog.channels.isNotEmpty() && ChannelHealth.ready) render()
        handler.postDelayed(periodic, 300000); handler.postDelayed(healthUi, 1000)
    }
    override fun onPause() { resumed = false; ChannelVerifier.release("browse"); ChannelHealth.removeListener(healthChanged); handler.removeCallbacks(healthUi); handler.removeCallbacks(periodic); super.onPause() }
    override fun onDestroy() { handler.removeCallbacksAndMessages(null); super.onDestroy() }

    private companion object {
        const val WATCH_NOW = "现在可看"
        const val REVIEW = "待复查"
    }
}
object PlaybackSession {
    var channels: List<Channel> = emptyList(); private set
    var liveDirectory = false; private set
    fun select(channels: List<Channel>, liveDirectory: Boolean = false) {
        this.channels = channels
        this.liveDirectory = liveDirectory
    }
}
