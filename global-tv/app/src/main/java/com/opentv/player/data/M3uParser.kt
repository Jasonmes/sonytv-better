// Global TV adaptation, modified 2026-11-26; upstream Apache-2.0 license retained.
package com.opentv.player.data

import java.net.URI
import java.util.Locale

/** Derived from OpenTVPlayer (Apache-2.0). Global TV: bounded HTTP playlist parsing and request headers. */
object M3uParser {
    private val attr = Regex("([A-Za-z0-9_.-]+)=[\"']([^\"']*)[\"']")
    const val UNGROUPED = "未分类"
    fun parse(text: String, playlistName: String? = null): List<Channel> {
        require(text.trimStart('\uFEFF', ' ', '\r', '\n').startsWith("#EXTM3U")) { "Invalid M3U" }
        val out = ArrayList<Channel>()
        var attrs = emptyMap<String, String>()
        var title: String? = null
        var extGroup: String? = null
        var headers = linkedMapOf<String, String>()
        for (raw in text.lineSequence()) {
            val line = raw.trim().removePrefix("\uFEFF")
            when {
                line.startsWith("#EXTINF:", true) -> {
                    attrs = attr.findAll(line).associate { it.groupValues[1].lowercase(Locale.ROOT) to it.groupValues[2] }
                    var quote: Char? = null
                    val comma = line.indices.firstOrNull { i ->
                        val c = line[i]
                        if (c == '\'' || c == '"') { if (quote == c) quote = null else if (quote == null) quote = c }
                        c == ',' && quote == null
                    } ?: -1
                    title = (if (comma >= 0) line.substring(comma + 1) else attrs["tvg-name"]).orEmpty().trim()
                    extGroup = null
                    headers = linkedMapOf()
                    attrs["http-user-agent"]?.let { headers["User-Agent"] = it }
                    (attrs["http-referrer"] ?: attrs["http-referer"])?.let { headers["Referer"] = it }
                }
                line.startsWith("#EXTGRP:", true) -> extGroup = line.substringAfter(':').trim()
                line.startsWith("#EXTVLCOPT:", true) -> {
                    val key = line.substringAfter(':').substringBefore('=').lowercase(Locale.ROOT)
                    val value = line.substringAfter('=', "").trim()
                    if (key == "http-user-agent") headers["User-Agent"] = value
                    if (key == "http-referrer" || key == "http-referer") headers["Referer"] = value
                }
                !line.startsWith('#') && line.isNotBlank() && title != null -> {
                    val uri = runCatching { URI(line) }.getOrNull()
                    val host = uri?.host.orEmpty().lowercase(Locale.ROOT)
                    if (uri?.scheme in listOf("http", "https") && host.isNotBlank() &&
                        host != "youtu.be" && host != "youtube.com" && !host.endsWith(".youtube.com") &&
                        headers.values.none { it.contains('\r') || it.contains('\n') }) {
                        val group = attrs["group-title"] ?: extGroup ?: UNGROUPED
                        out += Channel(name = title!!.ifBlank { attrs["tvg-name"] ?: "未命名频道" }, url = line,
                            logo = attrs["tvg-logo"], group = group, tvgId = attrs["tvg-id"]?.takeIf { it.isNotBlank() },
                            number = attrs["tvg-chno"]?.toIntOrNull(), playlist = playlistName,
                            country = attrs["tvg-country"].orEmpty().lowercase(Locale.ROOT),
                            languages = attrs["tvg-language"].orEmpty().split(';', ',').filter { it.isNotBlank() },
                            categories = group.split(';').filter { it.isNotBlank() }, headers = headers.toMap())
                    }
                    title = null
                    if (out.size >= 40000) break
                }
            }
        }
        return out
    }
}
