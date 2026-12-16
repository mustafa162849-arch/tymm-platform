import copy
import json
from datetime import date

import pytest

from tymm import curriculum_io as cio
from tymm.db.__main__ import main
from tymm.seed import seed_graph

GOOD = {
    "source_document": "TEST", "effective_date": "2026-09-01",
    "nodes": [{"id": "a", "kind": "kavram", "name": "A", "grade": 6, "source_ref": "M.6.1"},
              {"id": "b", "kind": "kavram", "name": "B", "grade": 7, "source_ref": "M.7.1"}],
    "edges": [{"src": "a", "dst": "b", "kind": "onkosul", "weight": 0.8}],
}


def test_parse_ok_and_roundtrip():
    doc = cio.parse(GOOD)
    assert set(doc.graph.nodes) == {"a", "b"} and doc.effective_date == date(2026, 9, 1)
    assert cio.parse(cio.dump(doc)).graph.edges == doc.graph.edges


def test_seed_graph_roundtrips():
    doc = cio.CurriculumDoc(seed_graph(), "S", date(2026, 1, 1))
    back = cio.parse(json.loads(json.dumps(cio.dump(doc))))
    assert back.graph.nodes == doc.graph.nodes and back.graph.edges == doc.graph.edges


def test_all_errors_reported_at_once():
    bad = copy.deepcopy(GOOD)
    bad["nodes"][0]["source_ref"] = "TBD"
    bad["nodes"][1]["kind"] = "yok"
    bad["edges"].append({"src": "a", "dst": "zzz", "kind": "onkosul"})
    bad["effective_date"] = "dün"
    with pytest.raises(cio.CurriculumFormatError) as e:
        cio.parse(bad)
    text = " | ".join(e.value.errors)
    assert "source_ref zorunlu" in text and "kind geçersiz" in text and "bilinmeyen düğüm" in text and "effective_date" in text


def test_prereq_cycle_and_duplicates_rejected():
    bad = copy.deepcopy(GOOD)
    bad["edges"].append({"src": "b", "dst": "a", "kind": "onkosul"})
    bad["nodes"].append(dict(GOOD["nodes"][0]))
    with pytest.raises(cio.CurriculumFormatError) as e:
        cio.parse(bad)
    assert any("döngüsü" in x for x in e.value.errors) and any("yinelenen" in x for x in e.value.errors)


@pytest.mark.parametrize("grade", [0, 13, "6", True, 6.5])
def test_grade_validated(grade):
    bad = copy.deepcopy(GOOD)
    bad["nodes"][0]["grade"] = grade
    with pytest.raises(cio.CurriculumFormatError):
        cio.parse(bad)


def test_empty_and_wrong_shape():
    for data in ({}, {"source_document": "x", "effective_date": "2026-01-01", "nodes": []},
                 {"source_document": "x", "effective_date": "2026-01-01", "nodes": [1], "edges": "x"}):
        with pytest.raises(cio.CurriculumFormatError):
            cio.parse(data)


def test_cli_dry_run_and_errors(tmp_path, capsys):
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps(GOOD), encoding="utf-8")
    assert main(["import-curriculum", str(ok), "--dry-run"]) == 0
    assert "2 düğüm" in capsys.readouterr().out
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    assert main(["import-curriculum", str(bad), "--dry-run"]) == 1
    assert "HATA" in capsys.readouterr().out


def test_bundled_example_is_valid():
    assert len(cio.load("curriculum/ORNEK.json").graph.nodes) == 2
