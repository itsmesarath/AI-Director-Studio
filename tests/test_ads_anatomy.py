"""Anatomy checks on generated pixels with independent location evidence."""
import copy
import pytest
from ads import anatomy as A, still_review as R, project as P, shotruns as SR
from test_ads_interactions import scene
from test_ads_desktop_refs import Local
from test_ads_scene_review import vision


@pytest.fixture
def still(tmp_path):
    root,p,_ = scene(tmp_path)
    P.save(root,p)
    runner = Local(tmp_path)
    job,images = SR._still_job(root,p["name"],runner,dict(id="S01",seed=101))
    # A disposable image stands in for the render. No local models are used.
    v = SR.collect_still(root,p,job,images[0])
    c = R.context(p,"S01","local",v["n"])
    return root,p,runner,v,c


def response(system,user,schema,images):
    fields = schema["properties"]
    if "limbs" in fields:
        assert len(images)==1
        return dict(limbs="connected",limbs_observation="Two distinct arms per person.",
                    balance="supported",balance_observation="Feet planted on the pavement.")
    if "digits" in fields:
        assert len(images)==2 and images[0]!=images[1]
        return dict(anatomy="plausible",anatomy_observation="Distinct wrists.",digits="occluded",
                    grip="wrapped",grip_observation="The knuckles cross the pole.",
                    prop="continuous",prop_observation="One rod reaches the handle.",
                    joined="connected",joined_observation="Two palms touch.")
    return vision(system,user,schema,images)


def locate(plan):
    a,b,c,d = plan["body"]
    return [dict(label="hand",score=.72,box=[(r["center"][0]-a)/(c-a)-.025,
                (r["center"][1]-b)/(d-b)-.025,.05,.05]) for r in plan["contacts"]]


def test_finger_chains_join_and_curl(still):
    root,p,runner,v,c = still
    pose = v["provenance"]["evidence"]["pose"]
    assert pose["version"]==2
    for actor in pose["actors"]:
        for arm in actor["arms"]:
            pts = arm["landmarks"]
            assert pts[0] == arm["points"][2] and len(pts)==21
            assert len(set(map(tuple,pts)))==21
            if arm["kind"]=="grip":
                x = pose["shaft"]["grip"][0]
                assert all((pts[i][0]-x)*(pts[i+2][0]-x)<0 for i in [5,9,13,17])
    assert [r["axis"] for r in c["anatomy"]["contacts"]]==["grip","join"]


def test_generated_still_review_with_hidden_digits(still,monkeypatch):
    root,p,runner,v,c = still
    monkeypatch.setattr(A.contact_review,"locate",lambda *_:locate(c["anatomy"]))
    report = R.compare(root,p,c,response,runner=runner)
    rows = report["anatomy"]
    assert [r["result"] for r in rows]==["match"]*4
    assert rows[-1]["checks"]["digits"]=="occluded"
    assert rows[-1]["box"] != rows[-2]["box"]
    # One detector box cannot support both contacts.
    monkeypatch.setattr(A.contact_review,"locate",lambda *_:locate(c["anatomy"])[:1])
    report = R.compare(root,p,c,response,runner=runner)
    assert report["result"]!="match"
    assert report["anatomy"][-1]["location"]=="unverified"
    assert not report["anatomy"][-1]["correction"]


def test_grounding_absence_never_passes_contact(still,monkeypatch):
    root,p,runner,v,c = still
    def missing(*_):
        raise RuntimeError("model unavailable")
    monkeypatch.setattr(A.contact_review,"locate",missing)
    report = R.compare(root,p,c,response,runner=runner)
    assert all(r["result"]=="unclear" for r in report["anatomy"][2:])
    assert report["result"]!="match"


def test_defect_does_not_overwrite_prior_finding(still,monkeypatch):
    root,p,runner,v,c = still
    monkeypatch.setattr(A.contact_review,"locate",lambda *_:locate(c["anatomy"]))
    def faulty(*args):
        result = response(*args)
        if "grip" in result:
            result.update(digits="fused",anatomy_observation="Two fused fingers.")
        return result
    report = R.compare(root,p,c,faulty,runner=runner)
    assert report["result"]=="discrepancy"
    assert report["anatomy"][-1]["correction"]
    prior = dict(result="discrepancy",observation="Wrong shirt")
    A.attach(prior,report["anatomy"])
    assert prior["observation"]=="Wrong shirt"


def test_contradictory_body_labels_and_missing_pixels():
    def conflict(*_):
        return dict(limbs="connected",limbs_observation="A detached wrist.",
                    balance="floating",balance_observation="Feet rest on the ground.")
    assert all(r["result"]=="unclear" for r in A._body(conflict,"frame",[]))
    assert all(r["result"]=="unclear" for r in A._body(conflict,None,[]))


def test_floating_umbrella_cannot_pass_on_a_plausible_caption(still):
    _,_,_,_,c = still
    plan = c["anatomy"]
    row = dict(plan["contacts"][0],result="match")
    # A hand next to the handle and another down at the hip, neither at the shaft.
    x,y = row["center"]
    A._corroborate(row,[(x-.05,y+.04),(x+.10,y+.05)],plan["aspect"])
    assert row["result"]=="unclear" and row["location"]=="unverified"
    prior = dict(result="match")
    A.attach(prior,[dict(row,correction="")])
    assert prior["result"]=="unclear" and prior["correction"]==""


@pytest.mark.parametrize("observation,verdict",[
    ("A hand touches the handle.","unclear"),
    ("Four fingers and a thumb with one finger occluded.","unclear"),
    ("Four fingers and a thumb are fully visible.","match"),
])
def test_count_requires_an_observation(observation,verdict):
    row = {}
    A._contact(row,dict(status="pass",checks=dict(digits="five"),
               observations=dict(anatomy=observation),evidence=observation))
    assert row["result"]==verdict
    assert (row["checks"]["digits"]=="five")==(verdict=="match")


def test_no_detection_is_reused_and_no_confident_result_from_tiny_hands(still,tmp_path):
    from PIL import Image
    _,_,_,_,c = still
    plan = c["anatomy"]
    row = dict(plan["contacts"][0])
    hands = [row["center"]]
    A._corroborate(row,hands,plan["aspect"])
    assert not hands and row["location"]=="nearby"
    path = tmp_path/"tiny.png"
    Image.new("RGB",(96,168)).save(path)
    rows = A.review(path,plan,response)
    assert all(r["result"]=="unclear" for r in rows[2:])


def test_review_targets_follow_only_verified_parent(still):
    _,p,_,v,c = still
    revision = dict(parent=v["n"],sha256=v["sha256"])
    child = dict(n=v["n"]+1,provenance=dict(revision=revision))
    assert A.recorded_pose(p,"S01",child)==c["anatomy"]
    revision["sha256"]="changed"
    assert A.recorded_pose(p,"S01",child) is None
    pose = copy.deepcopy(v["provenance"]["evidence"]["pose"])
    pose["actors"][0]["arms"][0]["points"][-1][0]=float("nan")
    assert A.targets(p,pose) is None
