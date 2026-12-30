# Releasing

Both apps share one version, and the tag `vX.Y.Z` publishes it. The release workflow runs all the checks, builds the zips and creates the GitHub release with the text of the changelog.

## Once per repository

In the settings on GitHub:

1. **Pages**: set the source to **GitHub Actions**. Until then the Pages workflow fails.
2. **Advanced Security**: enable **Private vulnerability reporting**. `SECURITY.md` and the issue page link to it.

## Steps

1. Choose the version: patch for fixes, minor for features, major when saved data or settings stop working.
2. Write it in `VERSION` in both `manifest.ini` files.
3. In `CHANGELOG.md`, give the entry its version and today's date, and add its link at the end of the file:

   ```markdown
   ## [1.1.0] - 2026-05-31
   ```

   The build accepts `Unreleased` in place of the date, so `main` can carry the next version for as long as needed. With `--tag` it refuses it, so a release always has a date.
4. Check it and test the result in the game. `TrackCue-X.Y.Z.zip` can be dropped on Content Manager:

   ```sh
   python -m pytest
   python tools/build.py --tag v1.1.0
   ```

5. Commit, push to `main` and wait for CI to pass.
6. Tag that commit and push the tag:

   ```sh
   git tag v1.1.0
   git push origin v1.1.0
   ```

7. When the Release workflow ends, open the release: it has three zips and `SHA256SUMS.txt`. Install the published bundle once. The checksums match the ones from step 4, because the same sources always give the same zips.

For the first release, step 3 means replacing `Unreleased` with the date in the `1.0.0` entry.

## When something goes wrong

**The workflow failed and there is no release.** If GitHub had a hiccup, run the failed jobs again. If the code needs a fix, remove the tag, fix it and start again from step 4:

```sh
git push origin --delete v1.1.0
git tag -d v1.1.0
```

If it failed while uploading, delete the draft it left on the releases page first.

**The published version is broken.** Send people back to the last good one, then release the fix as a new patch version:

```sh
gh release edit v1.0.0 --latest
gh release edit v1.1.0 --prerelease
```

Add a line on top of the notes of the broken release saying what is wrong. Never publish different files under the same version: nobody could tell which one they have.
