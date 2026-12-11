import json, struct, numpy as np
CT = {5120:np.int8,5121:np.uint8,5122:np.int16,5123:np.uint16,5125:np.uint32,5126:np.float32}
NC = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}
def load(p):
    b = open(p,'rb').read(); off=12; ch=[]
    while off < len(b):
        cl, ct = struct.unpack('<II', b[off:off+8]); ch.append(b[off+8:off+8+cl]); off += 8+cl
    return json.loads(ch[0]), ch[1]
def view_bytes(j, binc, i):
    bv = j['bufferViews'][i]; s = bv.get('byteOffset',0); return binc[s:s+bv['byteLength']]
def accessor(j, binc, i):
    a = j['accessors'][i]; bv = j['bufferViews'][a['bufferView']]
    dt = np.dtype(CT[a['componentType']]); n = NC[a['type']]
    start = bv.get('byteOffset',0) + a.get('byteOffset',0); stride = bv.get('byteStride', dt.itemsize*n)
    if stride == dt.itemsize*n:
        return np.frombuffer(binc, dt, a['count']*n, start).reshape(a['count'], n)
    raw = np.frombuffer(binc, np.uint8, stride*(a['count']-1)+dt.itemsize*n, start)
    return np.stack([np.frombuffer(raw[k*stride:k*stride+dt.itemsize*n].tobytes(), dt) for k in range(a['count'])])
def save(p, j, binc, replace):
    # replace: {bufferViewIndex: newbytes}; rebuilds the BIN chunk with 4-byte alignment
    out = bytearray()
    for i,bv in enumerate(j['bufferViews']):
        data = replace.get(i, view_bytes(j, binc, i))
        while len(out) % 4: out.append(0)
        bv['byteOffset'] = len(out); bv['byteLength'] = len(data); out += data
    while len(out) % 4: out.append(0)
    j['buffers'][0]['byteLength'] = len(out)
    js = json.dumps(j, separators=(',',':')).encode()
    while len(js) % 4: js += b' '
    total = 12 + 8 + len(js) + 8 + len(out)
    with open(p,'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, total))
        f.write(struct.pack('<I4s', len(js), b'JSON')); f.write(js)
        f.write(struct.pack('<I4s', len(out), b'BIN\0')); f.write(out)
