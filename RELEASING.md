# Releasing seamreg

A release is a git tag `vX.Y.Z` on a commit of main, and a GitHub release with the same name. Users pin the
tag. The maintainer makes each release. An agent may prepare steps 1 to 3, but it never creates or pushes a tag.

Main moves between releases, but its version number does not. So two commits can state the same version, and
only the tag names one exact release.

## The version number

Pick the highest step that fits any change since the last release.

| Step | When |
|---|---|
| **Major** | Something that worked needs a change by the user. See the list below. |
| **Minor** | Something new: a command, a flag, a lead kind, an optional field, or a new thing that the checker or a hook reports. Also a change to the text of the notes, because each repo must then write its notes again. |
| **Patch** | A fix or a docs change that needs nothing from the user. |

These changes are major:

- **The files a user commits** (`seams.json`, `seams.primitives.json`, `seams.settings.json`): a valid file is now
  refused, or a schema version goes up. Also a new field that seams writes by itself, because an older copied
  checker refuses a field it does not know.
- **The copied checker**: it needs a newer Python, an install, or a different command line.
- **The hooks**: a hook command in a user's settings file stops working, or a hook refuses correct work.
- **The command**: a command, a flag, an MCP tool or a JSON key is removed or renamed, or an exit code changes
  its meaning. Text written for people can change in any release.

**Before 1.0.0, a major change raises the minor number.** The changelog marks it **Breaking** and says what the
user must do. The maintainer decides when 1.0.0 comes.

## Steps

1. **List the changes.** Read the merged pull requests since the last tag, then pick the number:

   ```sh
   git fetch origin --tags
   git log --oneline "$(git describe --tags --abbrev=0 origin/main)"..origin/main
   ```

   For the first release there is no tag, so read the whole log.
2. **Open a release pull request.** Only this pull request changes the version. Set it in the files that the seam
   `version-number` lists, and add a section at the top of [CHANGELOG.md](CHANGELOG.md). Write what a user
   notices, not the git log. If the version is already right, as for 0.4.0, skip this step.
3. **Check the commit on main**, after the merge. CI must be green on it: it runs the tests and the registry
   check. Then run that exact commit without installing it:

   ```sh
   VERSION=X.Y.Z
   git fetch origin && COMMIT=$(git rev-parse origin/main) && git switch --detach "$COMMIT"
   gh run list --commit "$COMMIT"
   claude plugin validate .
   uvx --from "git+https://github.com/OverdriveEnergySolutions/seamreg@$COMMIT" seams --version
   ```

   The last line must print `seams X.Y.Z`, with the version you are releasing.
4. **Tag it.** This is the one-way step:

   ```sh
   git tag -a "v$VERSION" -m "seamreg $VERSION" "$COMMIT"
   git push origin "refs/tags/v$VERSION"
   ```
5. **Make the GitHub release** from the changelog section:

   ```sh
   awk -v h="## $VERSION" '$0 == h {on = 1; next} /^## / {on = 0} on' CHANGELOG.md > "/tmp/seamreg-$VERSION.md"
   gh release create "v$VERSION" --verify-tag --title "seamreg $VERSION" --notes-file "/tmp/seamreg-$VERSION.md"
   ```
6. **Try the pinned install** from [docs/usage.md](docs/usage.md#pin-or-update-a-release), with the new tag.

**Never move or delete a pushed tag.** Someone may have pinned it. If a release is bad, fix main and release the
next patch.
