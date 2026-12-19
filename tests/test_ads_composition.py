import json
import pytest
from ads import composition as C, still_review as R, project as P, automatic_review as A, quality_loop
from test_ads_scene_review import setup_review, vision


def test_insert_is_read_from_visible_border_without_naming_expected_body_part():
    def observe(system,user,schema,images):
        assert "bottom border" in user and "shoulder" not in user
        return dict(camera="A coat sleeve touches the bottom border. Angle is unclear.")
    direction="Tight shoulder insert. Rain."
    sight=C.observe(observe,None,dict(camera=direction))
    assert not C.wide_insert(direction,sight["camera"])
    assert C.wide_insert(direction,"Watch face, belt buckle, pants hem touch bottom. Medium shot, side view.")
    assert not C.wide_insert(direction,"No belt buckle touches the bottom.")
    assert not C.detail_insert(dict(camera="Medium shot."))


def test_separate_observation_and_composition_warning_before_clip(tmp_path):
    root, p, b = setup_review(tmp_path)
    calls = []
    def see(system,user,schema,images):
        calls.append(len(images))
        raw = vision(system,user,schema,images)
        if len(images)==1:
            assert "opening" not in json.loads(user) and "Mili" not in user
            raw["camera"]="Tight crop of one face"
        else:
            assert json.loads(user)["first_read"]["camera"]=="Tight crop of one face"
            raw["composition"]["camera"].update(result="discrepancy", evidence="Cropped at chin.",
                                                 correction="Widen to include both figures.")
        return raw
    auto=A.Automatic(root,None,see,lambda:"local")
    auto.enqueue(p["name"],"S01",1).result(10)
    status=auto.status(p,"S01",1)
    report=status["report"]
    assert calls[0]==1 and calls[1]>1 and len(calls)==2
    assert report["result"]=="discrepancy" and report["axis"]=="camera"
    assert report["detail_review"]["result"]=="match"
    assert auto.before_clip(p,"S01")
    assert quality_loop.proposal(p,"S01",status)[0] is None
    R.inspect(root,dict(b,decision="intentional",checked=report["checked"]),None,"local")
    assert not auto.before_clip(p,"S01")
    assert P.load(root,p["name"])==p


def test_cache_follows_angle_gaze_and_light(tmp_path):
    root,p,b=setup_review(tmp_path)
    def key():
        return R.context(p,"S01","local")["key"]
    keys=[key()]
    sh=p["shots"]["S01"]
    sh["cuts"][0]["angle"]="low angle"
    keys.append(key())
    sh["looks"]={"CH_MILI":"toward Tara then away"}
    keys.append(key())
    P.get_scene(p,sh["scene"])["colour_note"]="Dark amber light"
    keys.append(key())
    assert len(set(keys))==4
    with pytest.raises(P.Conflict):
        P.save(root,p)
        R.inspect(root,b,vision,"local")


def test_no_false_pass_on_conflicting_camera_and_missing_data(tmp_path):
    root,p,b=setup_review(tmp_path)
    p["shots"]["S01"]["cuts"][0]["angle"]="low angle"
    c=R.context(p,"S01","local")
    def contradict(*args):
        data=vision(*args)
        if len(args[-1])==1:
            data["camera"]="View from above"
        return data
    report=R.compare(root,p,c,contradict)
    assert report["axis"]=="camera" and report["result"]=="unclear" and not report["correction"]
    def partial(*args):
        data=vision(*args)
        if "composition" in data:
            del data["composition"]["lighting"]
        return data
    with pytest.raises(ValueError,match="incomplete"):
        R.compare(root,p,c,partial)


def test_hook_and_intentional_inversion():
    assert "metal tip down" in C.prop_state("He holds a closed umbrella","Umbrella","open")
    assert C.prop_state("He holds a closed umbrella upside down","Umbrella","closed")=="closed"
    def observe(*args):
        return dict(prop="A J-end near ground.",hook="unclear")
    directions=dict(prop="Carried with metal tip down")
    first=C.observe(observe,"data",directions)
    report=dict(result="match",category="consistent",subject="frame",observation="Visible",expected="Prop")
    C.attach({},dict(composition=directions,refs=[]),dict(composition=dict(prop=dict(result="match",evidence="Visible",correction=""))),report,None,first)
    assert report["result"]=="discrepancy" and "curved handle" in report["correction"]


def test_scale_guard_and_two_slot_measurement(tmp_path):
    root,p,b=setup_review(tmp_path)
    for i,cm in [("CH_MILI",112),("CH_TARA",172)]:
        p["library"][i].update(size_cm=cm,description="standing",descriptions={})
    sh=p["shots"]["S01"]
    sh.update(opens="Mili and Tara stand side by side",sides={"CH_MILI":"left","CH_TARA":"right"})
    c=R.context(p,"S01","local")
    assert "scale" in c["composition"]
    marks={"CH_MILI":[.12,.2,.2,.7],"CH_TARA":[.62,.2,.2,.7]}
    def see(*args):
        data=vision(*args)
        if "composition" in data:
            data["composition"]["scale"]["standing_at_equal_depth"]=True
        return data
    report=R.compare(root,p,c,see,placement=marks)
    assert report["axis"]=="scale" and report["result"]=="discrepancy"
    assert report["composition"][-1]["measurement"]["observed"]==1
    marks["CH_MILI"][1]=.1
    assert C.measured(p,"S01",marks) is None
    sh["opens"]="Mili stands behind Tara"
    assert "scale" not in R.context(p,"S01","local")["composition"]
    sh["opens"]="Mili stands alongside Tara"
    sh["cuts"][0]["angle"]="high angle"
    assert "scale" not in R.context(p,"S01","local")["composition"]
