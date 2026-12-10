"""镜像并发竞速：最快的非空结果胜出，被墙镜像不拖慢整体。"""
import time

from magent.sources.base import race_mirrors


def test_fast_mirror_wins_over_hung_one():
    def fetch(m):
        if m == "slow":
            time.sleep(3.0)
            return ["slow"]
        return ["fast"]
    t0 = time.monotonic()
    assert race_mirrors(["slow", "fast"], fetch, 5.0) == ["fast"]
    assert time.monotonic() - t0 < 1.0


def test_failed_and_empty_mirrors_skipped():
    def fetch(m):
        if m == "err":
            raise OSError("blocked")
        if m == "empty":
            return []
        return [m]
    assert race_mirrors(["err", "empty", "ok"], fetch, 5.0) == ["ok"]
    assert race_mirrors(["err", "empty"], fetch, 5.0) == []
    assert race_mirrors([], fetch, 5.0) == []


def test_all_hung_respects_timeout():
    t0 = time.monotonic()
    assert race_mirrors(["a", "b"], lambda m: time.sleep(5) or [m], 0.2) == []
    assert time.monotonic() - t0 < 3.5
