"""Quita las líneas blancas en las costuras de un GLB exportado de CLO3D.

CLO hornea cada pieza con un contorno blanco pegado al borde; al renderizar, la
placa de video mezcla esos píxeles y aparecen líneas blancas en las costuras.
Este script rasteriza las islas UV de cada tela, recorta `--erode` px del borde
y rellena todo lo de afuera con el color más cercano del diseño (en las tres
texturas de cada material: color, normal y metallic-roughness).

Uso:  python3 tools/clo-glb/fix_seams.py entrada.glb salida.glb [--erode 4]
"""
import argparse, io, os, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glbio import load, save, accessor

ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('dst'); ap.add_argument('--erode', type=int, default=4)
args = ap.parse_args()
j, binc = load(args.src)

def image_of(ti):
    img = j['images'][j['textures'][ti]['source']]
    bvi = img['bufferView']; bv = j['bufferViews'][bvi]; s = bv.get('byteOffset', 0)
    return bvi, Image.open(io.BytesIO(binc[s:s + bv['byteLength']]))

# material -> (base, normal, metallicRoughness); primitives grouped by base texture
groups, prims = {}, {}
for m in j['meshes']:
    for pr in m['primitives']:
        mat = j['materials'][pr['material']]; pbr = mat.get('pbrMetallicRoughness', {})
        if 'baseColorTexture' not in pbr: continue
        t = pbr['baseColorTexture']['index']
        groups[t] = [t] + [x for x in (mat.get('normalTexture', {}).get('index'),
                                       pbr.get('metallicRoughnessTexture', {}).get('index')) if x is not None]
        prims.setdefault(t, []).append(pr)

replace = {}
for t, texs in groups.items():
    W, H = image_of(t)[1].size
    canvas = Image.new('L', (W, H), 0); d = ImageDraw.Draw(canvas)
    for pr in prims[t]:
        uv = accessor(j, binc, pr['attributes']['TEXCOORD_0']).astype(np.float64)
        tris = uv[accessor(j, binc, pr['indices']).reshape(-1, 3)]
        tris = (tris - np.floor(tris.min(axis=1, keepdims=True))) * [W, H]  # UVs repiten (wrap)
        for tri in tris:
            for dx in (0, -W):
                for dy in (0, -H):
                    d.polygon([(x + dx, y + dy) for x, y in tri], fill=255)
    inner = ndimage.binary_erosion(np.array(canvas) > 0, iterations=args.erode)
    _, (iy, ix) = ndimage.distance_transform_edt(~inner, return_indices=True)
    fill = ~inner
    for ti in texs:
        bvi, im = image_of(ti); mode = im.mode
        a = np.array(im.convert('RGBA')); a[fill] = a[iy[fill], ix[fill]]; a[..., 3] = 255
        out = io.BytesIO()
        Image.fromarray(a, 'RGBA').convert('RGBA' if mode == 'RGBA' else 'RGB').save(out, 'PNG', optimize=True)
        replace[bvi] = out.getvalue()
    print(f'textura {t}: {len(prims[t])} piezas, {100 * inner.mean():.1f}% cubierto')
save(args.dst, j, binc, replace)
print('listo ->', args.dst)
