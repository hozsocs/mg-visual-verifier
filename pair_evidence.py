"""Pair exact public before/after evidence without WordPress access."""
import json
import os
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageChops, ImageStat

REPO = "hozsocs/mg-visual-verifier"
AUTO_WORKFLOW = 473199998
MANUAL_WORKFLOW = 470297319

def gh(*args):
    return subprocess.check_output(["gh", *args, "--repo", REPO], text=True, timeout=60)

def compare(before, after):
    a = json.loads((before/"receipt.json").read_text())
    b = json.loads((after/"receipt.json").read_text())
    expected = dict(b["job"], phase="before")
    if a.get("passed") is not True or b.get("passed") is not True or a.get("job") != expected:
        raise AssertionError("Before/after exact job or pass mismatch")
    for k in ("new_full","new_thumb"):
        if a["media"][k]["sha256"] != b["media"][k]["sha256"]:
            raise AssertionError("Published WebP changed between phases: "+k)
    for k in ("old_full","old_thumb","new_full","new_thumb"):
        if a["media"][k]["dimensions"] != b["media"][k]["dimensions"]:
            raise AssertionError("Media dimensions changed: "+k)
    if [v["caption"] for v in a["views"]] != [v["caption"] for v in b["views"]]:
        raise AssertionError("Rendered captions changed")
    result = {}
    for width in (1366,320):
        for kind in ("gallery","lightbox"):
            with Image.open(before/f"before-{width}-{kind}.png") as ai, Image.open(after/f"after-{width}-{kind}.png") as bi:
                if ai.size != bi.size:
                    raise AssertionError(f"Screenshot size changed: {width}-{kind}")
                diff = ImageChops.difference(ai.convert("RGB"), bi.convert("RGB"))
                stat = ImageStat.Stat(diff)
                mae = sum(stat.mean)/3
                rmse = (sum(x*x for x in stat.rms)/3)**.5
                if mae > 4 or rmse > 12:
                    raise AssertionError(f"Screenshot difference exceeds gate: {width}-{kind} {mae:.3f}/{rmse:.3f}")
                result[f"{width}-{kind}"] = {"mae":round(mae,5),"rmse":round(rmse,5),"dimensions":list(ai.size)}
    return result

def pair_after(after, watch):
    expected = dict(watch["job"], phase="before")
    runs=[]
    if watch.get("before_run"):
        runs.append((watch["before_run"],"public-gallery-evidence"))
    # Bounded search among recent successful automatic runs, newest first.
    # This never treats another slide's screenshot as proof.
    if not runs:
        listed=json.loads(gh("run","list","--workflow",str(AUTO_WORKFLOW),"--status","success","--limit","8","--json","databaseId"))
        runs.extend((r["databaseId"],"auto-public-gallery-evidence") for r in listed)
    faults=[]
    for run,name in runs:
        try:
            state=json.loads(gh("run","view",str(run),"--json","status,conclusion,workflowDatabaseId"))
            if state["status"]!="completed" or state["conclusion"]!="success" or state["workflowDatabaseId"] not in (AUTO_WORKFLOW,MANUAL_WORKFLOW):
                continue
            with tempfile.TemporaryDirectory() as td:
                gh("run","download",str(run),"--name",name,"--dir",td)
                for path in Path(td).rglob("receipt.json"):
                    try: receipt=json.loads(path.read_text())
                    except (OSError,ValueError): continue
                    if receipt.get("job")!=expected or receipt.get("passed") is not True: continue
                    # A matching receipt that fails the image gate is not bypassed by an older artifact.
                    return {"passed":True,"before_run":run,"before_artifact":name,"screenshots":compare(path.parent,after)}
        except AssertionError:
            raise
        except Exception as e:
            faults.append(type(e).__name__)
    raise AssertionError("No matching successful before artifact within bounded history"+(" ("+",".join(faults)+")" if faults else ""))
