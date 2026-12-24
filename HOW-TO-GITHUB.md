# How to upload to GitHub + release to PyPI automatically

## 1. Create a new repository

1. Open https://github.com/new (log in first if needed).
2. **Repository name:** `hikari-player`
3. Choose **Public**.
4. Do **not** tick "Add a README file", "Add .gitignore", or
   "Choose a license" — all three are already in this package, and
   ticking them would cause conflicts.
5. Click **Create repository**.

## 2. Upload the files

The easiest way is through the web:

1. Extract this package's zip on your phone/computer.
2. On the page of the repository you just created, click the
   **"uploading an existing file"** link.
3. Drag **all the contents** of the extracted folder into the upload box —
   including the hidden `.github` folder (if you use a phone file
   manager, enable "show hidden files" first so `.github` is visible).
4. Enter a commit message, for example `hikari-player 1.0.0`, then click
   **Commit changes**.

The git way (if you have a terminal):

```bash
cd hikari-player-github
git init
git add .
git commit -m "hikari-player 1.0.0"
git branch -M main
git remote add origin https://github.com/USERNAME/hikari-player.git
git push -u origin main
```

Replace `USERNAME` with your GitHub username.

After uploading, the **Tests** workflow runs automatically on every push
or pull request (Python 3.10–3.13). Check the **Actions** tab in the
repository to see whether it is green or red.

## 3. Enable the trusted publisher on PyPI (one time only)

This is what makes future releases work **without a token**: GitHub
proves its identity to PyPI automatically.

1. Open https://pypi.org/manage/project/hikari-player/settings/publishing/
   (or: log in to PyPI → the hikari-player project → Settings →
   Publishing).
2. Under **Add a new publisher**, choose **GitHub** and fill in:
   - **PyPI Project Name:** `hikari-player`
   - **Owner:** your GitHub username
   - **Repository name:** `hikari-player`
   - **Workflow name:** `publish.yml`
   - **Environment name:** `pypi`
3. Click **Add**.

## 4. Release the next version

1. Bump the version in `pyproject.toml` **and**
   `hikari_player/_version.py` (for example `1.0.1`), commit, push.
2. Create a tag with the same version and push it:

   ```bash
   git tag v1.0.1
   git push origin v1.0.1
   ```

   Or through the GitHub web UI: **Releases → Draft a new release →
   Choose a tag → type `v1.0.1` → Publish release**.
3. The **Publish to PyPI** workflow runs automatically: it builds the
   package and uploads it to PyPI. No token needed, no VPS panel needed.

Note: the tag number must match the version in `pyproject.toml`, and
PyPI rejects re-uploading the same version.
