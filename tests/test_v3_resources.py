"""v3 阶段1：统一资源模型与旧适配器兼容层回归测试。"""
import magent.models as models
from magent.sources.base import SearchSource
from magent.sources.resource_source import LegacyMagnetAdapter, build_resource_sources


def test_magnet_resource_has_compat_keys():
    r = models.magnet_resource("A" * 40, "Ubuntu", 123, 5, 100, source="apibay")
    assert r["kind"] == "magnet"
    assert r["name"] == r["title"] == "Ubuntu"
    assert r["infohash"] == "a" * 40
    assert r["url"] == "magnet:?xt=urn:btih:" + "a" * 40
    assert r["total_size"] == 123 and r["seeders"] == 5
    assert r["source"] == "apibay"


def test_legacy_adapter_wraps_source_without_change():
    class FakeSource(SearchSource):
        id = "fake"
        name = "Fake"
        enabled_by_default = True
        site_url = "https://example.com"
        probe_url = ""
        supports_more = True
        initial_pages = 1
        more_rounds = 2

        def search(self, query, timeout=12.0):
            return [{"infohash": "B" * 40, "name": "Item", "total_size": 10,
                     "seeders": 3, "added": 1, "source": "fake"}]

        def search_more(self, query, page=1, timeout=12.0):
            return []

    adapter = LegacyMagnetAdapter(FakeSource())
    env = adapter.search(models.ResourceQuery(text="x", kinds=("magnet",)))
    assert env.error == ""
    assert len(env.resources) == 1
    assert env.resources[0]["infohash"] == "b" * 40
    assert env.has_more is True
    assert env.next_cursor == "2"


def test_legacy_adapter_honors_kind_filter():
    class S(SearchSource):
        id = "s"; name = "S"

    adapter = LegacyMagnetAdapter(S())
    env = adapter.search(models.ResourceQuery(text="x", kinds=("subtitle",)))
    assert env.resources == []


def test_build_resource_sources_includes_non_magnet():
    from magent.sources import SOURCES
    all_src = build_resource_sources(SOURCES)
    assert len(all_src) == len(SOURCES) + 1
    assert any("subtitle" in getattr(s, "kinds", ()) for s in all_src)
