import json, sys, os, re
# usage: summarize.py run_dir...
def g(m,k): return m.get(k)
print("run,period,tt_setup_ws,ss_setup_ws,ff_setup_ws,tt_hold_ws,ss_hold_ws,ff_hold_ws,min_hold_ws_all,setup_vio,hold_vio,slew_vio_ss,magic_drc,klayout_drc,lvs_err,stdcell_area,stdcell_count,synth_area,synth_cells,util")
for r in sys.argv[1:]:
    mf=os.path.join(r,'final','metrics.json')
    if not os.path.exists(mf): print(r,"(no final metrics)"); continue
    m=json.load(open(mf)); c=json.load(open(os.path.join(r,'resolved.json')))
    st=[d for d in os.listdir(r) if d.endswith('yosys-synthesis')][0]
    rpt=open(os.path.join(r,st,'reports','stat.rpt')).read()
    sa=re.search(r"Chip area for module .*?: ([\d.]+)",rpt).group(1)
    sc=re.search(r"^\s+(\d+)\s+\S+\s+cells$",rpt,re.M).group(1)
    C=lambda k,cor: m.get(f"{k}__corner:{cor}")
    print(",".join(str(x) for x in [os.path.basename(r),c['CLOCK_PERIOD'],
      round(C('timing__setup__ws','nom_tt_025C_1v80'),3),round(C('timing__setup__ws','nom_ss_100C_1v60'),3),round(C('timing__setup__ws','nom_ff_n40C_1v95'),3),
      round(C('timing__hold__ws','nom_tt_025C_1v80'),3),round(C('timing__hold__ws','nom_ss_100C_1v60'),3),round(C('timing__hold__ws','nom_ff_n40C_1v95'),3),
      round(m['timing__hold__ws'],3),m['timing__setup_vio__count'],m['timing__hold_vio__count'],C('design__max_slew_violation__count','nom_ss_100C_1v60'),
      m.get('magic__drc_error__count'),m.get('klayout__drc_error__count'),m.get('design__lvs_error__count'),
      m['design__instance__area__stdcell'],m['design__instance__count__stdcell'],sa,sc,round(m['design__instance__utilization'],3)]))
