# npm launcher

The package `@gvom/gatekeeper-suite` is a zero-dependency Node.js launcher for the existing Python
installer. It does not duplicate Gatekeeper or Governor logic in JavaScript.

## User commands

```bash
npx @gvom/gatekeeper-suite install
npx @gvom/gatekeeper-suite configure
npx @gvom/gatekeeper-suite check
npx @gvom/gatekeeper-suite uninstall
npx @gvom/gatekeeper-suite status
npx @gvom/gatekeeper-suite doctor --repair
npx @gvom/gatekeeper-suite providers check
npx @gvom/gatekeeper-suite recovery list
npx @gvom/gatekeeper-suite telegram setup
npx @gvom/gatekeeper-suite miniapp setup
npx @gvom/gatekeeper-suite miniapp export ./my-page
```

Arguments are forwarded to the corresponding Python command, including uninstall purge flags. Python installer flags are forwarded after `install`, `configure`, or `check`. The launcher searches
for `python3`, `python`, and Windows `py -3`, requiring Python 3.9 or newer. Set
`GATEKEEPER_SUITE_PYTHON` to an exact interpreter path when needed.

## Package contents

`package.json` publishes the launcher plus the Python installer and runtime files required by
`install.py`. The `prepack` script fails when a required file is absent, preventing an incomplete npm
release. No npm runtime dependency is installed.

## Maintainer verification

```bash
npm test
npm pack --dry-run
```

To test the exact tarball locally:

```bash
npm pack
npm install --global ./gvom-gatekeeper-suite-<version>.tgz
gatekeeper-suite --version
gatekeeper-suite install --help
```

## Publishing

1. Confirm that the npm account or organization owns the `@gvom` scope. Change `package.json` if a
   different scope will be used.
2. Keep the npm version synchronized with `CHANGELOG.md`.
3. Once: create an npm automation token and store it as the `NPM_TOKEN` secret of the `release` environment
   in the GitHub repository.
4. Push a tag equal to the package version: `git tag v2.1.0 && git push origin v2.1.0`.

The `release.yml` workflow checks that the tag matches `package.json` and that `CHANGELOG.md` has a section for the
version, runs every test, publishes to npm and creates the GitHub release. Do not commit npm tokens or a user `.npmrc`.
