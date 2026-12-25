# Releasing AutoOrbs

This repository includes an automated GitHub Actions workflow ([`.github/workflows/release.yml`](./.github/workflows/release.yml)) that builds `AutoOrbs.exe`, generates a lowercase SHA-256 checksum (`AutoOrbs.exe.sha256`), and publishes a GitHub Release when a `vX.Y.Z` tag is pushed.

> **Scope:** This workflow only publishes releases to this fork (`reauctioned/AutoOrbs`) and never opens pull requests or modifies `strykey/orbshacker`.

## Cut and Push `v1.0.0`

Make sure your `main` branch is clean and pushed, then create and push an annotated or lightweight tag:

```powershell
git checkout main
git pull origin main
git tag v1.0.0
git push origin v1.0.0
```

Once pushed, check the **Actions** tab on GitHub. When the workflow finishes, `AutoOrbs v1.0.0` will appear under **Releases** with:
- `AutoOrbs.exe`
- `AutoOrbs.exe.sha256`
- Auto-generated release notes + SHA-256 verification instructions and SmartScreen/AV notice

## Replacing or Re-pushing a Tag

If a release build needs to be re-run for the same tag:

```powershell
# 1. Delete the tag locally and on GitHub
git tag -d v1.0.0
git push origin :refs/tags/v1.0.0

# 2. (Optional) Delete the partial draft/release on GitHub Releases UI

# 3. Re-create and push the tag
git tag v1.0.0
git push origin v1.0.0
```
