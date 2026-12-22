#!/usr/bin/env python3
"""Compare independently labelled, completed runs; no build execution."""
import argparse
import importlib.util
import json
import math
import pathlib
import statistics
import sys
import uuid

HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("verify",HERE/"verify-build.py")
verify=importlib.util.module_from_spec(spec);spec.loader.exec_module(verify)

def metric(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0

def compare(items):
    if not 1<=len(items)<=40: raise ValueError("supply 1–40 labelled reports")
    identity=None; seen=set(); groups={}
    for label,path in items:
        if not label or len(label)>64 or not label.isascii():raise ValueError("invalid run label")
        d=verify.load_report(path)
        if d.get("status")!="passed_project_build":raise ValueError("expected completed project build")
        manifest=d.get("manifest")
        if not isinstance(manifest,dict):raise ValueError("missing manifest")
        run=d.get("run_id")
        if not isinstance(run,str):raise ValueError("missing run ID")
        run=str(uuid.UUID(run))
        if run in seen:raise ValueError("duplicate run")
        seen.add(run)
        ident=(manifest,d.get("app_build"),d.get("compiler"),d.get("sdk"),d.get("os"))
        if identity is None:identity=ident
        if ident!=identity:raise ValueError("manifest or toolchain differs between runs")
        if not metric(d.get("seconds")):raise ValueError("missing valid wall time")
        counts=[d.get(k) for k in ("cache_hits","cache_misses","translation_units")]
        if not all(type(v) is int and v>=0 for v in counts) or sum(counts[:2])!=counts[2] or d.get("completed_translation_units")!=counts[2]:
            raise ValueError("inconsistent translation-unit counters")
        steps=d.get("steps")
        if not isinstance(steps,list) or not steps or not all(isinstance(s,dict) and s.get("status")=="passed" and type(s.get("exit_code")) is int and s["exit_code"]==0 and metric(s.get("seconds")) for s in steps):
            raise ValueError("invalid or unsuccessful stage")
        row={"seconds":d["seconds"],"cache_hits":counts[0],"cache_misses":counts[1]}
        for k in ("cpu_seconds","archive_cache_hits","archive_cache_misses","archive_cache_bypasses","dependency_units_captured","dependency_units_unavailable","minimum_sample_available_memory_bytes","peak_sample_physical_footprint_bytes","peak_sample_resident_bytes","maximum_sample_thermal_state","read_batch_count","read_batch_jobs","read_batch_parallel_jobs","read_batch_max_workers","static_library_read_seconds","archive_member_hash_seconds","stage_samples","stage_telemetry_seconds","progress_notifications","outside_stage_seconds"):
            if metric(d.get(k)):row[k]=d[k]
        audit=d.get("preprocess_audit",{})
        if not isinstance(audit,dict):raise ValueError("invalid preprocess audit")
        for k in ("new","fingerprint_changed","same_fingerprint_same_output","same_fingerprint_different_output","unavailable","output_changed","local_bytes_hashed"):
            if metric(audit.get(k)):row["audit_"+k]=audit[k]
        closed=d.get("closed_preprocess",{})
        if not isinstance(closed,dict):raise ValueError("invalid closed preprocessing metrics")
        for k in ("enabled","eligible","hits","misses","bypassed","writes","sample_checks","sample_mismatches","cold_reference_checks","reference_mismatches","driver_fallbacks","signature_seconds","signature_bytes"):
            if metric(closed.get(k)):row["closed_"+k]=closed[k]
        phase=d.get("phase_seconds",{})
        if not isinstance(phase,dict):raise ValueError("invalid phase metrics")
        for k in ("preprocess","object","archive","link","package","other"):
            if metric(phase.get(k)):row["phase_"+k]=phase[k]
        groups.setdefault(label,[]).append(row)
    result={}
    for label,rows in groups.items():
        keys=set.intersection(*(set(r) for r in rows))
        result[label]={"runs":len(rows),"median":{k:statistics.median(r[k] for r in rows) for k in sorted(keys)},
             "wall_min":min(r["seconds"] for r in rows),"wall_max":max(r["seconds"] for r in rows)}
    return {"schema":1,"project":identity[0].get("name"),"app_build":identity[1],"groups":result,
        "limitations":["User labels describe conditions; source bytes and device conditions are not independently verified.",
        "Same manifest/toolchain metadata is required, not proof of identical input content or hardware.",
        "Report-only comparison does not verify journal, artifact or signed execution."]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",action="append",required=True,metavar="LABEL=REPORT")
    a=p.parse_args()
    try:
        items=[]
        for spec in a.run:
            label,sep,path=spec.partition("=")
            if not sep or not path:raise ValueError("expected LABEL=REPORT")
            items.append((label,path))
        print(json.dumps(compare(items),indent=2,allow_nan=False))
        return 0
    except (OSError,ValueError,TypeError,KeyError,OverflowError) as e:
        print(f"Benchmark refused: {e}",file=sys.stderr)
        return 2
if __name__=="__main__":raise SystemExit(main())
