"""Shot grammar data for the Plan scene planner and the continuity checks.

Adapted from Visual Skills by Serge Shima (https://github.com/smixs/visual-skills),
CC BY 4.0, https://creativecommons.org/licenses/by/4.0/ . Changes were made: the
shot-function taxonomy, the three-jobs rule, "one camera move per shot with a reason",
montage patterns, story arcs and rhythm ladders were rewritten here as data tables.
The 180/30-degree, size-jump and eyeline rules (cs_lint.py) are standard film grammar
written for this pack. Serge Shima does not endorse this pack.
"""

CREDIT = ("Shot grammar adapted from Visual Skills by Serge Shima "
          "(sergeshima.com, t.me/aimastersme, aimasters.me), github.com/smixs/visual-skills, "
          "CC BY 4.0. Changes: rewritten as rules and data for Continuity Studio.")
VERSION = "2.0"

# ---------------------------------------------------------------- vocabularies
# value: (label, plain hint for beginners, prompt phrase, ladder step)
SIZES = {
    "EWS": ("Extreme wide", "The place is big and people are tiny.", "extreme wide shot", 0),
    "WS": ("Wide", "Whole body and the space around it.", "wide shot", 1),
    "MWS": ("Medium wide", "From the knees up, with some room.", "medium wide shot", 2),
    "MS": ("Medium", "From the waist up.", "medium shot", 3),
    "MCU": ("Medium close-up", "Head and shoulders.", "medium close-up", 4),
    "CU": ("Close-up", "A face fills the frame.", "close-up", 5),
    "ECU": ("Extreme close-up", "Eyes, a mouth, one small thing.", "extreme close-up", 6),
    "INSERT": ("Insert", "A hand, an object or a detail, very close.", "insert close-up of a detail", 6),
}
ANGLES = {
    "eye": ("Eye level", "Camera at the height of the eyes. Neutral.", "eye level"),
    "high": ("High angle", "Looking down. The subject looks small.", "high angle, looking down"),
    "low": ("Low angle", "Looking up. The subject looks strong or in awe.", "low angle, looking up"),
    "top_down": ("Top-down", "Straight down from above, like a drone.", "top-down view from directly above"),
    "dutch": ("Tilted (dutch)", "The frame is tilted. Unease.", "tilted dutch angle"),
    "ots": ("Over the shoulder", "Behind one person, looking at another.", "over-the-shoulder"),
    "pov": ("Point of view", "We see through the character's eyes.", "point of view, through the character's eyes"),
    "profile": ("Profile", "Side view of the face.", "profile view"),
    "behind": ("From behind", "Behind the character, looking where they look.", "from behind the character"),
}
MOVES = {
    "static": ("Still camera", "The camera does not move.", "locked camera, no camera movement"),
    "push_in": ("Push in", "The camera moves closer. Attention grows.", "slow push-in toward the subject"),
    "pull_back": ("Pull back", "The camera moves away. Reveals or leaves.", "camera pulls back"),
    "track_lateral": ("Track sideways", "The camera moves beside the subject.", "lateral tracking shot alongside the subject"),
    "track_follow": ("Follow", "The camera follows behind or ahead.", "tracking shot following the subject"),
    "pan": ("Pan", "The camera turns left or right in place.", "slow pan"),
    "tilt_up": ("Tilt up", "The camera turns upward in place.", "tilt up"),
    "tilt_down": ("Tilt down", "The camera turns downward in place.", "tilt down"),
    "crane_up": ("Crane up", "The camera rises. A big reveal.", "crane shot rising upward"),
    "crane_down": ("Crane down", "The camera lowers into the scene.", "crane shot lowering down"),
    "aerial_glide": ("Drone glide", "A drone flies forward over the place.", "aerial drone glide forward"),
    "orbit": ("Orbit", "The camera circles the subject.", "slow orbit around the subject"),
    "handheld": ("Handheld", "Small shakes. Tension or closeness.", "handheld camera with slight shake"),
    "rack_focus": ("Focus shift", "Focus moves from one thing to another.", "rack focus"),
    "dolly_zoom": ("Dolly zoom", "Background stretches. Shock.", "dolly zoom"),
    "reveal_behind": ("Reveal from behind", "The camera slides out from behind something in front.", "camera slides out from behind a foreground object to reveal the subject"),
    "push_through": ("Push through", "The camera moves forward through mist, leaves or an opening.", "camera pushes forward through the opening"),
    "reverse_track": ("Lead (walk toward)", "The camera moves backward as the subject walks toward it.", "camera tracks backward as the subject walks toward it"),
    "custom": ("Custom", "Written by hand.", ""),
}
FUNCTIONS = {
    # value: (label, question it answers, colour, badge letter)
    "establish": ("Establish", "Where are we?", "#5b8def", "E"),
    "reveal": ("Reveal", "What appears?", "#2fb5a3", "R"),
    "power": ("Power", "Who is in control?", "#6f86a8", "P"),
    "pressure": ("Pressure", "What pushes on the hero?", "#e08a3c", "Pr"),
    "detail": ("Detail", "What should we notice?", "#c9a227", "D"),
    "reaction": ("Reaction", "What did it cost?", "#d4688e", "Re"),
    "shift": ("Shift", "What changed inside?", "#e0607a", "S"),
    "impact": ("Impact", "The decisive moment.", "#e05252", "I"),
    "aftermath": ("Aftermath", "What is left after?", "#7d8794", "A"),
    "exit": ("Exit", "The last image we keep.", "#4caf72", "X"),
}
JOBS = {
    "emotion": "changes the emotion",
    "action": "moves the action",
    "pressure": "raises the pressure",
}
SECONDARY_MOVES = {"pan", "tilt_up", "tilt_down", "rack_focus", "handheld"}
GAZES = ["", "frame_left", "frame_right", "camera", "up", "down", "none"]
SCREEN_DIRECTIONS = ["", "l_to_r", "r_to_l", "toward", "away", "none"]
CUTS = ["cut", "match cut", "continues", "dissolve 0.5s", "hold", "hold into end card"]

# text -> enum (longest first)
SIZE_WORDS = [("extreme wide", "EWS"), ("extreme long", "EWS"), ("establishing", "EWS"),
              ("extreme close", "ECU"), ("medium close", "MCU"), ("medium wide", "MWS"), ("medium long", "MWS"),
              ("insert", "INSERT"), ("macro", "INSERT"), ("close-up", "CU"), ("close up", "CU"),
              ("closeup", "CU"), ("medium", "MS"), ("wide", "WS"), ("long shot", "WS"), ("full shot", "WS")]
MOVE_WORDS = [("locked", "static"), ("static", "static"), ("still camera", "static"), ("no camera movement", "static"),
              ("push-in", "push_in"), ("push in", "push_in"), ("dolly-in", "push_in"), ("dolly in", "push_in"),
              ("pull-back", "pull_back"), ("pull back", "pull_back"), ("pulls back", "pull_back"), ("dolly-out", "pull_back"),
              ("dolly zoom", "dolly_zoom"), ("lateral tracking", "track_lateral"), ("tracks sideways", "track_lateral"), ("lateral", "track_lateral"), ("tracking", "track_follow"), ("follow", "track_follow"),
              ("crane up", "crane_up"), ("crane down", "crane_down"), ("crane", "crane_up"), ("drone", "aerial_glide"),
              ("aerial", "aerial_glide"), ("orbit", "orbit"), ("handheld", "handheld"), ("rack focus", "rack_focus"),
              ("tilt up", "tilt_up"), ("tilt down", "tilt_down"), ("tilts down", "tilt_down"), ("pan", "pan"), ("zoom", "push_in")]

# ---------------------------------------------------------------- scene templates
# Slot: key, function, job, size, angle, move, weight (rhythm), priority (lower = dropped first,
# 9 = never dropped), cut, texts. Text placeholders: {hero} {Hero} {object} {place} {light}.
TEMPLATES = {
    "discovery": {
        "label": "Discovery", "pattern": "Discovery: wide world, the hero stops, point of view, reaction, detail, payoff",
        "slots": [
            dict(key="world", function="establish", job="action", size="EWS", angle="high", move="aerial_glide", weight=1.4, priority=9,
                 title="{place_title} from above",
                 action="Seen from high above: {place} in {light}, mist between the trees. The camera glides forward and tilts down until a tiny figure, {hero}, appears walking on a path.",
                 camera_move="slow aerial drone glide forward, then tilt down to find {hero}",
                 move_reason="the camera finds {hero}: shows where we are and how small {pron} is",
                 beat="We learn the place and how small {hero} is in it.", emotion="calm wonder",
                 eye_trace="the tiny figure on the path"),
            dict(key="journey", function="establish", job="action", size="WS", angle="eye", move="track_lateral", weight=1.0, priority=3,
                 title="{Hero} walks",
                 action="Ground level. The camera moves sideways beside {hero} as {pron} walks; tree trunks pass in the foreground.",
                 camera_move="lateral tracking shot alongside {hero}",
                 move_reason="follows the walk: puts us on the journey with {hero}",
                 beat="We travel with {hero}.", emotion="curiosity", eye_trace="{hero} between the passing trunks"),
            dict(key="halt", function="reaction", job="pressure", size="MS", angle="eye", move="pull_back", weight=0.9, priority=6,
                 title="{Hero} stops",
                 action="{Hero} walks toward the camera as it moves back. {Pron} stops suddenly and {poss} eyes go wide. We do not see what {pron} sees yet.",
                 camera_move="camera pulls back in front of {hero}, stopping when {pron} stops",
                 move_reason="the walk drives it and it stops when {hero} stops: builds curiosity",
                 beat="{Hero} sees something we cannot see.", emotion="surprise", eye_trace="{poss} widening eyes",
                 gaze="frame_right"),
            dict(key="pov", function="reveal", job="action", size="MS", angle="pov", move="push_in", weight=1.0, priority=9,
                 title="What {pron} sees",
                 action="Through {poss} eyes: {object_a}, half hidden in {place}, covered in vines and fog. The camera creeps forward like a careful step.",
                 camera_move="slow push-in, like a careful step forward",
                 move_reason="{hero} looked, so the camera shows what {pron} saw",
                 beat="The discovery: {object_a}.", emotion="awe", eye_trace="{object} in the fog"),
            dict(key="face", function="shift", job="emotion", size="CU", angle="low", move="static", weight=0.8, priority=5,
                 title="{Hero}'s face",
                 action="Close on {hero}'s face, seen slightly from below. Light from {object} grows across {poss} skin. {Pron} swallows, then smiles.",
                 camera_move="locked camera, no camera movement",
                 move_reason="no move: the light changes, not the camera",
                 beat="Fear turns into wonder.", emotion="wonder", eye_trace="{poss} eyes, then the smile",
                 gaze="frame_right"),
            dict(key="detail", function="detail", job="action", size="INSERT", angle="eye", move="static", weight=0.5, priority=2,
                 title="The touch",
                 action="{Poss_cap} hand touches the carved surface of {object}; dust falls.",
                 camera_move="locked camera, no camera movement",
                 move_reason="no move: a small physical detail makes the moment real",
                 beat="The moment becomes real.", emotion="anticipation", eye_trace="the fingertips on the carving"),
            dict(key="payoff", function="impact", job="emotion", size="WS", angle="behind", move="crane_up", weight=1.4, priority=9,
                 title="{Object_title} opens", cut="hold",
                 action="From low behind {hero} the camera rises as {object} opens before {obj_pron}, light pouring out, until its full height is revealed.",
                 camera_move="crane shot rising upward from behind {hero}",
                 move_reason="the space changes as it opens: the payoff gets the biggest move",
                 beat="The payoff: the way in is open.", emotion="awe", eye_trace="the light pouring out",
                 final_image="{hero} small before {object}, light pouring out"),
        ],
    },
    "journey": {
        "label": "Journey", "pattern": "Causal chain: start, setback, push on, arrival",
        "slots": [
            dict(key="world", function="establish", job="action", size="EWS", angle="high", move="aerial_glide", weight=1.3, priority=9,
                 title="{place_title}", action="{Place_cap} in {light}. Far below, {hero} sets out.",
                 camera_move="slow aerial drone glide forward", move_reason="shows where the journey happens and how far it is",
                 beat="The place and the goal.", emotion="resolve", eye_trace="{hero} small in the frame"),
            dict(key="go", function="pressure", job="action", size="WS", angle="eye", move="track_follow", weight=1.0, priority=5,
                 title="{Hero} goes on", action="The camera follows {hero} as {pron} moves through {place}.",
                 camera_move="tracking shot following {hero}", move_reason="follows {hero}'s movement",
                 beat="{Hero} commits to the way.", emotion="determination", eye_trace="{hero}'s back and the path ahead"),
            dict(key="obstacle", function="pressure", job="pressure", size="MS", angle="low", move="static", weight=0.9, priority=7,
                 title="The way gets hard", action="{Hero} meets the hard part of the way and slows.",
                 camera_move="locked camera, no camera movement", move_reason="no move: the obstacle does the work",
                 beat="Something blocks the way.", emotion="strain", eye_trace="{hero}'s hands and feet"),
            dict(key="face", function="shift", job="emotion", size="CU", angle="eye", move="push_in", weight=0.8, priority=6,
                 title="{Hero} decides", action="Close on {hero}. {Pron} breathes, then sets {poss} jaw.",
                 camera_move="slow push-in toward {hero}'s face", move_reason="the decision lands: the camera leans in",
                 beat="{Hero} decides to go on.", emotion="resolve", eye_trace="{poss} eyes"),
            dict(key="arrive", function="exit", job="emotion", size="WS", angle="behind", move="crane_up", weight=1.3, priority=9,
                 title="Arrival", cut="hold", action="From behind {hero} the camera rises as {object} comes into view.",
                 camera_move="crane shot rising upward from behind {hero}", move_reason="the goal comes into view: the biggest move",
                 beat="{Hero} arrives.", emotion="relief", eye_trace="{object}", final_image="{hero} before {object}"),
        ],
    },
    "conflict": {
        "label": "Conflict", "pattern": "Escalation: threat, pressure, close call, impact, aftermath",
        "slots": [
            dict(key="world", function="establish", job="action", size="WS", angle="eye", move="static", weight=1.2, priority=9,
                 title="{place_title}", action="{Place_cap} in {light}. {Hero} on one side, {object} on the other.",
                 camera_move="locked camera, no camera movement", move_reason="no move: the geography must read clearly",
                 beat="Who is where.", emotion="tension", eye_trace="the gap between them"),
            dict(key="threat", function="power", job="pressure", size="MS", angle="low", move="push_in", weight=0.9, priority=7,
                 title="The threat", action="{Object_cap} moves closer.", camera_move="slow push-in",
                 move_reason="the threat grows: the camera tightens", beat="The opponent takes control.", emotion="fear",
                 eye_trace="{object}"),
            dict(key="face", function="reaction", job="emotion", size="CU", angle="eye", move="handheld", weight=0.7, priority=6,
                 title="{Hero} reacts", action="Close on {hero}. {Pron} breathes fast.", camera_move="handheld camera with slight shake",
                 move_reason="the shake carries {hero}'s fear", beat="It costs {obj_pron}.", emotion="fear", eye_trace="{poss} eyes",
                 gaze="frame_left"),
            dict(key="impact", function="impact", job="action", size="MWS", angle="eye", move="static", weight=0.8, priority=9,
                 title="The clash", action="{Hero} acts. The decisive moment.", camera_move="locked camera, no camera movement",
                 move_reason="no move: let the action be seen", beat="The decisive moment.", emotion="shock", eye_trace="the point of contact"),
            dict(key="after", function="aftermath", job="emotion", size="WS", angle="high", move="pull_back", weight=1.2, priority=8,
                 title="After", cut="hold", action="Stillness after. {Hero} stands in {place}.", camera_move="camera pulls back slowly",
                 move_reason="leaves {hero} alone with what happened", beat="What is left.", emotion="exhaustion",
                 eye_trace="{hero}", final_image="{hero} alone in {place}"),
        ],
    },
    "peak": {
        "label": "One moment", "pattern": "One peak: short context, the moment, the residue",
        "slots": [
            dict(key="world", function="establish", job="action", size="WS", angle="eye", move="static", weight=1.0, priority=9,
                 title="{place_title}", action="{Place_cap} in {light}. {Hero} waits.", camera_move="locked camera, no camera movement",
                 move_reason="no move: just enough context", beat="Where and who.", emotion="anticipation", eye_trace="{hero}"),
            dict(key="face", function="shift", job="emotion", size="CU", angle="eye", move="push_in", weight=0.9, priority=6,
                 title="{Hero} before it", action="Close on {hero} just before the moment.", camera_move="slow push-in toward {hero}'s face",
                 move_reason="the moment approaches: the camera leans in", beat="The breath before.", emotion="tension", eye_trace="{poss} eyes"),
            dict(key="moment", function="impact", job="emotion", size="MS", angle="eye", move="static", weight=1.0, priority=9,
                 title="The moment", action="{Hero} and {object}: the moment happens.", camera_move="locked camera, no camera movement",
                 move_reason="no move: the moment carries itself", beat="The peak.", emotion="joy", eye_trace="{hero}"),
            dict(key="after", function="exit", job="emotion", size="WS", angle="eye", move="pull_back", weight=1.4, priority=9,
                 title="After", cut="hold", action="The camera moves back and lets {hero} stay in {place}.", camera_move="camera pulls back slowly",
                 move_reason="leaves the moment to breathe", beat="The residue.", emotion="peace", eye_trace="{hero}",
                 final_image="{hero} in {place}, still"),
        ],
    },
    "hook": {
        "label": "Teaser", "pattern": "Hook and open end: hook, fragment, a question left standing",
        "slots": [
            dict(key="hook", function="detail", job="pressure", size="ECU", angle="eye", move="static", weight=0.7, priority=9,
                 title="The hook", action="A detail of {object}, very close. Something is wrong or strange.", camera_move="locked camera, no camera movement",
                 move_reason="no move: the detail is the question", beat="A question.", emotion="intrigue", eye_trace="the detail"),
            dict(key="world", function="establish", job="action", size="WS", angle="high", move="aerial_glide", weight=1.2, priority=7,
                 title="{place_title}", action="{Place_cap} in {light}. {Hero} is there.", camera_move="slow aerial drone glide forward",
                 move_reason="shows where the question lives", beat="Where we are.", emotion="unease", eye_trace="{hero}"),
            dict(key="face", function="reaction", job="emotion", size="CU", angle="eye", move="push_in", weight=0.9, priority=8,
                 title="{Hero} notices", action="Close on {hero}. {Pron} notices {object}.", camera_move="slow push-in toward {hero}'s face",
                 move_reason="attention sharpens", beat="{Hero} is drawn in.", emotion="curiosity", eye_trace="{poss} eyes", gaze="frame_right"),
            dict(key="open", function="exit", job="pressure", size="MS", angle="pov", move="push_in", weight=1.2, priority=9,
                 title="Open end", cut="hold", action="Through {poss} eyes: {object}. Cut before we understand it.", camera_move="slow push-in",
                 move_reason="{hero} looks, the camera shows a part, never all", beat="The question stays open.", emotion="suspense",
                 eye_trace="{object}", final_image="{object}, half seen"),
        ],
    },
}

ARC_SIGNALS = [
    ("hook", ["teaser", "part one", "to be continued", "mystery"]),
    ("conflict", ["fight", "fights", "escape", "escapes", "chase", "chases", "attack", "attacks", "battle", "race", "races", "versus", "against", "defeat", "defeats"]),
    ("discovery", ["find", "finds", "found", "discover", "discovers", "discovered", "see", "sees", "notice", "notices", "uncover", "uncovers", "stumble", "stumbles", "spot", "spots", "meets"]),
    ("peak", ["goodbye", "farewell", "wins", "vow", "vows", "finishes", "last", "kiss", "kisses", "born"]),
    ("journey", ["go", "goes", "walk", "walks", "search", "searches", "travel", "travels", "climb", "climbs", "carry", "carries", "deliver", "delivers", "journey", "returns"]),
]
DEFAULT_ARC = "journey"


def vocab():
    """Everything the UI needs, as plain JSON."""
    return {
        "sizes": [{"value": k, "label": v[0], "hint": v[1], "phrase": v[2], "step": v[3]} for k, v in SIZES.items()],
        "angles": [{"value": k, "label": v[0], "hint": v[1], "phrase": v[2]} for k, v in ANGLES.items()],
        "moves": [{"value": k, "label": v[0], "hint": v[1], "phrase": v[2]} for k, v in MOVES.items()],
        "functions": [{"value": k, "label": v[0], "question": v[1], "colour": v[2], "badge": v[3]} for k, v in FUNCTIONS.items()],
        "jobs": [{"value": k, "label": v} for k, v in JOBS.items()],
        "gazes": GAZES, "screen_directions": SCREEN_DIRECTIONS, "cuts": CUTS,
        "templates": [{"value": k, "label": t["label"], "pattern": t["pattern"], "slots": len(t["slots"])} for k, t in TEMPLATES.items()],
        "credit": CREDIT, "version": VERSION,
        "prompting": _prompting_vocab(),
    }


def _prompting_vocab():
    try:
        from . import cs_prompting as PR
    except ImportError:
        import cs_prompting as PR
    return PR.vocab()
