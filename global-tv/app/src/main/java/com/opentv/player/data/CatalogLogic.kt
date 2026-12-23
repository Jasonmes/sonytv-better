package com.opentv.player.data

import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

/** Pure catalog transforms. Feed/language variants are intentionally kept distinct. */
object CatalogLogic {
    data class Meta(val country: String, val languages: List<String>, val categories: List<String>, val aliases: List<String>, val adult: Boolean = false)
    fun enrich(ch: Channel, metadata: Map<String, Meta>): Channel? {
        val meta = metadata[ch.tvgId] ?: metadata[ch.tvgId?.substringBefore('@')]?.let { base -> if (ch.tvgId?.contains('@') == true) base.copy(languages = emptyList()) else base }
        if (meta?.adult == true || ch.categories.any { it.equals("xxx", true) || it.equals("adult", true) }) return null
        return ch.copy(country = meta?.country?.ifBlank { ch.country } ?: ch.country,
            languages = meta?.languages?.ifEmpty { ch.languages } ?: ch.languages,
            categories = meta?.categories?.ifEmpty { ch.categories } ?: ch.categories, aliases = meta?.aliases ?: emptyList())
    }
    fun merge(channels: List<Channel>): List<Channel> {
        val merged = LinkedHashMap<String, Channel>()
        val urls = HashMap<String, String>()
        for (c in channels) {
            val id = c.tvgId?.takeIf { it.isNotBlank() }
            val key = id ?: urls[c.url] ?: "url:${c.url}"
            val prev = merged[key]
            val source = StreamSource(c.url, c.headers, c.playlist ?: "IPTV-org", Regex("(\\d{3,4})p").find(c.name)?.groupValues?.get(1)?.toIntOrNull() ?: 0)
            if (prev == null) merged[key] = c.copy(stableId = key, sources = listOf(source))
            else if (prev.sources.none { it.url == source.url && it.headers == source.headers }) {
                merged[key] = prev.copy(sources = (prev.sources + source).take(12),
                    logo = prev.logo ?: c.logo, country = prev.country.ifBlank { c.country },
                    languages = prev.languages.ifEmpty { c.languages })
            }
            urls.putIfAbsent(c.url, key)
        }
        return merged.values.mapIndexed { index, c -> c.copy(number = index + 1) }
    }
    fun encode(channels: List<Channel>): String = JSONArray().apply {
        channels.forEach { c -> put(JSONObject().apply {
            put("id", c.key); put("name", c.name); put("logo", c.logo); put("country", c.country)
            put("languages", JSONArray(c.languages)); put("categories", JSONArray(c.categories)); put("aliases", JSONArray(c.aliases))
            put("sources", JSONArray().apply { c.variants.forEach { s -> put(JSONObject().apply {
                put("url", s.url); put("headers", JSONObject(s.headers)); put("origin", s.origin); put("height", s.height)
            }) } })
        }) }
    }.toString()
    fun decode(text: String): List<Channel> {
        val arr = JSONArray(text)
        return (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            val sources = o.getJSONArray("sources").let { a -> (0 until a.length()).map { j ->
                val s = a.getJSONObject(j); val h = s.optJSONObject("headers") ?: JSONObject()
                StreamSource(s.getString("url"), h.keys().asSequence().associateWith { h.getString(it) }, s.optString("origin"), s.optInt("height"))
            } }
            require(sources.isNotEmpty())
            Channel(o.getString("name"), sources[0].url, o.optStringOrNull("logo"),
                group = o.arrayStrings("categories").firstOrNull(), tvgId = o.getString("id"), number = i + 1,
                country = o.optString("country"), languages = o.arrayStrings("languages"), categories = o.arrayStrings("categories"),
                aliases = o.arrayStrings("aliases"), sources = sources, stableId = o.getString("id"))
        }
    }
    fun matches(c: Channel, query: String): Boolean = (listOf(c.name) + c.aliases).any { it.contains(query, true) }

    fun liveOrder(channels: List<Channel>): List<Channel> =
        channels.sortedBy(::liveLanguagePriority)

    private fun liveLanguagePriority(channel: Channel): Int {
        val languages = channel.languages.map { it.trim().lowercase(Locale.ROOT).substringBefore('-').substringBefore('_') }
            .filter { it.isNotEmpty() && it != "und" }
        val country = channel.country.uppercase(Locale.ROOT)
        return when {
            languages.any { it in chineseLanguages } ||
                (languages.isEmpty() && country in chineseRegions) -> 0
            country == "JP" || languages.any { it == "ja" || it == "jpn" } -> 1
            country == "KR" || languages.any { it == "ko" || it == "kor" } -> 2
            else -> 3
        }
    }

    /** Resolves both the remote's next item and the preloading target. */
    fun adjacentIndex(size: Int, current: Int, offset: Int, loop: Boolean): Int? {
        if (size == 0) return null
        if (current !in 0 until size) return 0
        val next = current + offset
        val index = if (loop) Math.floorMod(next, size) else next
        return index.takeIf { it in 0 until size && it != current }
    }

    private val chineseLanguages = setOf("zh", "zho", "chi", "cmn", "yue", "nan", "hak", "wuu", "gan", "hsn")
    private val chineseRegions = setOf("CN", "HK", "MO", "TW")
    private val countryLabels = java.util.concurrent.ConcurrentHashMap<String, String>()
    private val languageLabels = java.util.concurrent.ConcurrentHashMap<String, String>()
    fun countryName(code: String): String = countryLabels.getOrPut(code) { if (code.length == 2) Locale("", code.uppercase(Locale.ROOT)).getDisplayCountry(Locale.SIMPLIFIED_CHINESE) else "其他地区" }
    fun languageName(code: String): String = languageLabels.getOrPut(code) { if (code.isBlank()) "未标注语言" else Locale(code).getDisplayLanguage(Locale.SIMPLIFIED_CHINESE) }
    val categoryNames = mapOf("news" to "新闻", "movies" to "电影", "sports" to "体育", "music" to "音乐", "documentary" to "纪录片", "animation" to "动画", "kids" to "少儿", "entertainment" to "娱乐", "culture" to "文化", "general" to "综合", "education" to "教育", "lifestyle" to "生活", "travel" to "旅游", "religious" to "宗教", "science" to "科学", "business" to "财经", "comedy" to "喜剧", "cooking" to "美食", "series" to "剧集", "outdoor" to "户外", "classic" to "经典", "family" to "家庭", "relax" to "休闲", "auto" to "汽车", "shop" to "购物", "legislative" to "议会", "weather" to "天气")
    fun description(c: Channel): String = listOf(countryName(c.country), c.languages.joinToString("/") { languageName(it) }, c.categories.joinToString("/") { categoryNames[it.lowercase(Locale.ROOT)] ?: it }).filter { it.isNotBlank() }.joinToString(" · ")
}
fun JSONObject.arrayStrings(key: String): List<String> = optJSONArray(key)?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList()
