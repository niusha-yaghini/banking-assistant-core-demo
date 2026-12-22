"""Compare exported run traces offline. No DB, model or payment calls.
Usage: python -m scripts.evaluate_v3 run1.json run2.json
Use comparable fixture/model/hardware/settings; run completion is NOT correctness.
"""
import argparse
import json
from pathlib import Path
from app.v3.application.observability.evaluation import summarize, compare
from app.v3.application.interactions.service import _strict_json


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('traces',nargs='+',type=Path)
    args=parser.parse_args()
    if len(args.traces)>100: parser.error('Maximum 100 traces')
    try:
        samples=[]
        for file in args.traces:
            if file.stat().st_size>16_500_000: raise ValueError('Oversize trace')
            with file.open('rb') as f: data=_strict_json(f.read(16_500_001))
            if data.get('schema_version')!=1 or data.get('scope')!='run' or not isinstance(data.get('events'),list) or len(data['events'])>1000:
                raise ValueError('Expected bounded run trace')
            run_id=data['run']['run_id']
            if any(e.get('run_id')!=run_id for e in data['events']): raise ValueError('Mixed runs')
            samples.append(summarize(data['events']))
        print(json.dumps({'summary':compare(samples),'samples':samples},indent=2))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
        parser.exit(2,'Invalid or inaccessible trace; no content emitted.\n')

if __name__=='__main__': main()
