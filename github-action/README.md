# Spring Boot PR Review Action

Reviews each pull request with Claude, checks it against your team's rules, and posts one
comment. New commits update the same comment. Reviews are advice only and don't block merging.

## Set up

1. Create an API key in the [Claude Console](https://platform.claude.com/) and set a monthly
   spending limit there.
2. In your GitHub repository, open **Settings > Secrets and variables > Actions** and add the
   key as a secret named `ANTHROPIC_API_KEY`.
3. Add this file as `.github/workflows/pr-review.yml`:

   ```yaml
   name: PR Review

   on:
     pull_request:
       types: [opened, synchronize, reopened, ready_for_review]

   permissions:
     contents: read
     pull-requests: write

   concurrency:
     group: pr-review-${{ github.event.pull_request.number }}
     cancel-in-progress: true

   jobs:
     review:
       if: >-
         !github.event.pull_request.draft &&
         github.event.pull_request.head.repo.full_name == github.repository &&
         github.actor != 'dependabot[bot]'
       runs-on: ubuntu-latest
       timeout-minutes: 20
       steps:
         - uses: soumenprogramming/ai-code-reviewer/github-action@main
           with:
             anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
   ```

   `@main` always uses the latest version. For production, replace `main` with a full commit
   SHA so the action can't change without your review.

4. Optional: copy [`review-rules.example.json`](../spring-boot-pr-review/assets/review-rules.example.json)
   to `.review-rules.json` in the root of your repository, edit it, and merge it. Rules are
   read from the pull request's base branch, so a pull request can't weaken its own review.

## Options

| Input | Default | Purpose |
|---|---|---|
| `anthropic-api-key` | required | Your Anthropic API key |
| `model` | `claude-sonnet-5-6` | Claude model to use |
| `max-budget-usd` | `1.00` | Approximate limit for one review; a review that reaches it fails without a comment |
| `github-token` | the workflow's token | Reads the pull request and posts the comment |

## Safety and limits

- Your code is sent to Anthropic's API for review.
- The model can only read files in the review folder. It can't run commands, and it never
  receives the GitHub token. Settings, hooks and `CLAUDE.md` files in the pull request are
  ignored.
- Pull requests from forks and Dependabot are skipped. Don't switch the workflow to
  `pull_request_target`; the action refuses to run with it.
- Anyone who can push branches to your repository can edit workflows and so use its secrets.
  This is true of all GitHub Actions secrets.
- Only GitHub.com is supported. Very large diffs are cut, and the review is told so.
- AI reviews can miss problems or be wrong. Keep human review.

## Tests

```bash
python3 github-action/test_review.py
```
