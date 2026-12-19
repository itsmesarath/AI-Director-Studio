"""Film-local, feedback-driven choice of bounded director instructions."""
from collections import Counter
import re
import secrets
import threading
import time
from pathlib import Path
from . import project as P, learning, agent_recovery, critic_learning as CL, sequence as SQ
from .automatic_review import _read, _write

# Only developer-authored instructions can be promoted. A vote cannot store text or a tool call.
GUIDES={key:(label,guide) for key,(label,guide,_) in agent_recovery.CHECKS.items()}
GUIDES.update({
    "story":("Story and continuity","Trace the requested beat through the named shots. Check each actor and prop against the film records. Identify any missing evidence."),
    "intent":("Tool selection","Distinguish a request for advice from a request for action. Select a registered tool for explicit actions. Never claim an operation has completed without a result."),
    "visual":("Frame inspection","Check one visible attribute at a time against the selected reference. Distinguish the left of the frame from the subject’s left. Report uncertainty when hidden."),
    "brief":("Creative brief","Keep the requested duration, mood and constraints. Give the film one clear visual turning point and a closing image that resolves it.")
})


def category(p,b):
    if not p["shots"]:
        return "brief"
    text=str(b.get("message",""))
    for key in ("wardrobe","props","hands","scale","camera"):
        if re.search(r"\b(?:"+agent_recovery.CHECKS[key][2]+r")s?\b",text,re.I):
            return key
    if "issue" in b or "inspect" in b:
        return "visual"
    if re.search(r"\b(open|start|show|render|produce|audit|export|check|generate|edit|repair|fix)\b",text,re.I):
        return "intent"
    return "story"


def strategy(rows):
    """Probe the focused guide after a miss. Keep it only while ratings support it."""
    count=Counter((k,v) for k,v in rows)
    def rate(k):
        good=count[k,True]
        return (good+1)/(good+count[k,False]+2)
    if rows and rows[-1]==["focused",False]:
        return "standard"
    if rows and rows[-1]==["standard",False]:
        return "focused"
    return "focused" if rate("focused")>rate("standard") else "standard"


class DirectorLearning:
    def __init__(self,root):
        self.root=root
        self.lock=threading.RLock()
        self.pending={}

    def state(self,p):
        path=Path(P.folder(self.root,p["name"]))/"director-learning.json"
        data=_read(path)
        if data.get("created")!=p["created"]:
            data=dict(created=p["created"])
        votes=data.get("votes",{})
        clean={}
        for k in GUIDES:
            rows=votes.get(k,[]) if isinstance(votes,dict) else []
            clean[k]=[r for r in rows if isinstance(r,list) and len(r)==2 and
                      r[0] in ("standard","focused") and type(r[1]) is bool][-20:] if isinstance(rows,list) else []
        return path,dict(created=p["created"],paused=data.get("paused") is True,votes=clean,
                         critic=CL.active(p,data.get("critic",[])))

    def report(self,p):
        with self.lock:
            _,data=self.state(p)
            items=[]
            for key,rows in data["votes"].items():
                if not rows:
                    continue
                label,guide=GUIDES[key]
                items.append(dict(label=label,guide=guide,mode=strategy(rows),
                    scores={k:[sum(1 for m,v in rows if m==k and v),sum(1 for m,v in rows if m==k)]
                            for k in ("standard","focused")}))
            return dict(paused=data["paused"],film_paused=learning.paused(p),items=items,
                        shared=[focus.capitalize()+" · "+CL.REASONS[k][0] for focus,counts in CL.defaults(self.root).items() for k in counts],
                        critic=[dict(shot=m["shot"],n=m["n"],choice=m["action"],trait=m["reason"],reason=CL.REASONS[m["reason"]][0])
                                for m in data["critic"]])

    def prepare(self,p,b):
        with self.lock:
            _,data=self.state(p)
            if data["paused"] or learning.paused(p):
                return None
            key=category(p,b)
            mode=strategy(data["votes"][key])
            return dict(key=key,mode=mode,label=GUIDES[key][0],
                        extra=GUIDES[key][1] if mode=="focused" else "")

    def receipt(self,p,choice):
        with self.lock:
            token=secrets.token_urlsafe(20)
            self.pending[token]=(time.monotonic()+3600,p["name"],p["created"],p["rev"],choice)
            if len(self.pending)>256:
                self.pending.pop(next(iter(self.pending)))
            return dict(token=token,label=choice["label"],mode=choice["mode"])

    def critic_receipt(self,p,proposal):
        card=proposal["critic"]
        if card["memory"]["paused"]:
            return
        snapshot=dict(label="Visual critic",mode="critic",focus=card["focus"],item=card["item"],
                      shot=proposal["shot"],design=SQ.approved(p["library"][card["item"]])["sha256"],
                      versions={r["n"]:r["sha256"] for r in card["rows"]})
        card["token"]=self.receipt(p,snapshot)["token"]

    def update(self,p,b):
        with self.lock:
            if b.get("rev")!=p["rev"]:
                raise P.Conflict("The film changed. Reopen Ask Director.")
            path,data=self.state(p)
            op=b.get("operation")
            if op in ("save_priorities","clear_priorities"):
                if op=="save_priorities" and (not data["critic"] or data["paused"] or learning.paused(p)):
                    raise ValueError("Resume learning and rate a visual trait in this film first.")
                CL.save_defaults(self.root,data["critic"] if op=="save_priorities" else [])
                return self.report(p)
            if op in ("pause","resume","forget","forget_critic"):
                if op in ("forget","forget_critic"):
                    data["critic"]=[]
                if op=="forget":
                    data["votes"]={}
                elif op!="forget_critic":
                    data["paused"]=op=="pause"
                self.pending={t:r for t,r in self.pending.items() if r[1:3]!=(p["name"],p["created"])}
            elif op in ("rate","critic"):
                receipt=self.pending.get(b.get("token")) if isinstance(b.get("token"),str) else None
                if (not receipt or receipt[0]<time.monotonic() or receipt[1:4]!=(p["name"],p["created"],p["rev"])
                        or data["paused"] or learning.paused(p)
                        or (receipt[-1]["mode"]=="critic")!=(op=="critic")
                        or (op=="rate" and type(b.get("helpful")) is not bool)):
                    raise ValueError("This rating expired or learning is paused. Ask again for a new answer.")
                choice=receipt[-1]
                if op=="critic":
                    data["critic"]=CL.update(self.root,p,data["critic"],choice,b)
                else:
                    key=choice["key"]
                    data["votes"][key]=(data["votes"][key]+[[choice["mode"],b["helpful"]]])[-20:]
            else:
                raise ValueError("Choose a learning action.")
            _write(path,data)
            if op=="rate":
                del self.pending[b["token"]]
            return self.report(p)
