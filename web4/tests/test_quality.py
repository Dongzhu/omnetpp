from server.core.quality import CHECKS, audit_repo, quality_report


def test_quality_score_is_full(platform):
    report = quality_report(platform, include_audit=False)
    assert report["score"] == 100
    assert report["summary"]["failed"] == 0
    assert report["summary"]["passed"] == len(CHECKS)
    assert len(report["checks"]) == len(CHECKS)
    assert all(check["detail"] for check in report["checks"])


def test_quality_gates_are_weighted(platform):
    report = quality_report(platform, include_audit=False)
    assert sum(gate["weight"] for gate in report["gates"]) == 100
    assert all(gate["status"] == "pass" for gate in report["gates"])


def test_repo_audit_findings():
    audit = audit_repo()
    ids = {finding["id"] for finding in audit["findings"]}
    assert {"BUILD-01", "WEB4-01", "TOOL-01"}.issubset(ids)
    assert audit["metrics"]["cpp_sources"] > 300
    assert audit["metrics"]["test_files"] > 100
    assert audit["version"].startswith("omnetpp")
    assert audit["severity_counts"]["resolved"] >= 1
