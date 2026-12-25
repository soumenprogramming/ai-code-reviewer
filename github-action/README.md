# Spring Boot PR Review Action

Reviews each pull request with OpenAI or Claude, checks it against your team's rules, and posts one
comment. New commits update the same comment. Reviews are advice only and don't block merging.

## Set up

1. Create an API key with [OpenAI](https://platform.openai.com/) or in the
   [Claude Console](https://platform.claude.com/), and set a monthly spending limit there.
2. In your GitHub repository, open **Settings > Secrets and variables > Actions** and add the
   key as a secret named `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`.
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
             openai-api-key: ${{ secrets.OPENAI_API_KEY }}
             # Or, for Claude:
             # anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
   ```

   `@main` always uses the latest version. For production, replace `main` with a full commit
   SHA so the action can't change without your review.

4. Optional: copy [`review-rules.example.json`](../spring-boot-pr-review/assets/review-rules.example.json)
   to `.review-rules.json` in the root of your repository, edit it, and merge it. Rules are
   read from the pull request's base branch, so a pull request can't weaken its own review.

## Options

| Input | Default | Purpose |
|---|---|---|
| `openai-api-key` | | Your OpenAI API key. Set this or the next one, not both |
| `anthropic-api-key` | | Your Anthropic API key |
| `model` | `gpt-6.2-sol` or `claude-sonnet-5-6` | Model to use, matching your key |
| `max-budget-usd` | `1.00` | Approximate limit for one review. Spending is checked after each AI request, so one request can go over it, and very small limits such as `0.01` don't work well; a review that runs out before finishing its report fails without a comment |

## Safety and limits

- Your code is sent to the API of the provider whose key you use.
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

## License

[MIT](LICENSE)
