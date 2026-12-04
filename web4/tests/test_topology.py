import pytest

from server.core.topology import Node, Topology, build_preset, preset_catalog


def test_all_presets_are_connected():
    for preset in preset_catalog():
        topo = build_preset(preset["id"])
        assert topo.validate() == []
        assert topo.connected()
        assert len(topo.nodes) >= 10


def test_shortest_path_and_nearest():
    topo = build_preset("web4-global")
    client = topo.nodes_of("client")[0].id
    validator = topo.nearest(client, "validator")
    path = topo.dijkstra(client, validator)
    assert path[0] == client and path[-1] == validator
    assert topo.path_latency(path) > 0


def test_down_nodes_are_not_routed_through():
    topo = build_preset("metro-edge")
    client = topo.nodes_of("client")[0].id
    target = topo.nodes_of("validator")[0].id
    before = topo.dijkstra(client, target)
    assert before
    topo.nodes[target].down = True
    assert topo.dijkstra(client, target) is None


def test_duplicate_and_dangling_links_rejected():
    topo = Topology("t")
    topo.add_node(Node("a", "client", "A", "r", 0, 0))
    topo.add_node(Node("b", "relay", "B", "r", 1, 1))
    topo.add_link("a", "b", 10, 100)
    assert len(topo.links) == 1
    with pytest.raises(ValueError):
        topo.add_link("a", "ghost", 10, 100)
    with pytest.raises(ValueError):
        topo.add_node(Node("a", "client", "A2", "r", 0, 0))


def test_invalid_disconnected_topology_reports_issue():
    topo = Topology("t")
    topo.add_node(Node("a", "client", "A", "r", 0, 0))
    topo.add_node(Node("b", "relay", "B", "r", 1, 1))
    issues = topo.validate()
    assert any("not connected" in issue for issue in issues)


def test_snapshot_contains_required_fields():
    topo = build_preset("orbital-mesh")
    data = topo.to_dict()
    assert data["stats"]["nodes"] == len(topo.nodes)
    assert {"id", "kind", "x", "y", "z"}.issubset(data["nodes"][0])
    assert {"src", "dst", "latency_ms", "bandwidth_mbps"}.issubset(data["links"][0])
