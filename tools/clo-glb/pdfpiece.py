"""Carga una pieza de molde desde un PDF vectorial: imagen RGB + máscara del contorno."""
import numpy as np, pymupdf
from PIL import Image, ImageDraw
from scipy import ndimage

def bez(p0, p1, p2, p3, n=24):
    t = np.linspace(0, 1, n)[:, None]
    P = [np.array([p.x, p.y]) for p in (p0, p1, p2, p3)]
    return ((1-t)**3)*P[0] + 3*((1-t)**2)*t*P[1] + 3*(1-t)*t*t*P[2] + t**3*P[3]

def load_piece(path, zoom=1.0, hide_images=False):
    doc = pymupdf.open(path); pg = doc[0]
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3).copy()
    # contorno = el relleno más grande de la página
    fills = [d for d in pg.get_drawings() if d.get('fill') is not None]
    outline = max(fills, key=lambda d: d['rect'].width * d['rect'].height)
    pts = []
    for it in outline['items']:
        if it[0] == 'l': pts += [(it[1].x, it[1].y), (it[2].x, it[2].y)]
        elif it[0] == 'c': pts += [tuple(p) for p in bez(*it[1:5])]
        elif it[0] == 're': r = it[1]; pts += [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
        elif it[0] == 'qu': q = it[1]; pts += [(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)]
    m = Image.new('L', (pix.width, pix.height), 0)
    ImageDraw.Draw(m).polygon([(x*zoom, y*zoom) for x, y in pts], fill=255)
    mask = np.array(m) > 0
    image_boxes = [tuple(v*zoom for v in info['bbox']) for info in pg.get_image_info()]
    return img, mask, image_boxes

def extend(img, mask, erode_px):
    """Saca el trazo del contorno (erode) y estira el diseño hacia afuera (nearest)."""
    inner = ndimage.binary_erosion(mask, iterations=erode_px)
    _, (iy, ix) = ndimage.distance_transform_edt(~inner, return_indices=True)
    out = img.copy(); out[~inner] = img[iy[~inner], ix[~inner]]
    return out
