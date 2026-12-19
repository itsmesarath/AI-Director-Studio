import asyncio
import json
import pytest
from ads import conversation as C, project as P, automatic_review as AR
from test_ads_scene_review import setup_review, vision
from test_ads_desktop_refs import Local


@pytest.fixture
def film(tmp_path):
    root,p,b=setup_review(tmp_path)
    runner=Local(tmp_path)
    runner.still_reviews=AR.Automatic(root,runner,vision,lambda:"local")
    def ask(action,msg="Check S01",**fields):
        def infer(system,user,schema,**kw):
            assert kw.get("ranking") and kw["expected_model"]=="local"
            if "view" in schema["properties"]:
                return dict(change=fields.get("change"),reference="",view=1)
            assert "generate_still" in schema["properties"]["action"]["enum"]
            return dict(action=action,reply="I already did it",shot="S03",**fields)
        return C.suggest(root,dict(b,message=msg),[],infer,"local",runner)
    yield ask
    runner.still_reviews.pool.shutdown()
    assert not runner.jobs
    assert P.load(root,p["name"])==p


def test_check_reads_exact_version_and_never_renders(film):
    result=film("check_still","Check the opening S01 v1")
    assert result["shot"]=="S01" and result["version"]==1 and result["review"]
    assert "composition checks match" in result["reply"]
    assert "already did" not in result["reply"]


def test_prepare_automatic_and_explicit_edits(film):
    assert film("improve_still")["strategy"]=="smart"
    assert film("generate_still","Make shot 3")["version"]==0
    proposal=film("edit_still",change="Restore the blue cuff.")
    assert proposal["change"]=="Restore the blue cuff." and proposal["version"]==1
    assert "strategy" not in film("improve_still","Improve S03")
    with pytest.raises(ValueError):
        film("generate_still","Make S01 and S03")
    with pytest.raises(ValueError):
        film("edit_still","Edit S01 version 9",change="Reframe")
    with pytest.raises(ValueError):
        film("generate_still","Make S98")


def test_read_tools_use_project_data(film):
    assert "approved" in film("answer","How many clips are approved?")["reply"]
    assert film("delivery_report")["panel"]=="Film QC"
    assert "references" in film("audit_links")["reply"]
    assert "wide" in film("shot_setup")["reply"]
    assert "kept" in film("check_clip")["reply"]
    assert "two current reviews" in film("compare_versions")["reply"]


def test_only_registered_tools_and_destinations(film):
    assert film("open_tool",panel="Storyboard")["panel"]=="Storyboard"
    for tool,panel in [("open_tool","../delete"),("delete","Film QC")]:
        with pytest.raises(ValueError):
            film(tool,panel=panel)
