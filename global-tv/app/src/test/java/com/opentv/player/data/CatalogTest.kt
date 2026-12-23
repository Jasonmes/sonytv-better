package com.opentv.player.data

import org.junit.Assert.*
import org.junit.Test

class CatalogTest {
    @Test fun liveOrderKeepsChineseJapaneseKoreanFirstAndPreservesOrderWithinBlocks() {
        fun channel(name: String, country: String, vararg languages: String) =
            Channel(name, "https://example.org/$name", country = country, languages = languages.toList())

        val us = channel("English", "US", "eng")
        val korea = channel("Korean", "KR", "kor")
        val japan = channel("Japanese", "JP", "ja-JP")
        val international = channel("Japan English feed", "JP", "eng")
        val cantonese = channel("Cantonese", "HK", "yue")
        val mandarin = channel("Mandarin", "SG", "cmn")
        val untagged = channel("Untagged Taiwan", "TW", "und")
        assertEquals(
            listOf(cantonese, mandarin, untagged, japan, international, korea, us),
            CatalogLogic.liveOrder(listOf(us, korea, japan, cantonese, international, mandarin, untagged))
        )
    }

    @Test fun nextChannelUsesTheSameBoundaryRulesAsRemoteNavigation() {
        assertEquals(1, CatalogLogic.adjacentIndex(3, 0, 1, false))
        assertEquals(0, CatalogLogic.adjacentIndex(3, 2, 1, true))
        assertEquals(2, CatalogLogic.adjacentIndex(3, 0, -1, true))
        assertEquals(0, CatalogLogic.adjacentIndex(3, -1, 1, false))
        assertNull(CatalogLogic.adjacentIndex(3, 2, 1, false))
        assertNull(CatalogLogic.adjacentIndex(1, 0, 1, true))
        assertNull(CatalogLogic.adjacentIndex(0, -1, 1, true))
    }

    @Test fun quotedCommaHeadersAndBom() {
        val text = "\uFEFF#EXTM3U\n#EXTINF:-1 tvg-id=\"DW.de@English\" tvg-name=\"News, Europe\" group-title=\"Culture;News\",DW, live\n#EXTVLCOPT:http-referrer=https://dw.com\nhttps://example.org/live.m3u8\n"
        val c = M3uParser.parse(text).single()
        assertEquals("DW, live", c.name); assertEquals("https://dw.com", c.headers["Referer"])
        assertEquals(listOf("Culture", "News"), c.categories)
    }
    @Test fun webpageAndUnsupportedSchemesExcluded() {
        val urls = listOf("https://www.youtube.com/watch?v=a", "file:///data/data/x", "javascript:alert(1)", "https://example.org/live.m3u8")
        val text = "#EXTM3U\n" + urls.joinToString("\n") { "#EXTINF:-1,Test\n$it" }
        assertEquals(1, M3uParser.parse(text).size)
    }
    @Test(expected = IllegalArgumentException::class) fun htmlCannotReplaceCatalog() { M3uParser.parse("<html>Access denied</html>") }
    @Test fun feedVariantsNotMergedAndUrlsDeduplicated() {
        val a = Channel("DW EN", "https://one/live", tvgId = "DW.de@English")
        val merged = CatalogLogic.merge(listOf(a, a, a.copy(url = "https://two/live"), a.copy(tvgId = "DW.de@Arabic")))
        assertEquals(2, merged.size); assertEquals(2, merged[0].sources.size)
        assertEquals("DW.de@English", merged[0].key)
    }
    @Test fun canonicalMetadataOverridesBackupCountryAndExcludesAdult() {
        val metadata = mapOf("NHK.jp" to CatalogLogic.Meta("JP", listOf("eng"), listOf("culture"), listOf("NHK World")))
        val c = CatalogLogic.enrich(Channel("NHK", "https://x", tvgId = "NHK.jp", country = "GB"), metadata)!!
        assertEquals("JP", c.country); assertEquals(listOf("eng"), c.languages)
        assertTrue(CatalogLogic.matches(c, "world"))
        assertNull(CatalogLogic.enrich(c, mapOf("NHK.jp" to metadata.getValue("NHK.jp").copy(adult = true))))
    }
    @Test fun cacheRoundTripPreservesAuthHeadersAndFeed() {
        val c = Channel("Test", "https://one/live", tvgId = "a@en", country = "FR", languages = listOf("eng"), headers = mapOf("Referer" to "https://origin"))
        val merged = CatalogLogic.merge(listOf(c, c.copy(url = "https://two/live")))
        val actual = CatalogLogic.decode(CatalogLogic.encode(merged)).single()
        assertEquals(merged.single().key, actual.key); assertEquals(merged.single().sources, actual.sources)
        assertEquals("FR", actual.country)
    }
    @Test fun unknownFeedDoesNotInheritMainFeedLanguage() {
        val c = CatalogLogic.enrich(Channel("DW Arabic", "https://x", tvgId = "DW@Arabic"), mapOf("DW" to CatalogLogic.Meta("DE", listOf("eng"), emptyList(), emptyList())))!!
        assertTrue(c.languages.isEmpty())
    }
    @Test fun missingMetadataIsUnknownNotGuessed() {
        val c = CatalogLogic.enrich(Channel("Example", "https://x", country = "DE"), emptyMap())!!
        assertTrue(c.languages.isEmpty())
    }
}
