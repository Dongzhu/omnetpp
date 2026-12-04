import pytest

from server.core.scenario import import_ned_file, list_examples, parse_ned

INLINE = """
simple Txc1 { gates: input in; output out; }
network Demo {
    submodules:
        tic: Txc1;
        toc: Txc1;
    connections:
        tic.out --> { delay = 100ms; } --> toc.in;
        tic.in <-- { delay = 100ms; } <-- toc.out;
}
"""

VECTOR = """
network Mesh {
    submodules:
        node[4]: Router;
    connections:
        node[0].out++ --> { delay = 5ms; } --> node[1].in++;
        node[1].out++ --> { delay = 5ms; } --> node[2].in++;
        node[2].out++ --> { delay = 5ms; } --> node[3].in++;
}
"""


def test_inline_parse():
    result = parse_ned(INLINE)
    assert result["network"] == "Demo"
    assert result["nodes"] == 2
    assert result["links"] >= 1
    assert result["topology"]["links"][0]["latency_ms"] == 100


def test_vector_submodules_and_connection():
    result = parse_ned(VECTOR)
    assert result["nodes"] == 4
    assert result["links"] == 3
    assert {m["kind"] for m in result["modules"]} == {"relay"}


def test_repository_sample_import():
    result = import_ned_file("samples/tictoc/tictoc1.ned")
    assert result["network"] == "Tictoc1"
    assert result["nodes"] == 2
    assert result["links"] >= 1


def test_missing_network_rejected():
    with pytest.raises(ValueError):
        parse_ned("simple X { gates: input in; }")


def test_path_traversal_rejected():
    with pytest.raises(ValueError):
        import_ned_file("../../etc/passwd")
    with pytest.raises(ValueError):
        import_ned_file("README")


def test_examples_catalog():
    examples = list_examples(10)
    assert examples
    assert any("tictoc" in item["path"] for item in examples)
