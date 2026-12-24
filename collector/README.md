# The collector

Takes in what people share with Burnish, and holds it until the
[Database workflow](../.github/workflows/database.yml) has fetched it. GitHub itself takes nothing
from people without an account, and a key that is hidden in an app does not stay hidden.
[What is shared, and what happens to it](../docs/database.md).

It is one small program without anything to install. It runs on Cloudflare, and the free plan is
enough.

| | |
|---|---|
| `POST /results` | One result, from anyone. At most 16 KB, 40 in an hour from one address, and 20,000 that wait |
| `GET /results?after=N` | Those that wait, only for the workflow |
| `DELETE /results?until=N` | The same, once it has them |

The workflow shows a note that GitHub signs for each of its runs, so there is no password to look
after. The collector checks the signature, and that the note is for this repository, its branch
`main` and that workflow.

It does not decide what is a good result, because only `shared.problem_with()` does that. It keeps
no logs, and nothing about who has sent something.

## Setting it up

1. On Cloudflare, open **Workers & Pages**, choose **Create application** and import this repository.
   Set the root directory to `collector`, call it `burnish` as in `wrangler.toml`, and leave everything
   else as it is. From then on, Cloudflare uses every change on `main` by itself.
2. Copy its address, such as `https://burnish.example.workers.dev`.
3. On GitHub, open **Settings > Secrets and variables > Actions > Variables**, and add `COLLECTOR`
   with that address and `/results` after it.
4. Run the Database workflow once. It puts the address in the database, and everyone's Burnish
   finds it there within a day. Until then, the app does not ask anyone to share, and a result can
   only be shared with a form on GitHub.

If the repository gets another number, for example as a copy of this one, change `REPOSITORY` in
`wrangler.toml`.

To turn it off, delete the variable and run the workflow again. Burnish then stops sending within a
day.

## Testing it

`make test` also tests the collector, without Cloudflare, if there is Node 22.13 or later.
