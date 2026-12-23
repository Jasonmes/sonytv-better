// Global TV adaptation, modified 2026-11-26; upstream Apache-2.0 license retained.
package com.opentv.player

import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.View
import android.widget.EditText
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.opentv.player.data.*
import com.opentv.player.ui.ChannelAdapter
import com.opentv.player.ui.Ui
import kotlinx.coroutines.*

/** Global TV modification: cancellable background name/alias search, bounded visible results. */
class SearchActivity : AppCompatActivity() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var search: Job? = null
    override fun onCreate(state: Bundle?) {
        super.onCreate(state); setContentView(R.layout.activity_search)
        val store = WatchStore(this)
        val list = findViewById<RecyclerView>(R.id.resultList); list.layoutManager = LinearLayoutManager(this); list.itemAnimator = null
        findViewById<View>(R.id.btnBack).setOnClickListener { finish() }
        val input = findViewById<EditText>(R.id.searchInput); input.hint = "搜索频道名称"
        findViewById<TextView>(R.id.searchEmpty).text = "输入频道名称，支持别名搜索"
        input.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) {
                search?.cancel(); val q = s.toString().trim()
                search = scope.launch {
                    delay(220)
                    val verified = ChannelHealth.sorted(GlobalCatalog.channels)
                    val results = withContext(Dispatchers.Default) { Library.withNumbers(if (q.isBlank()) emptyList() else verified.asSequence().filter { CatalogLogic.matches(it, q) }.take(300).toList()) }
                    list.adapter = ChannelAdapter(results.toMutableList(), { null }, { it.key in store.favorites() }, true,
                        { c -> PlaybackSession.select(results); startActivity(PlayerActivity.intent(this@SearchActivity, c.url, c.name, c.group, c.playlist, c.tvgId)) },
                        { c -> Ui.toast(this@SearchActivity, if (store.toggle(c)) "已收藏" else "已取消收藏"); list.adapter?.notifyDataSetChanged() },
                        availabilityOf = ChannelHealth::availabilityLabel)
                    findViewById<TextView>(R.id.searchEmpty).apply { visibility = if (results.isEmpty()) View.VISIBLE else View.GONE; text = if (q.isBlank()) "输入频道名称" else "未找到频道" }
                    findViewById<TextView>(R.id.searchStatus).text = "${results.size} 个结果 · 最多显示 300 条 · 长按确认收藏"
                }
            }
        })
    }
    override fun onResume() { super.onResume(); ChannelVerifier.acquire(this, "search") }
    override fun onPause() { ChannelVerifier.release("search"); super.onPause() }
    override fun onDestroy() { scope.cancel(); super.onDestroy() }
}
