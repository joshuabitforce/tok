"""Arregla el GLB que exporta CLO3D (reemplaza a fix_seams.py).

Con "Unified UV Coordinates" CLO deja piezas que se pasan del borde de su textura (la espalda
llega a u=1.11) o que se pisan entre sí por el mosaico (las piernas del short). Resultado:
manchas negras y brillantes (zonas que CLO nunca horneó) y diseños cruzados. Este script:
 1. reacomoda las piezas de cada textura sin superposiciones (shelf packing, escala uniforme),
 2. re-muestrea color, normal y rugosidad usando solo los píxeles que CLO realmente horneó
    (4px adentro del borde -> sin contorno blanco; no transparentes; lejos de contornos ajenos),
 3. reconstruye lo que falta estirando el diseño vecino, y guarda la escala usada en
    material.extras.uv_scale (la usa kit_from_pdf.py).

Uso:  python3 tools/clo-glb/relayout_uv.py export_de_CLO.glb salida.glb
"""
import sys, io, struct, numpy as np
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glbio import load, save, accessor
from PIL import Image, ImageDraw
from scipy import ndimage
SRC, DST = sys.argv[1], sys.argv[2]
FIX = set(int(t) for t in (sys.argv[3] if len(sys.argv) > 3 else '0,3,6,9,12').split(','))       # texturas a reacomodar
j, binc = load(SRC); binw = bytearray(binc); W = H = 2048; MARGIN = 12 / W

def tex_of(m): return j['materials'][m]['pbrMetallicRoughness']['baseColorTexture']['index']
def image_bv(ti): return j['images'][j['textures'][ti]['source']]['bufferView']
def image_of(ti):
    bv = j['bufferViews'][image_bv(ti)]; s = bv.get('byteOffset', 0)
    return Image.open(io.BytesIO(binc[s:s + bv['byteLength']]))

prims = j['meshes'][0]['primitives']
groups = {}                       # textura -> { material: [primitivas] }
for pr in prims: groups.setdefault(tex_of(pr['material']), {}).setdefault(pr['material'], []).append(pr)

def raster(tris_px, size):
    m = Image.new('1', size, 0); d = ImageDraw.Draw(m)
    for tri in tris_px: d.polygon([tuple(p) for p in tri], fill=1)
    return np.array(m)

replace = {}
for t in sorted(FIX):
    mats = groups[t]
    # --- caja de cada pieza en el espacio UV continuo
    info = {}
    for m, prs in mats.items():
        uvs = [accessor(j, binc, p['attributes']['TEXCOORD_0']).astype(np.float64) for p in prs]
        allu = np.concatenate(uvs); info[m] = dict(prs=prs, lo=allu.min(0), hi=allu.max(0))
    # --- "shelf packing" con escala uniforme: la mayor escala (<=1) que entra en [0,1]
    order = sorted(info, key=lambda m: -(info[m]['hi'][1] - info[m]['lo'][1]))
    def pack(s):
        x = y = MARGIN; row_h = 0; pos = {}
        for m in order:
            w, h = (info[m]['hi'] - info[m]['lo']) * s
            if x + w > 1 - MARGIN: x = MARGIN; y += row_h + MARGIN; row_h = 0
            if x + w > 1 - MARGIN or y + h > 1 - MARGIN: return None
            pos[m] = np.array([x, y]); x += w + MARGIN; row_h = max(row_h, h)
        return pos
    lo_s, hi_s = 0.05, 1.0
    if pack(hi_s): s = hi_s
    else:
        for _ in range(40):
            mid = (lo_s + hi_s) / 2
            lo_s, hi_s = (mid, hi_s) if pack(mid) else (lo_s, mid)
        s = lo_s
    pos = pack(s)
    for m in info: j['materials'][m].setdefault('extras', {})['uv_scale'] = s   # lo usa kit_from_pdf
    print(f'textura {t}: escala {s:.3f}', {j['materials'][m]['name'].split('_')[0]: tuple(np.round(p, 3)) for m, p in pos.items()})
    # --- máscaras viejas (plegadas por el mosaico) para saber qué texel es de quién
    old_masks, count = {}, np.zeros((H, W), int)
    for m, d in info.items():
        tris_all = []
        for p in d['prs']:
            uv = accessor(j, binc, p['attributes']['TEXCOORD_0']).astype(np.float64)
            tris = uv[accessor(j, binc, p['indices']).reshape(-1, 3)]
            lo = np.floor(tris.min(axis=1, keepdims=True)); px = (tris - lo) * [W, H]
            for dx in (0, -W):
                for dy in (0, -H): tris_all.append(px + [dx, dy])
        old_masks[m] = raster(np.concatenate(tris_all), (W, H)); count += old_masks[m]
    # píxeles que CLO realmente horneó para cada pieza: dentro de la pieza (4px adentro del
    # borde, sin el contorno blanco) y no transparente (lo que CLO dejó vacío se reconstruye).
    base_img = image_of(t)
    alpha = np.array(base_img)[..., 3] if base_img.mode == 'RGBA' else np.full((H, W), 255)
    inner = {m: ndimage.binary_erosion(old_masks[m], iterations=4) for m in info}
    count_inner = sum(inner[m].astype(int) for m in info)
    # compartido por varias piezas solo vale si es interior de TODAS (descarta contornos ajenos)
    # cerca del contorno de OTRA pieza (su borde blanco, su sisa) tampoco vale
    near = {m: ndimage.binary_dilation(old_masks[m], iterations=20) & ~inner[m] for m in info}
    old_valid = {m: inner[m] & (alpha > 0) & (count == count_inner)
                    & ~np.any([near[o] for o in info if o != m] or [np.zeros_like(alpha, bool)], axis=0)
                 for m in info}
    # --- nuevas UV y nuevas máscaras
    new_masks = {}
    for m, d in info.items():
        tris_all = []
        for p in d['prs']:
            acc = j['accessors'][p['attributes']['TEXCOORD_0']]; bv = j['bufferViews'][acc['bufferView']]
            uv = accessor(j, binc, p['attributes']['TEXCOORD_0']).astype(np.float64)
            nuv = ((uv - d['lo']) * s + pos[m]).astype(np.float32)
            stride = bv.get('byteStride', 8); start = bv.get('byteOffset', 0) + acc.get('byteOffset', 0)
            for k in range(len(nuv)):
                binw[start + k*stride: start + k*stride + 8] = nuv[k].tobytes()
            if 'min' in acc: acc['min'] = nuv.min(0).tolist(); acc['max'] = nuv.max(0).tolist()
            tris_all.append(nuv[accessor(j, binc, p['indices']).reshape(-1, 3)] * [W, H])
        new_masks[m] = raster(np.concatenate(tris_all), (W, H))
    # --- re-muestrear cada textura del grupo (color, normal, rugosidad)
    tex_ids = set()
    for m in mats:
        mat = j['materials'][m]; pbr = mat['pbrMetallicRoughness']
        tex_ids |= {pbr['baseColorTexture']['index'], mat.get('normalTexture', {}).get('index'),
                    pbr.get('metallicRoughnessTexture', {}).get('index')} - {None}
    for ti in sorted(tex_ids):
        old = image_of(ti); mode = old.mode; old = np.array(old.convert('RGB')).astype(np.float32)
        new = np.zeros((H, W, 3), np.float32); have = np.zeros((H, W), bool)
        for m, d in info.items():
            region = ndimage.binary_dilation(new_masks[m], iterations=12)
            ys, xs = np.nonzero(region)
            ouv = ((np.stack([xs, ys], 1) + 0.5) / [W, H] - pos[m]) / s + d['lo']
            ox = (ouv[:, 0] % 1) * W - 0.5; oy = (ouv[:, 1] % 1) * H - 0.5
            oxi = np.clip(np.round(ox).astype(int), 0, W-1); oyi = np.clip(np.round(oy).astype(int), 0, H-1)
            # válido = texel viejo que usaba SOLO esta pieza (sin otra encima por el mosaico)
            valid = old_valid[m][oyi, oxi]
            vals = np.stack([ndimage.map_coordinates(old[..., c], [oy, ox], order=1, mode='grid-wrap') for c in range(3)], 1)
            piece = np.zeros((H, W), bool); piece[ys[valid], xs[valid]] = True
            buf = np.zeros((H, W, 3), np.float32); buf[ys[valid], xs[valid]] = vals[valid]
            _, (iy, ix) = ndimage.distance_transform_edt(~piece, return_indices=True)
            new[ys, xs] = buf[iy[ys, xs], ix[ys, xs]]; have[ys, xs] = True
            if ti == t: print(f'   {j["materials"][m]["name"].split("_")[0]:<18} texels válidos {100*valid[new_masks[m][ys, xs]].mean():.1f}%')
        _, (iy, ix) = ndimage.distance_transform_edt(~have, return_indices=True)
        out = new[iy, ix].clip(0, 255).astype(np.uint8)
        bufp = io.BytesIO(); Image.fromarray(out).convert('RGBA' if mode == 'RGBA' else 'RGB').save(bufp, 'PNG', optimize=True)
        replace[image_bv(ti)] = bufp.getvalue()
save(DST, j, bytes(binw), replace)
print('listo ->', DST)
