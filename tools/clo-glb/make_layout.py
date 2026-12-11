"""Guarda el mapa de piezas (islas UV) del modelo base para encastrar moldes en PDF.

Uso:  python3 tools/clo-glb/make_layout.py modelo_sin_comprimir.glb tools/clo-glb/layouts/NOMBRE
(usar el GLB que sale de relayout_uv.py, antes de comprimirlo con meshopt)
"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glbio import load, accessor

src, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
j, binc = load(src)
pieces = []
for k, pr in enumerate(j['meshes'][0]['primitives']):
    mat = j['materials'][pr['material']]; pbr = mat.get('pbrMetallicRoughness', {})
    if 'baseColorTexture' not in pbr: continue
    t = pbr['baseColorTexture']['index']
    W, H = 2048, 2048
    uv = accessor(j, binc, pr['attributes']['TEXCOORD_0']).astype(np.float64)
    off = np.floor(uv.min(0)); uvp = (uv - off) * [W, H]
    cw, ch = int(np.ceil(uvp[:, 0].max())) + 2, int(np.ceil(uvp[:, 1].max())) + 2
    m = Image.new('1', (cw, ch), 0); d = ImageDraw.Draw(m)
    for tri in uvp[accessor(j, binc, pr['indices']).reshape(-1, 3)]:
        d.polygon([tuple(p) for p in tri], fill=1)
    f = f'piece{k:02d}.png'; m.save(os.path.join(out, f), optimize=True)
    pieces.append(dict(material=mat['name'], name=mat['name'].split('_')[0], tex=t, W=W, H=H, mask=f,
                       uv_scale=mat.get('extras', {}).get('uv_scale', 1.0)))
    print(pieces[-1]['name'], '-> textura', t)
json.dump(dict(pieces=pieces), open(os.path.join(out, 'layout.json'), 'w'), indent=1, ensure_ascii=False)
