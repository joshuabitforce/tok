# Modelos 3D de CLO3D para la web

Proceso para cada conjunto exportado de CLO3D.

## 1. Exportar desde CLO3D
`File → Export → glTF 2.0 (GLB)` con:
- Select All Patterns ✓, Avatars ✗, Graphics and Trims ✓
- Single Object, Thin
- Unified UV Coordinates ✓ (2048), Diffuse / Metallic-Roughness / Normal ✓
- Light ✗ (la página tiene su propia iluminación)
- Scale m 100%, Y up, sin ZIP ni metadata

Un archivo por variante de color.

## 2. Arreglar el export (costuras blancas + piezas superpuestas)
```
pip install numpy pillow scipy
python3 tools/clo-glb/relayout_uv.py export.glb /tmp/fixed.glb
```
CLO con *Unified UV* deja piezas que se salen de su textura o se pisan entre sí (la espalda
se pasaba un 11% y leía la sisa del frente: mancha negra y brillante sobre el brazo derecho).
Este paso reacomoda las piezas sin superposiciones, saca el contorno blanco de cada pieza y
reconstruye lo que CLO no horneó.

## 3. Comprimir (≈ 1/3 del tamaño, misma calidad)
```
npx @gltf-transform/cli@4 meshopt /tmp/fixed.glb test/assets/models/conjunto-NOMBRE.glb --level medium
```
Requiere el decodificador `test/vendor/meshopt_decoder.js` (ya configurado en `test/app.js`).

## 4. Publicarlo
Agregar una entrada a `CONJUNTOS` en `test/app.js`:
```js
{ name: 'Nombre del equipo', color: '#hex del color principal', src: 'assets/models/conjunto-NOMBRE.glb' },
```

---

# Conjuntos nuevos desde los moldes en PDF (sin exportar de CLO)

Si un conjunto usa **el mismo molde** que el modelo base (`test/assets/models/conjunto-tetris.glb`),
no hace falta exportarlo de CLO: alcanza con los PDF vectoriales de sus piezas.

1. Una pieza por PDF (frente, espalda, manga, cuello, short). Cada PDF debe tener el contorno
   de la pieza como relleno (es como salen de CorelDRAW).
2. Copiar `kits/rejunte.json` como `kits/NOMBRE.json` y ajustar `name` y los nombres de archivo.
   - Escala 1.385 = moldes en talle S impresos a escala real (como El Rejunte). Es respecto del
     export original de CLO; el reacomodo de `relayout_uv.py` se compensa solo (`uv_scale`).
   - El short del modelo base tiene otro molde: va sin escala fija y con `trim` (ignora la cintura).
3. Generar las texturas:
   ```
   pip install numpy pillow scipy pymupdf
   python3 tools/clo-glb/kit_from_pdf.py tools/clo-glb/layouts/base-tetris CARPETA_PDFS \
       test/assets/kits/NOMBRE tools/clo-glb/kits/NOMBRE.json
   ```
   Revisar en la salida: `error` ~1px y `cobertura` ~100% en camiseta y mangas.
4. Agregar a `CONJUNTOS` en `test/app.js`:
   `{ name: 'Nombre', color: '#hex', kit: 'assets/kits/NOMBRE/kit.json' }`

Si cambia el modelo base: `make_layout.py` (con el GLB de `relayout_uv.py`, sin comprimir) regenera
`layouts/`, y hay que regenerar todos los kits con `kit_from_pdf.py`.
