"""Replay two archived A-surface catalogs against one shared section fixture, without CATIA."""
import hashlib
import json
import random
from pathlib import Path

from ai_cad.auto_selection import resolve
from ai_cad.guide_chain import match_edge

ROOT = Path(__file__).resolve().parents[2]


def replay():
    curves = json.loads((ROOT/'runs/section-catalog-20261210-002413/result.json').read_text('utf8'))['catalog']['section_curves']['candidates']
    records = json.loads((ROOT/'migration/v0214-delivery.json').read_text('utf8'))['candidate_generation']
    for record in records:
        data = (ROOT/record['source']).read_bytes()
        assert hashlib.sha256(data).hexdigest() == record['sha256']
        original = json.loads(data)
        variant = 'G3' if 'geometry-G3-' in record['source'] else 'G4'
        for reverse in (False,True):
            pool = list(original)
            sections = list(curves)
            if reverse:
                pool = [dict(e,samples_mm=sum([e['samples_mm'][i:i+3] for i in (6,3,0)],[])) for e in pool]
                random.Random(37).shuffle(pool)
                random.Random(39).shuffle(sections)
            result = resolve(pool,sections)
            guides = [match_edge(e,original) for group in result['guide_selections'].values() for e in group]
            assert guides == {'G3':[629,541,430,1544,232,257,1353,514,616],
                              'G4':[1225,499,391,1544,228,252,1362,474,1302]}[variant]
            for name, expected in [('middle',[104,1641]),('baffle',[244 if variant=='G3' else 240,75])]:
                group = result['spoke_selections'][name]
                assert [match_edge(e,original) for e in group['edges']] == expected
                assert [a['endpoint'] for a in group['anchor_endpoints']] == [int(reverse),int(not reverse)]
            assert [match_edge(e,curves) for e in result['section_selections'].values()] == [12,9,10,11,7,6,5,4,3,1]
            print(variant, 'reversed' if reverse else 'original',result['selection_review']['middle'])


if __name__ == '__main__':
    replay()
