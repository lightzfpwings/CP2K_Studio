# CP2K Studio External Atom Color Packs

CP2K Studio ships only with its built-in **Matte Ceramic (`default`)** atom palette. Additional atom color schemes (e.g. VESTA, CPK, Jmol, high-contrast publication palettes, colorblind-safe palettes) are downloaded and installed separately as **external color packs** without modifying core source code.

## Installing a Downloaded Color Pack

You can install or load external color packs in any of four ways:

1. **In-App Menu**: Open `View → Atom Colors → Install Color Pack (.json)...` and select a downloaded `.json` color pack. It is validated, copied to `~/.cp2k_studio/color_packs/`, and applied immediately to the 3D viewport without restarting.
2. **Drop-in Folder**: Place `<pack_id>.json` (or `<pack_id>/pack.json`) into:
   - `~/.cp2k_studio/color_packs/` (user extension directory),
   - this `color_packs/` directory next to the application, or
   - any directory listed in the `CP2K_STUDIO_COLOR_DIR` environment variable.
3. **CLI Launch**:
   ```powershell
   cp2k-studio --color-pack path/to/vesta_classic.json
   # or activate an already-installed pack by id:
   cp2k-studio --color-scheme vesta_classic
   ```
4. **Python Plugin Package (`entry_points`)**: Third-party pip packages can expose color packs under the `cp2k_studio.color_packs` entry-point group in `pyproject.toml`:
   ```toml
   [project.entry-points."cp2k_studio.color_packs"]
   vesta_classic = "my_cp2k_color_pkg:get_pack_path"
   ```

## Color Pack JSON Schema (`schema_version: 1`)

Use `View → Atom Colors → Export Color Pack Template...` to generate a full reference JSON template:

```json
{
  "schema_version": 1,
  "id": "vesta_classic",
  "name": "VESTA Classic",
  "description": "Optional short description",
  "version": "1.0.0",
  "author": "Author Name",
  "colors": {
    "H": "#FFFFFF",
    "C": "#504E4E",
    "N": "#2F4DF0",
    "O": "#E82626"
  },
  "default_color": "#AB87BA",
  "bond_colors": {
    "light": "#A2AEB0",
    "mid": "#8E9C9F",
    "dark": "#697679"
  }
}
```

- `colors`: maps element symbols (`H`, `C`, `Fe`, ...) to `#RRGGBB`, `#RGB`, or `[r, g, b]` values. Omitted elements automatically fall back to the built-in Matte Ceramic palette.
- `default_color` *(optional)*: fallback color for elements not listed in `colors` or the built-in palette.
- `bond_colors` *(optional)*: overrides `light` / `mid` / `dark` cylinder shading stops in Ball-and-Stick mode.
