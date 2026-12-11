from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.errors import AppError, NotFound
from ..db.models import Workflow, WorkflowExecution
from ..db.session import get_db
from ..jobs.manager import manager
from ..workflows import engine as W
from .common import to_dict

router = APIRouter(prefix="/workflows")


@router.get("/node-types")
def node_types():
    return {k: v for k, v in W.NODE_TYPES.items()}


@router.get("")
def list_wf(db: Session = Depends(get_db)):
    return [to_dict(w) for w in db.query(Workflow).order_by(Workflow.builtin.desc(), Workflow.id).all()]


class WfIn(BaseModel):
    name: str
    description: str = ""
    graph: dict


@router.post("/validate")
def validate(body: dict):
    return {"errors": W.validate_graph(body)}


@router.post("")
def create(body: WfIn, db: Session = Depends(get_db)):
    w = Workflow(name=body.name, description=body.description, graph=body.graph)
    db.add(w)
    db.flush()
    return {**to_dict(w), "errors": W.validate_graph(body.graph)}


@router.put("/{wid}")
def update(wid: int, body: WfIn, db: Session = Depends(get_db)):
    w = db.get(Workflow, wid)
    if not w:
        raise NotFound("Workflow")
    if w.builtin:
        raise AppError("Built-in templates are read-only. Duplicate it to edit.", 409)
    w.name, w.description, w.graph = body.name, body.description, body.graph
    return {**to_dict(w), "errors": W.validate_graph(body.graph)}


@router.post("/{wid}/duplicate")
def duplicate(wid: int, db: Session = Depends(get_db)):
    w = db.get(Workflow, wid)
    if not w:
        raise NotFound("Workflow")
    n = Workflow(name=f"{w.name} (copy)", description=w.description, graph=w.graph)
    db.add(n)
    db.flush()
    return to_dict(n)


@router.delete("/{wid}")
def delete(wid: int, db: Session = Depends(get_db)):
    w = db.get(Workflow, wid)
    if w and w.builtin:
        raise AppError("Built-in templates cannot be deleted", 409)
    if w:
        db.query(WorkflowExecution).filter(WorkflowExecution.workflow_id == wid).delete()
        db.delete(w)
    return {"ok": True}


class RunIn(BaseModel):
    project_id: int | None = None
    overrides: dict = {}  # node_id -> params overrides (e.g. asset_id, text)


@router.post("/{wid}/run")
def run(wid: int, body: RunIn, db: Session = Depends(get_db)):
    w = db.get(Workflow, wid)
    if not w:
        raise NotFound("Workflow")
    graph = {"nodes": [{**n, "params": {**(n.get("params") or {}), **body.overrides.get(n["id"], {})}} for n in w.graph["nodes"]], "edges": w.graph["edges"]}
    errs = W.validate_graph(graph)
    if errs:
        raise AppError("Fix the workflow before running: " + errs[0], 400, "invalid_workflow", {"errors": errs})
    ex = WorkflowExecution(workflow_id=wid, graph=graph, inputs={"project_id": body.project_id}, steps={}, status="queued")
    db.add(ex)
    db.flush()
    db.commit()
    ex.job_id = manager.submit("workflow.run", {"execution_id": ex.id}, f"Workflow: {w.name}", body.project_id)
    return to_dict(ex)


RECIPES = [
    {"id": "shorts", "workflow": "Long video → short clips", "label": "Long video → short clips", "blurb": "Transcribes, finds highlights and renders captioned vertical clips. You approve before anything is saved.", "needs": "asset", "node": "n1", "field": "asset_id", "input_label": "Video", "uses_ai": ["speech_recognition"]},
    {"id": "faceless", "workflow": "Topic → faceless video", "label": "Topic → faceless video", "blurb": "Script, voiceover, image and a finished video from one topic.", "needs": "text", "node": "n1", "field": "text", "input_label": "Topic", "uses_ai": ["instruction", "text_to_speech", "image_generation"]},
    {"id": "titles", "workflow": "Script → title & description pack", "label": "Script → title & description", "blurb": "Title options and a description from your script.", "needs": "text", "node": "n1", "field": "text", "input_label": "Script or notes", "uses_ai": ["instruction"]},
    {"id": "social", "workflow": "Article → social post pack", "label": "Article → social posts", "blurb": "A LinkedIn post, an X thread and a newsletter intro from one article.", "needs": "text", "node": "n1", "field": "text", "input_label": "Article or transcript", "uses_ai": ["instruction"]},
]


@router.get("/recipes")
def recipes(db: Session = Depends(get_db)):
    from ..db.models import ModelRecord

    have = {m.task for m in db.query(ModelRecord).filter(ModelRecord.status == "ready").all()}
    return [{**r, "missing": [t for t in r["uses_ai"] if t not in have]} for r in RECIPES]


class RecipeRun(BaseModel):
    value: str | int
    project_id: int | None = None


@router.post("/recipes/{rid}/run")
def run_recipe(rid: str, body: RecipeRun, db: Session = Depends(get_db)):
    r = next((x for x in RECIPES if x["id"] == rid), None)
    if not r:
        raise NotFound("Recipe")
    w = db.query(Workflow).filter(Workflow.name == r["workflow"], Workflow.builtin == True).first()  # noqa: E712
    if not w:
        raise NotFound("Workflow template")
    return run(w.id, RunIn(project_id=body.project_id, overrides={r["node"]: {r["field"]: body.value}}), db)


@router.get("/executions/all")
def executions(db: Session = Depends(get_db)):
    return [to_dict(e, ("graph",)) for e in db.query(WorkflowExecution).order_by(WorkflowExecution.id.desc()).limit(50).all()]


@router.get("/executions/{eid}")
def execution(eid: int, db: Session = Depends(get_db)):
    e = db.get(WorkflowExecution, eid)
    if not e:
        raise NotFound("Execution")
    return to_dict(e)


@router.post("/executions/{eid}/{action}")
def exec_action(eid: int, action: str, db: Session = Depends(get_db)):
    e = db.get(WorkflowExecution, eid)
    if not e:
        raise NotFound("Execution")
    if action == "approve":
        if e.status != "waiting_approval":
            raise AppError("Nothing is waiting for approval", 409)
        steps = dict(e.steps)
        steps[e.current] = {**steps[e.current], "status": "approved"}
        e.steps, e.status = steps, "queued"
    elif action in ("resume", "retry"):
        if e.status not in ("paused", "failed", "cancelled", "approved") and action == "resume":
            raise AppError("This run cannot be resumed", 409)
        steps = {k: v for k, v in (e.steps or {}).items() if v.get("status") in ("succeeded", "approved")}
        e.steps, e.status = steps, "queued"
    elif action == "reject":
        e.status = "cancelled"
        return to_dict(e)
    elif action == "pause":
        e.pause_requested = True
        return to_dict(e)
    elif action == "cancel":
        if e.job_id:
            manager.cancel(e.job_id)
        e.status = "cancelled"
        return to_dict(e)
    else:
        raise AppError("Unknown action", 400)
    db.commit()
    e.job_id = manager.submit("workflow.run", {"execution_id": e.id}, "Workflow (continue)", None)
    return to_dict(e)
