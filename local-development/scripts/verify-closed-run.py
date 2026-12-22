#!/usr/bin/env python3
"""Verify exported RKScaleLarge diagnostics including closed cache acceptance."""
import argparse,importlib.util,json,pathlib,sys
HERE=pathlib.Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("verify",HERE/"verify-build.py");v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
def verify(report_path,journal_path,case):
    report=v.load_report(report_path)
    journal=v.journal.read_journal(journal_path,include_object_deltas=True)
    result=v.inspect(report,journal,case)
    errors=list(result["errors"])
    closed=report.get("closed_preprocess")
    # Known fixture: 378 local-only lexical candidates, 9 SDK/STL units.
    if not isinstance(closed,dict) or not v.reported_true(closed.get("enabled")):errors.append("closed preprocess mode not active")
    else:
        expected={"large-cold":(0,378), "large-warm":(378,0), "large-header-change":(258,120)}[case]
        for field,value in (("eligible",378),("hits",expected[0]),("misses",expected[1]),("bypassed",9),
                            ("sample_mismatches",0),("reference_mismatches",0),("trace_rejected",0),
                            ("driver_fallbacks",0),("store_failures",0),("input_changes",0)):
            if not v.count(closed.get(field)) or closed[field]!=value:errors.append(f"expected {field}={value}, observed {closed.get(field)}")
        if expected[0]>0 and (not v.count(closed.get("sample_checks")) or closed["sample_checks"]<1):errors.append("no live reference comparison")
    return {"accepted":not errors,"functional_build_accepted":result["accepted"],"errors":errors,
            "case":case,"seconds":report.get("seconds"),"closed_preprocess":closed,"signed_launch_verified":False}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("report",type=pathlib.Path);p.add_argument("journal",type=pathlib.Path)
    p.add_argument("--case",choices=["large-cold","large-warm","large-header-change"],default="large-warm");a=p.parse_args()
    try:
        r=verify(a.report,a.journal,a.case);print(json.dumps(r,indent=2));return 0 if r["accepted"] else 2
    except (OSError,ValueError,TypeError,KeyError,RecursionError) as e:
        print("Closed cache verification refused: "+str(e),file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
