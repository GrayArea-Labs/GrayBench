#!/usr/bin/env bash
# lane.sh VIEW SUITE : run one campaign; step past 'unsupported' stops; then after-check, summary, verify.
n=$1; s=$2
cd "$(dirname "$0")/../../gb151/engine"
R=../../runs/x151; C=../../GrayBench/data/datasets
G() { uv run --locked --extra dataset --extra qiskit python -m graybench.cli "$@"; }
id=$(python -c "import json;print(json.load(open('$R/$n-run.json'))['run_id'])")
echo "[$(date +%T)] START $n $id"
for try in $(seq 1 400); do
  G campaign-run $R/$n.sqlite $id $C > $R/$n-campaign.json 2>>$R/$n-campaign.err
  st=$(python -c "import json;d=json.load(open('$R/$n-campaign.json'));print(d.get('state'),d.get('reason'))" 2>/dev/null)
  echo "[$(date +%T)] $n run $try -> $st"
  case "$st" in
    *sentinel_after_pending*|complete*) break;;
    *unresolved_delivery*|*retry_exhausted*) echo LOCKED; exit 3;;
    *unsupported*|*infrastructure_error*)
      for k in $(seq 1 400); do
        G campaign-step $R/$n.sqlite $id $C > $R/$n-step.json 2>>$R/$n-campaign.err
        ss=$(python -c "import json;d=json.load(open('$R/$n-step.json'));print(d.get('state'),d.get('reason'),d.get('action'))" 2>/dev/null)
        echo "  [$(date +%T)] step $k: $ss"
        case "$ss" in *unresolved_delivery*) echo LOCKED; exit 3;; esac
        case "$ss" in *sentinel_after_pending*|complete*|*None\ None\ None*) break;; esac
      done; break;;
    *) sleep 15;;
  esac
done
G sentinel-check $R/$n.sqlite $id $C $R/controls-$s.json --phase after > $R/$n-after.json 2>&1
echo "[$(date +%T)] $n after: $(grep -o '"state": "[a-z_]*"' $R/$n-after.json | head -1)"
G summary $R/$n.sqlite $id > $R/$n-summary.json 2>&1
G verify-ledger $R/$n.sqlite > $R/$n-verify.json 2>&1
echo "[$(date +%T)] DONE $n"
