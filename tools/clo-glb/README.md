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

## 2. Quitar las líneas blancas de las costuras
```
pip install numpy pillow scipy
python3 tools/clo-glb/fix_seams.py export.glb /tmp/fixed.glb
```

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
