# The collector

A tiny program that takes in what people share with Burnish, and holds it until the
[Database workflow](../.github/workflows/database.yml) comes to fetch it.

Why is it here at all? GitHub doesn't take anything from people without an account, and you can't hide a key in an app,
because somebody always finds it. So there has to be something in between. [What's shared, and what happens to
it](../docs/database.md).

It runs on Cloudflare, has nothing to install, and fits in the free plan.

| | |
|---|---|
| `POST /results` | One result, from anyone. 16 KB at most, 40 an hour from one address, and 20,000 waiting |
| `GET /results?after=N` | The ones that are waiting. Only for the workflow |
| `DELETE /results?until=N` | The same, once it has them |

There's no password to look after either. GitHub signs a note for each run of the workflow. The collector checks that
signature, and that the note is about this repository, its branch `main` and that workflow.

It doesn't decide whether a result is any good. That's up to `shared.problem_with()`. It keeps no logs, and nothing about
who sent what.

## Setting it up

1. On Cloudflare, open **Workers & Pages**, choose **Create application** and import this repository. Set the root directory
   to `collector`, call it `burnish` as in `wrangler.toml`, and leave everything else alone. From then on, Cloudflare picks up
   every change on `main` by itself.
2. Copy its address, such as `https://burnish.example.workers.dev`.
3. On GitHub, open **Settings > Secrets and variables > Actions > Variables**, and add `COLLECTOR` with that address and
   `/results` after it.
4. Run the Database workflow once. It puts the address in the database, and everyone's Burnish finds it there within a day.
   Until then, the app doesn't ask anyone to share, and the only way to share a result is a form on GitHub.

If the repository gets another number, say because you've copied it, change `REPOSITORY` in `wrangler.toml`.

To turn it off, delete the variable and run the workflow again. Burnish stops sending within a day.

## Testing it

`make test` tests the collector too, without Cloudflare, if you have Node 22.13 or later.
