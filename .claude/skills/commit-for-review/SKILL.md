---
name: commit-for-review
description: Plan this repository's commits for the user's review, then make each one only once they approve it. Use when the user asks for a commit message, a commit plan, or a split of the work into commits ("propose a commit message", "plan the commits", "split this into commits"), and again when they approve ("go ahead", "make the commits", "commit it").
---

# Commits for review

The user owns staging: nothing is staged, committed, or pushed until they approve it. A request for a commit message, or a commit plan, asks for the proposal only. `git mv` for a rename is the one exception, made at the rename.

## 1. Find everything that's changed

```sh
git status --short --untracked-files=all
git diff --stat
git log --oneline -5
```

Every path `git status` lists goes in exactly one commit, or is named as left out, with why. Untracked files are the ones a proposal most often forgets: check its file list against this one.

## 2. Verify

Run `uv run proscenium-verify`, with `--tests` when code changed, before proposing. A failure goes in the proposal, not around it.

## 3. Propose

Split the work one feature to a commit (AGENTS.md), in an order where each commit stands on its own. For each commit, show:

- its files, by path, and for a file split between commits, the hunks each one gets;
- its message, in a fenced block.

The message:

- A summary line in the imperative, under about 72 characters, naming the change, not the file ("Refuse a pytest run that would load a stale compiled module").
- A body, wrapped at about 72, that says what was wrong or missing and what the change does about it, in the present tense: what the code does now and why. It doesn't recount the session.
- In milestone work, it names the plan's phase or step (M08-B4, step 9), as the plan's log does.
- It ends with the attribution trailer the session's instructions give, after a blank line.

Read two or three earlier messages (`git log -5 --format='%s%n%b'`) for the voice, and match it.

End with one question naming the commits and the branch ("Make these four commits on branch agent-automation?"). The user may approve them all, or one at a time. When they ask for changes, show the changed commit again before making it.

## 4. Commit what was approved

Stage the approved paths by name, never `git add -A`, `git add .`, or `git add -u`, which sweep in what the proposal didn't list. Write the message to a file in the scratchpad and commit with `git commit -F <file>`.

A file split between commits: write each commit's version of it to the scratchpad, and stage that version without touching the working tree:

```sh
git update-index --cacheinfo 100644,"$(git hash-object -w <scratch-version>)",<path>
```

The last commit that changes it stages the working tree's version. Check each staged version's diff (`git diff --cached <path>`) before its commit.

The pre-commit hook runs on each commit. If it fails, the commit didn't happen: fix the cause, show the user what changed if it's more than the hook's own fixes, and commit again. If its fixers changed files, stage their fixes to the same paths; for a split file, make the fix in that commit's scratch version and stage it again, since the working tree's copy holds later commits' hunks too.

After the last commit, check with `git log --oneline <base>..` and `git status --short` that each approved commit is there and that only what the proposal left out is still uncommitted. Tell the user only if something isn't as planned.

## Amending

To fold a fix into an earlier commit of the branch, with the user's approval: `git commit --fixup=<sha>`, then `GIT_SEQUENCE_EDITOR=true git rebase -i --autosquash <sha>~`. If the branch was already pushed, rewriting it needs `git push --force-with-lease`, which is the user's to approve, separately.

Never push unasked.
