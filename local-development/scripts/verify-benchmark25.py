#!/usr/bin/env python3
"""Check completed eight-run benchmark summary and the exported final-stage journal."""
import argparse, importlib.util, json, math, pathlib, statistics, sys
HERE=pathlib.Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("verify",HERE/"verify-build.py");v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
MODES=("off","on","off","on","on","off","off","on")
def summary(report):
    b=report.get("benchmark_suite")
    if not isinstance(b,dict) or b.get("state")!="complete" or b.get("reason")!="":raise ValueError("benchmark not complete")
    rows=b.get("rows")
    if not isinstance(rows,list) or len(rows)!=8:raise ValueError("expected eight runs")
    ids=set();scope=report.get("comparison_scope");digest=report.get("ipa_sha256")
    if not v.valid_hash(scope) or not v.valid_hash(digest):raise ValueError("missing output or scope hash")
    for i,r in enumerate(rows):
        if not isinstance(r,dict) or r.get("mode")!=MODES[i] or r.get("warmup") not in (0,1) or bool(r["warmup"])!=(i<2) or not v.reported_true(r.get("valid")):
            raise ValueError(f"invalid benchmark row {i}")
        seconds=r.get("seconds");ident=r.get("run_id")
        if not v.nonnegative(seconds) or seconds<=0 or not isinstance(ident,str) or not ident or ident in ids:raise ValueError("invalid run timing or duplicate ID")
        ids.add(ident)
        if r.get("scope")!=scope or r.get("ipa_sha256")!=digest:raise ValueError("scope or IPA hash changed")
    if rows[-1]["run_id"]!=report.get("run_id") or rows[-1]["seconds"]!=report.get("seconds"):raise ValueError("final row differs from report")
    med={m:statistics.median(r["seconds"] for r in rows[2:] if r["mode"]==m) for m in ("off","on")}
    for m in med:
        if b.get(m+"_count")!=3 or not math.isclose(b.get(m+"_median",0),med[m],rel_tol=1e-12):raise ValueError("wrong median or count")
    advice="prefer on" if med["on"]<med["off"]*.95 else "prefer off" if med["on"]>med["off"]*1.05 else "within 5%"
    if b.get("advice")!=advice:raise ValueError("wrong benchmark advice")
    return {"runs":8,"off_median":med["off"],"on_median":med["on"],"advice":advice,"identical_output":True}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("report",type=pathlib.Path);p.add_argument("journal",type=pathlib.Path);p.add_argument("--case",choices=("large-warm","xl-warm"),required=True);a=p.parse_args()
    try:
        r=v.load_report(a.report);j=v.journal.read_journal(a.journal,include_object_deltas=True)
        result=v.inspect(r,j,a.case)
        if not result["accepted"]:raise ValueError("; ".join(result["errors"]))
        print(json.dumps({"accepted":True,**summary(r),"signed_launch_verified":False,"journal_coverage":"final run only"},indent=2));return 0
    except (ValueError,OSError,TypeError,KeyError,RecursionError) as e:
        print("Benchmark verification refused: "+str(e),file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
