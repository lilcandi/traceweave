"""v3 阶段5 P2 回归：AI 摘要（未配置不联网）与图谱构图。"""
from magent import ai_summary


def test_ai_not_configured_no_request(monkeypatch):
    """未配置端点时绝不发起网络请求，直接返回空串。"""
    import urllib.request

    def _boom(*a, **k):
        raise AssertionError("未配置时不应发起网络请求")
    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    assert ai_summary.is_configured({}) is False
    assert ai_summary.summarize("some long text", {}) == ""


def test_ai_configured_flag():
    assert ai_summary.is_configured({"ai_endpoint": "http://localhost:11434"}) is True


def test_graph_dialog_builds_nodes(qapp):
    from magent.ui.graph_dialog import GraphDialog
    rows = [
        {"infohash": "a" * 40, "name": "Movie A", "source": "apibay"},
        {"infohash": "b" * 40, "name": "Movie B", "source": "csv"},
    ]
    dlg = GraphDialog(rows, "test keyword")
    # 场景里至少有关键词节点 + 2 资源节点 + 2 来源节点
    assert len(dlg.scene.items()) >= 5
    dlg.close()
