#!/usr/bin/env python3
"""Convert FORCE 2020 LAS files to a compact, reproducible web dataset."""
from pathlib import Path
import argparse, json, math
import numpy as np

NULL = -999.25
KEEP = ("DEPT","DEPTH_MD","x_loc","y_loc","z_loc","GR","NPHI","RHOB","RDEP","DTC","DTS","FORCE_2020_LITHOFACIES_LITHOLOGY","FORCE_2020_LITHOFACIES_CONFIDENCE")

def parse(path):
    curves=[]; data=[]; section=""; well=path.stem
    for raw in path.read_text(errors="ignore").splitlines():
        s=raw.strip()
        if s.startswith("~"): section=s[1:].split()[0].lower(); continue
        if not s or s.startswith("#"): continue
        if section.startswith("well") and s.upper().startswith("WELL."):
            well=s.split(":",1)[0].split(".",1)[1].strip()
        elif section.startswith("curve"): curves.append(s.split(".",1)[0].strip())
        elif section.startswith("ascii"):
            try: data.append([float(x) for x in s.split()])
            except ValueError: pass
    a=np.asarray(data,float); idx={c:i for i,c in enumerate(curves)}
    return well,a,idx

def valid(v): return np.isfinite(v) & (v > -900)
def med(a, idx, name, mask):
    if name not in idx:return None
    v=a[mask,idx[name]]; v=v[valid(v)]
    return round(float(np.median(v)),4) if len(v) else None

def main():
    p=argparse.ArgumentParser(); p.add_argument("source"); p.add_argument("output"); p.add_argument("--bin",type=float,default=25.0); args=p.parse_args()
    points=[]; wells=[]
    for path in sorted(Path(args.source).glob("*.las")):
        well,a,idx=parse(path)
        if not len(a) or "DEPT" not in idx: continue
        depth=a[:,idx["DEPT"]]; ok=valid(depth)
        if not ok.any():continue
        lo,hi=float(depth[ok].min()),float(depth[ok].max()); count=0
        for top in np.arange(math.floor(lo/args.bin)*args.bin,hi,args.bin):
            mask=ok&(depth>=top)&(depth<top+args.bin)
            if mask.sum()<3:continue
            row={k:med(a,idx,k,mask) for k in KEEP if k!="DEPT"}
            row.update({"well_id":well,"top_m":round(float(top),2),"base_m":round(float(top+args.bin),2),"samples":int(mask.sum())})
            # Measured-log hydrocarbon indication: low GR + moderate NPHI + deep resistivity.
            gr=row.get("GR"); nphi=row.get("NPHI"); rdep=row.get("RDEP")
            if gr is not None and nphi is not None and rdep is not None:
                clean=max(0,min(1,(120-gr)/100)); phi=max(0,min(1,nphi/.32)); resist=max(0,min(1,math.log10(max(rdep,1))/2.2))
                row["hci_score"]=round(100*(clean**.35)*(phi**.30)*(resist**.35),2)
            else: row["hci_score"]=None
            points.append(row); count+=1
        x=med(a,idx,"x_loc",ok); y=med(a,idx,"y_loc",ok)
        wells.append({"well_id":well,"x":x,"y":y,"intervals":count,"depth_min_m":round(lo,2),"depth_max_m":round(hi,2)})
    payload={"dataset":"FORCE 2020 Well Logs","source":"Equinor FORCE 2020 LAS","mode":"MEASURED_WELL_DATA","bin_m":args.bin,"well_count":len(wells),"interval_count":len(points),"wells":wells,"intervals":points,"disclaimer":"Hydrocarbon indication from logs; not reserves or proof of movable hydrocarbons."}
    Path(args.output).parent.mkdir(parents=True,exist_ok=True); Path(args.output).write_text(json.dumps(payload,separators=(",",":")))
    print(f"{len(wells)} wells, {len(points)} intervals -> {args.output}")
if __name__=="__main__":main()
