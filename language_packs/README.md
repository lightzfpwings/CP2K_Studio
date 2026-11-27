# CP2K Studio External Language Packs

CP2K Studio ships with **English (`en`)** built in by default. Additional UI languages are loaded as **external language packs** without modifying core source code.

## Installing a Language Pack

You can install or load packs in any of four ways:

1. **In-App Menu**: Open `View → Language → Install Language Pack (.json)...` and choose a `.json` pack file. It is copied to `~/.cp2k_studio/language_packs/` and activated immediately without restarting.
2. **Drop-in Folder**: Place `<locale>.json` (or `<locale>/pack.json`) into either:
   - `~/.cp2k_studio/language_packs/` (user extension folder),
   - this `language_packs/` directory next to the application, or
   - any folder listed in the `CP2K_STUDIO_LANG_DIR` environment variable.
3. **CLI Launch**:
   ```powershell
   cp2k-studio --lang zh_CN
   # or load a standalone pack file directly:
   cp2k-studio --lang-pack path/to/my_lang.json
   ```
4. **Python Plugin Package (`entry_points`)**: Third-party pip packages can expose packs under the `cp2k_studio.language_packs` entry-point group in `pyproject.toml`:
   ```toml
   [project.entry-points."cp2k_studio.language_packs"]
   zh_CN = "my_cp2k_lang_pkg:get_pack_path"
   ```

## Authoring a New Language Pack

Use `View → Language → Export English Pack Template...` to generate an up-to-date JSON template containing all translation keys. Missing keys automatically fall back to English.
