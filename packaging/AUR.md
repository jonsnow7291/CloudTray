# Publishing on the AUR

Once per release, after pushing the code:

1. On GitHub create the release and tag `vX.Y.Z` (same version as `pyproject.toml` and `PKGBUILD`).
2. First time only: create an account on https://aur.archlinux.org, add your SSH **public** key there, then
   `git clone ssh://aur@aur.archlinux.org/cloudtray.git ~/aur-cloudtray`.
3. Prepare and test the recipe:
   ```
   cp packaging/PKGBUILD packaging/cloudtray.install ~/aur-cloudtray/
   cd ~/aur-cloudtray
   updpkgsums                      # package pacman-contrib: writes the real checksum
   makepkg -si                     # builds and installs it, to check it works
   makepkg --printsrcinfo > .SRCINFO
   ```
4. Publish:
   ```
   git add PKGBUILD .SRCINFO cloudtray.install
   git commit -m "cloudtray X.Y.Z"
   git push
   ```

Do not commit the downloaded tarball or the built package.

A user who installed with `install.sh` should run `bash install.sh --uninstall` before installing the package.
