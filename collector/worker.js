// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

/*
 * The collector: takes in what Burnish finds out about drives and discs, and holds it until the Database workflow on
 * GitHub has fetched it. GitHub itself takes nothing from people without an account, and a key hidden in the app would
 * be found.
 *
 *   POST /results                  one result, from anyone
 *   GET /results?after=N           those that wait, for the workflow
 *   DELETE /results?until=N        and what it has fetched is deleted
 *
 * It does not decide what is a good result. shared.py does, once the workflow has fetched it. Nothing here says who
 * sent something: addresses are only counted, in memory, for an hour.
 */

export const LONGEST = 16_000;          // bytes of one result. The longest real ones have about 4,000
export const WAITING = 20_000;          // results that can wait
export const AN_HOUR = 40;              // results from one address in an hour
const AT_ONCE = 500;                    // that the workflow gets in one go
const TESTS = new Set(["disc", "tune", "warmth", "check"]);
const GITHUB = "https://token.actions.githubusercontent.com";
const FOR = "burnish-collector";

const say = (status, what) => Response.json(what, { status, headers: { "cache-control": "no-store" } });

export default {
    async fetch(request, env) {
        const place = new URL(request.url).pathname;
        if (place === "/") return Response.redirect("https://github.com/doom1942/pitglyph/blob/main/docs/database.md");
        if (place !== "/results") return say(404, { error: "there is nothing here" });
        if (!["POST", "GET", "DELETE"].includes(request.method)) return say(405, { error: "this is not possible here" });
        if (request.method !== "POST" && !(await isFromTheWorkflow(request, env))) return say(403, { error: "only the workflow can do that" });
        return env.INBOX.get(env.INBOX.idFromName("inbox")).fetch(request);
    },
};

/** Holds the results. There is one of these, so nothing is counted twice. */
export class Inbox {
    constructor(state) {
        this.sql = state.storage.sql;
        this.sql.exec("CREATE TABLE IF NOT EXISTS results (n INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL)");
        this.seen = new Map();          // how many came from an address in this hour
        this.hour = 0;
    }

    async fetch(request) {
        const asked = new URL(request.url).searchParams;
        if (request.method === "GET") {
            const after = Number(asked.get("after")) || 0;
            const rows = this.sql.exec("SELECT n, data FROM results WHERE n > ? ORDER BY n LIMIT ?", after, AT_ONCE).toArray();
            return say(200, { results: rows.map((row) => ({ n: row.n, data: JSON.parse(row.data) })), more: rows.length === AT_ONCE });
        }
        if (request.method === "DELETE") {
            this.sql.exec("DELETE FROM results WHERE n <= ?", Number(asked.get("until")) || 0);
            return say(200, {});
        }
        const problem = await this.take(request);
        return problem ? say(...problem) : say(202, {});
    }

    /** Keeps what was sent. Returns what is wrong with it otherwise, as [status, {error}]. */
    async take(request) {
        if (this.isTooOften(request.headers.get("CF-Connecting-IP") ?? "")) return [429, { error: "too many results, try again later" }];
        const text = await atMost(request, LONGEST);
        if (text === null) return [413, { error: "this is too long" }];
        let data;
        try {
            data = JSON.parse(text);
        } catch {
            return [400, { error: "this is not a result" }];
        }
        if (typeof data !== "object" || !TESTS.has(data?.test)) return [400, { error: "this is not a result" }];
        const [{ waiting }] = this.sql.exec("SELECT COUNT(*) AS waiting FROM results").toArray();
        if (waiting >= WAITING) return [503, { error: "too many results are waiting, try again later" }];
        this.sql.exec("INSERT INTO results (data) VALUES (?)", JSON.stringify(data));
        return null;
    }

    isTooOften(address) {
        const hour = Math.floor(Date.now() / 3_600_000);
        if (hour !== this.hour) {
            this.hour = hour;
            this.seen.clear();
        }
        const count = (this.seen.get(address) ?? 0) + 1;
        this.seen.set(address, count);
        return count > AN_HOUR;
    }
}

/** The body as text, or null if it is longer than this. */
async function atMost(request, bytes) {
    const parts = [];
    let length = 0;
    for await (const part of request.body ?? []) {
        length += part.byteLength;
        if (length > bytes) return null;
        parts.push(part);
    }
    return new TextDecoder().decode(await new Blob(parts).arrayBuffer());
}

const unpacked = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const read = (text) => JSON.parse(new TextDecoder().decode(unpacked(text)));

/**
 * GitHub gives every run of a workflow a signed note that says which one it is. So nobody has to look after a password
 * for it. The repository goes by its number, because its name can change.
 */
export async function isFromTheWorkflow(request, env) {
    const parts = (request.headers.get("Authorization") ?? "").replace(/^Bearer /, "").split(".");
    if (parts.length !== 3) return false;
    try {
        const [about, claims] = [read(parts[0]), read(parts[1])], now = Date.now() / 1000;
        const isRight = about.alg === "RS256" && claims.iss === GITHUB && claims.aud === FOR && claims.exp > now && claims.nbf < now + 60
            && claims.repository_id === env.REPOSITORY && claims.ref === "refs/heads/main"
            && String(claims.job_workflow_ref).includes("/.github/workflows/database.yml@");
        if (!isRight) return false;
        const known = await (await fetch(`${GITHUB}/.well-known/jwks`)).json();
        const key = known.keys.find((k) => k.kid === about.kid);
        if (!key) return false;
        const how = { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" };
        const secret = await crypto.subtle.importKey("jwk", { kty: key.kty, n: key.n, e: key.e }, how, false, ["verify"]);
        return await crypto.subtle.verify(how.name, secret, unpacked(parts[2]), new TextEncoder().encode(`${parts[0]}.${parts[1]}`));
    } catch {
        return false;
    }
}
