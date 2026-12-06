# Releasing

The integration and the protocol library are released separately. The library has to
be on PyPI before an integration release can pin it: Home Assistant installs the
`requirements` of `manifest.json` when it starts and refuses to load the integration if
that fails — even though the release zip also bundles a copy of the library.

## One-time setup

1. Create the GitHub repository `robroy1979/ha-helios-easycontrols` and push `main`.
2. On PyPI, add a *trusted publisher* for the project `pyeasycontrols`: owner
   `robroy1979`, repository `ha-helios-easycontrols`, workflow `release.yml`,
   environment `pypi`.
3. In the repository settings, create the environment `pypi` (optionally with a
   required reviewer).
4. Add the repository topics `home-assistant`, `hacs`, `helios`, `ventilation`
   (HACS checks for a description and topics).

## Library release first (`lib-v*`)

1. Set `__version__` in `lib/pyeasycontrols/src/pyeasycontrols/__init__.py` (the only
   version source: `pyproject.toml` reads it dynamically) and add the changes to the
   `## [lib x.y.z]` section of `CHANGELOG.md`.
2. `make check`
3. Commit, then tag and push:

   ```
   git tag lib-v0.1.0 && git push origin lib-v0.1.0
   ```

4. The `Release` workflow builds the wheel and sdist and publishes them to PyPI.
   Check with `pip install pyeasycontrols==0.1.0`.

## Integration release second (`v*`)

1. Pin the library in `custom_components/helios_easycontrols/manifest.json`:
   `"requirements": ["pyeasycontrols==0.1.0"]`.
2. Set `"version"` in the same file and give the `## [x.y.z]` section of
   `CHANGELOG.md` the release date.
3. `make check`
4. Commit, then tag and push:

   ```
   git tag v0.1.0 && git push origin main v0.1.0
   ```

5. The `Release` workflow checks that the tag matches the manifest and that the pinned
   library is on PyPI, builds `helios_easycontrols.zip` (with the library bundled) and
   creates the GitHub release with the changelog section as notes.

## After the first release

HACS: users add the repository as a custom repository. The default HACS list requires a
license GitHub can identify, which is not the case for the Business Source License, so
the integration stays a custom repository (the HACS check in CI ignores the license
validation for that reason).