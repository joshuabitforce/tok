"""Genera las texturas de un conjunto a partir de sus moldes en PDF (vectoriales).

Cada pieza del PDF se encastra sobre la pieza equivalente del modelo base buscando la
transformación que mejor hace coincidir los contornos. Resultado: tex*.jpg + kit.json
(nombreMaterial -> archivo), que test/app.js aplica sobre el modelo base.

Uso:
  python3 tools/clo-glb/kit_from_pdf.py LAYOUT_DIR PDF_DIR OUT_DIR asignacion.json
asignacion.json: { "name": "Nombre del equipo",
                   "pdfs": {"frente": "frente.pdf", ...},
                   "pieces": { "<pieza del modelo>": {"src": "frente", "mirror": false, "scale": 1.385}
                               | "#rrggbb" (color sólido), ... },
                   "hide_image_in": {"short_liso": "short"} }  # copia sin la imagen embebida (escudo)
Opciones por pieza: mirror (forzar espejo), scale (escala fija: px del PDF por px de textura del export ORIGINAL de CLO; 1.385 = talle S),
trim (0-1, ignora la peor parte del contorno, p.ej. cintura extra del short).
"""
import io, json, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage, optimize
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdfpiece import load_piece, extend

LAYOUT, PDFDIR, OUT, CFG = sys.argv[1:5]
cfg = json.load(open(CFG)); os.makedirs(OUT, exist_ok=True)
layout = json.load(open(os.path.join(LAYOUT, 'layout.json')))

def boundary_pts(mask, n=1500, rng=np.random.default_rng(0)):
    b = mask & ~ndimage.binary_erosion(mask)
    ys, xs = np.nonzero(b); k = rng.choice(len(xs), min(n, len(xs)), replace=False)
    return np.stack([xs[k], ys[k]], 1).astype(np.float64)

def fit(tmask, pmask, mirrors=(1, -1), scale=None, trim=1.0):
    """Afín (2x3) que lleva px de textura -> px del PDF, minimizando chamfer de contornos."""
    tb, pb = boundary_pts(tmask), boundary_pts(pmask)
    tdt = ndimage.distance_transform_edt(~(tmask & ~ndimage.binary_erosion(tmask)))
    pdt = ndimage.distance_transform_edt(~(pmask & ~ndimage.binary_erosion(pmask)))
    def samp(dt, p):
        x = np.clip(p[:, 0], 0, dt.shape[1]-1); y = np.clip(p[:, 1], 0, dt.shape[0]-1)
        out = ndimage.map_coordinates(dt, [y, x], order=1)
        return out + ((p[:, 0] < 0) | (p[:, 1] < 0) | (p[:, 0] > dt.shape[1]-1) | (p[:, 1] > dt.shape[0]-1)) * 200
    cur = {'trim': 1.0}
    def tmean(v):
        v = np.sort(np.minimum(v, 60)); return v[:max(1, int(len(v) * cur['trim']))].mean()
    def cost(a):
        A = a.reshape(2, 3); M = A[:, :2]
        if abs(np.linalg.det(M)) < 1e-6: return 1e9
        f = samp(pdt, tb @ M.T + A[:, 2]); g = samp(tdt, (pb - A[:, 2]) @ np.linalg.inv(M).T)
        # evita soluciones degeneradas (pieza aplastada): escalas dentro de ±30% de la esperada
        sv = np.linalg.svd(M, compute_uv=False)
        penalty = 50 * sum(max(0.0, abs(np.log(v / s0)) - 0.26) for v in sv)
        return tmean(f) + tmean(g) * np.sqrt(abs(np.linalg.det(M))) + penalty
    def moments(mask):
        ys, xs = np.nonzero(mask); return np.array([xs.mean(), ys.mean()]), mask.sum()
    tc, ta = moments(tmask); pc, pa = moments(pmask); s = scale or np.sqrt(pa / ta); s0 = s
    def sim(q, mir):
        R = np.array([[np.cos(q[0]), -np.sin(q[0])], [np.sin(q[0]), np.cos(q[0])]]) @ np.diag([mir, 1]) * s
        return np.hstack([R, np.array(q[1:3])[:, None]]).ravel()
    best = None
    for rot in range(4):
        for mir in mirrors:
            th = rot * np.pi / 2
            R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]]) @ np.diag([mir, 1]) * s
            t0 = pc - R @ tc
            if scale:
                r = optimize.minimize(lambda q: cost(sim(q, mir)), [th, *t0], method='Powell', options=dict(maxiter=6000, xtol=1e-4, ftol=1e-5)); x = sim(r.x, mir)
            else:
                r = optimize.minimize(cost, np.hstack([R, t0[:, None]]).ravel(), method='Powell', options=dict(maxiter=6000, xtol=1e-3, ftol=1e-4)); x = r.x
            if best is None or r.fun < best[0]: best = (r.fun, x, rot, mir)
    if trim < 1.0 and not scale:   # 2da etapa: refinar ignorando la peor parte del contorno
        cur['trim'] = trim
        r = optimize.minimize(cost, best[1], method='Powell', options=dict(maxiter=8000, xtol=1e-3, ftol=1e-5))
        best = (r.fun, r.x, best[2], best[3])
    return best

P = {}
for key, f in cfg['pdfs'].items():
    img, mask, boxes = load_piece(os.path.join(PDFDIR, f)); P[key] = dict(img=img, mask=mask, boxes=boxes)
for key, srckey in cfg.get('hide_image_in', {}).items():   # copia sin la imagen embebida (p.ej. escudo)
    sp = P[srckey]; img = sp['img'].copy(); keep = sp['mask'].copy(); box = np.zeros_like(keep)
    for b in sp['boxes']:
        x0, y0, x1, y1 = [int(round(v)) for v in b]; box[max(0, y0-6):y1+6, max(0, x0-6):x1+6] = True
    keep &= ~box
    _, (iy, ix) = ndimage.distance_transform_edt(~keep, return_indices=True)
    img[box] = sp['img'][iy[box], ix[box]]; P[key] = dict(img=img, mask=sp['mask'], boxes=[])

canvases, manifest, report = {}, {}, []
for pc in layout['pieces']:
    spec = cfg['pieces'].get(pc['name'])
    if spec is None: print('  (sin asignar)', pc['name']); continue
    spec = spec if isinstance(spec, dict) else {'src': spec}
    t, W, H = pc['tex'], pc['W'], pc['H']
    tmask = np.array(Image.open(os.path.join(LAYOUT, pc['mask']))) > 0
    cv = canvases.setdefault(t, dict(rgb=np.zeros((H, W, 3), np.uint8), have=np.zeros((H, W), bool), prio=np.zeros((H, W), bool)))
    ys, xs = np.nonzero(ndimage.binary_dilation(tmask, iterations=10)); exact = tmask[ys, xs]
    if spec['src'].startswith('#'):
        col = np.array([int(spec['src'][i:i+2], 16) for i in (1, 3, 5)], np.uint8); vals = np.tile(col, (len(xs), 1))
        info = 'color sólido ' + spec['src']
    else:
        pp = P[spec['src']]
        mirrors = ((-1 if spec['mirror'] else 1),) if 'mirror' in spec else (1, -1)
        scale = spec['scale'] / pc.get('uv_scale', 1.0) if 'scale' in spec else None  # escala respecto del export original de CLO
        c, a, rot, mir = fit(tmask, pp['mask'], mirrors, scale, spec.get('trim', 1.0))
        A = a.reshape(2, 3); xy = np.stack([xs, ys], 1) @ A[:, :2].T + A[:, 2]
        ext = extend(pp['img'], pp['mask'], 6)
        vals = np.stack([ndimage.map_coordinates(ext[..., k], [xy[:, 1], xy[:, 0]], order=1, mode='nearest') for k in range(3)], 1)
        cov = (ndimage.map_coordinates(pp['mask'].astype(float), [xy[exact, 1], xy[exact, 0]], order=0) > 0.5).mean()
        info = f"{spec['src']}: error {c:.1f}px, espejo {mir < 0}, escala {np.linalg.norm(A[:, 0]):.3f}/{np.linalg.norm(A[:, 1]):.3f}, cobertura {100*cov:.1f}%"
    fx, fy = xs % W, ys % H
    sel = ~exact & ~cv['prio'][fy, fx]
    cv['rgb'][fy[sel], fx[sel]] = vals[sel]; cv['have'][fy[sel], fx[sel]] = True
    cv['rgb'][fy[exact], fx[exact]] = vals[exact]; cv['have'][fy[exact], fx[exact]] = True; cv['prio'][fy[exact], fx[exact]] = True
    manifest[pc['material']] = f'tex{t}.jpg'
    print(f"  {pc['name']:<18} <- {info}")

for t, cv in canvases.items():
    _, (iy, ix) = ndimage.distance_transform_edt(~cv['have'], return_indices=True)
    Image.fromarray(cv['rgb'][iy, ix]).save(os.path.join(OUT, f'tex{t}.jpg'), 'JPEG', quality=88, optimize=True, progressive=True)
json.dump(dict(name=cfg['name'], textures=manifest), open(os.path.join(OUT, 'kit.json'), 'w'), indent=1, ensure_ascii=False)
print('listo ->', OUT)
