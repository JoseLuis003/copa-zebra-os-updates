# Manifiesto de actualizaciones (updates.json)

La app Zebra OS Update (versión 11.16 o posterior) ya no consulta la API de GitHub. Lee este manifiesto:

```
https://github.com/JoseLuis003/copa-zebra-os-updates/releases/download/manifest/updates.json
```

Es un asset de la release fija con tag `manifest`. Lo regenera la Action `Update manifest`
cada vez que se publica, edita o borra una release.

## Archivos (copiar a copa-zebra-os-updates con la misma estructura)

```
.github/workflows/update-manifest.yml
scripts/build_manifest.py
scripts/README.md
```

## Formato (schema 1)

```json
{
  "schema": 1,
  "generated_at": "2026-12-05T21:00:00Z",
  "repository": "JoseLuis003/copa-zebra-os-updates",
  "packages": [
    {
      "file": "NE_DELTA_UPDATE_15-18-19.00-VG-U17-STD_TO_15-21-10.00-VG-U00-STD.zip",
      "url": "https://github.com/JoseLuis003/copa-zebra-os-updates/releases/download/<tag>/<file>",
      "size": 912345678,
      "sha256": "<64 hex>",
      "asset_id": 123456,
      "updated_at": "2026-12-05T20:58:00Z",
      "release_tag": "<tag>"
    }
  ]
}
```

- La app usa `file`, `url`, `size` y `sha256`. `asset_id`, `updated_at` y `release_tag` son
  informativos (y permiten reutilizar el SHA-256 si el asset no cambió).
- El nombre del archivo sigue siendo la fuente de verdad: prefijo `NE_`/`AT_`, Android `_15-`,
  origen y destino del DELTA (`_TO_`). Mantener la convención de nombres de siempre.
- Se excluyen borradores, prereleases y la release `manifest`.
- La app verifica el SHA-256 del paquete descargado antes de instalarlo.

## Puesta en marcha (en este orden)

1. **Permisos de Actions.** En copa-zebra-os-updates: *Settings → Actions → General →
   Workflow permissions →* **Read and write permissions** → *Save*.

2. **Copiar los archivos** de la sección anterior al repo (rama por defecto) y hacer commit.

3. **Crear la release `manifest`.** *Releases → Draft a new release*:
   - Tag: `manifest` (crear el tag en la rama por defecto).
   - Título: `Update manifest`. Descripción: "updates.json for the Zebra OS Update app. Do not delete or rename."
   - **No** marcar *Set as a pre-release* (las prereleases no son públicas para la app de la misma forma
     y el script las excluye) y **desmarcar** *Set as the latest release*.
   - Publicar sin archivos (la Action sube `updates.json`).

   Con la CLI: `gh release create manifest --title "Update manifest" --notes "updates.json for the Zebra OS Update app. Do not delete or rename." --latest=false`

   (Si no existe, la Action también la crea.)

4. **Primera ejecución manual.** *Actions → Update manifest → Run workflow*. La primera vez descarga
   cada .zip para calcular su SHA-256 (puede tardar según el tamaño total); las siguientes solo
   calculan los assets nuevos o cambiados. Debe terminar en verde y el resumen lista los paquetes.

5. **Comprobar la URL** desde un equipo de la red de la estación (o desde la oficina):

   ```
   curl -sL https://github.com/JoseLuis003/copa-zebra-os-updates/releases/download/manifest/updates.json | python -m json.tool
   ```

   Revisar: `"schema": 1`, que estén todos los paquetes esperados (DELTA y FULL de cada plataforma)
   y que cada uno tenga `sha256`. Opcional: comparar un SHA con `sha256sum` de un .zip descargado.

6. **Solo después, instalar la app 11.16** en los equipos. Sin un manifiesto válido la app muestra
   "Pending: —" y registra en `Zebra_Update_Log.txt` el motivo ("Manifiesto no disponible y sin caché: …").

## Publicar una release nueva

Publicar la release con los .zip como siempre. La Action se dispara sola (published/edited/deleted),
regenera `updates.json` y lo reemplaza en la release `manifest`. Si una validación falla
(HEAD distinto de 200, tamaño distinto, nombre duplicado), la Action falla y **no** se reemplaza el
manifiesto anterior: revisar el log de la ejecución.

## Plan B: ejecución manual (sin Actions)

Requiere Python 3.9+ y la CLI `gh`, con un token con permiso *Contents: Read and write* sobre el repo.

```bash
export GH_TOKEN=<token>
gh release download manifest --repo JoseLuis003/copa-zebra-os-updates --pattern updates.json --output previous.json --clobber || echo '{}' > previous.json
python scripts/build_manifest.py --repo JoseLuis003/copa-zebra-os-updates --out updates.json --previous previous.json
gh release upload manifest updates.json --repo JoseLuis003/copa-zebra-os-updates --clobber
```

PowerShell:

```powershell
$env:GH_TOKEN = "<token>"
gh release download manifest --repo JoseLuis003/copa-zebra-os-updates --pattern updates.json --output previous.json --clobber
if ($LASTEXITCODE -ne 0) { '{}' | Set-Content previous.json }
python scripts/build_manifest.py --repo JoseLuis003/copa-zebra-os-updates --out updates.json --previous previous.json
gh release upload manifest updates.json --repo JoseLuis003/copa-zebra-os-updates --clobber
```

No guardar el token en el repo ni en scripts.
