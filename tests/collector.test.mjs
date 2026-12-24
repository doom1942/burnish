// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

// The collector, without Cloudflare: node --test tests/collector.test.mjs
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { beforeEach, test } from "node:test";
import * as worker from "../collector/worker.js";

const LONGEST = 16_000, WAITING = 20_000, AN_HOUR = 40, AT_ONCE = 200;       // as in worker.js, which may not export them

const HOW = { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, HERE = "https://burnish.example.workers.dev";
const keys = await crypto.subtle.generateKey({ ...HOW, modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]) }, true, ["sign", "verify"]);
const known = { keys: [{ ...(await crypto.subtle.exportKey("jwk", keys.publicKey)), kid: "one" }] };
const packed = (what) => Buffer.from(typeof what === "string" ? what : JSON.stringify(what)).toString("base64url");
let env, file;

globalThis.fetch = async (address) => {
    assert.equal(address, "https://token.actions.githubusercontent.com/.well-known/jwks");
    return Response.json(known);
};

/** The part of a Durable Object that the inbox uses. */
beforeEach(() => {
    file = new DatabaseSync(":memory:");
    const sql = { exec: (text, ...values) => {
        const rows = /^SELECT/.test(text) ? file.prepare(text).all(...values) : (file.prepare(text).run(...values), []);
        return { toArray: () => rows };
    } };
    const inbox = new worker.Inbox({ storage: { sql } });
    env = { REPOSITORY: "42", INBOX: { idFromName: (name) => name, get: () => inbox } };
});

const ask = (method, path = "/results", body = undefined, headers = {}) =>
    worker.default.fetch(new Request(HERE + path, { method, body: typeof body === "object" ? JSON.stringify(body) : body, headers }), env);

/** What GitHub says about a run of the workflow. */
async function note(changes = {}, about = { alg: "RS256", kid: "one" }) {
    const now = Math.floor(Date.now() / 1000);
    const claims = { iss: "https://token.actions.githubusercontent.com", aud: "burnish-collector", exp: now + 300, nbf: now - 10,
        repository_id: "42", ref: "refs/heads/main",
        job_workflow_ref: "doom1942/pitglyph/.github/workflows/database.yml@refs/heads/main", ...changes };
    const text = `${packed(about)}.${packed(claims)}`;
    const signed = await crypto.subtle.sign(HOW.name, keys.privateKey, new TextEncoder().encode(text));
    return { Authorization: `Bearer ${text}.${Buffer.from(signed).toString("base64url")}` };
}

test("a result waits until the workflow has fetched it", async () => {
    for (const n of [1, 2, 3]) assert.equal((await ask("POST", "/results", { test: "disc", n })).status, 202);
    const mine = await note();
    const first = await (await ask("GET", "/results?after=0", undefined, mine)).json();
    assert.deepEqual(first, { results: [1, 2, 3].map((n) => ({ n, data: { test: "disc", n } })), more: false });
    assert.equal((await ask("DELETE", "/results?until=2", undefined, mine)).status, 200);
    const rest = await (await ask("GET", "/results", undefined, mine)).json();
    assert.deepEqual(rest.results.map((r) => r.n), [3]);
    // a number is never used again, so that nothing is taken twice
    await ask("DELETE", "/results?until=3", undefined, mine);
    await ask("POST", "/results", { test: "tune" });
    assert.equal((await (await ask("GET", "/results?after=3", undefined, mine)).json()).results[0].n, 4);
});

test("many of them come in parts", async () => {
    const count = AT_ONCE + 30, mine = await note();
    for (let n = 0; n < count; n++) await ask("POST", "/results", { test: "disc", n }, { "CF-Connecting-IP": `192.0.2.${n}` });
    const first = await (await ask("GET", "/results?after=0", undefined, mine)).json();
    assert.deepEqual([first.results.length, first.more], [AT_ONCE, true]);
    const rest = await (await ask("GET", `/results?after=${AT_ONCE}`, undefined, mine)).json();
    assert.deepEqual([rest.results.length, rest.more, rest.results.at(-1)], [30, false, { n: count, data: { test: "disc", n: count - 1 } }]);
});

test("it only holds so many", async () => {
    assert.equal((await ask("POST", "/results", { test: "disc" })).status, 202);
    file.exec(`INSERT INTO results (n, data) VALUES (${WAITING}, '{}')`);
    assert.equal((await ask("POST", "/results", { test: "disc" })).status, 503);
    await ask("DELETE", "/results?until=1", undefined, await note());
    assert.equal((await ask("POST", "/results", { test: "disc" })).status, 202);
});

test("Cloudflare takes it", () => {
    assert.deepEqual(Object.keys(worker).sort(), ["Inbox", "default"]);
});

test("only the workflow can look and delete", async () => {
    await ask("POST", "/results", { test: "disc" });
    const wrong = [{}, { Authorization: "Bearer a.b.c" }, await note({ repository_id: "43" }), await note({ ref: "refs/heads/other" }),
        await note({ aud: "someone else" }), await note({ exp: 1 }), await note({ nbf: 9e9 }), await note({ iss: "https://example.com" }),
        await note({ job_workflow_ref: "doom1942/pitglyph/.github/workflows/ci.yml@refs/heads/main" }),
        await note({}, { alg: "none", kid: "one" }), await note({}, { alg: "RS256", kid: "two" })];
    const changed = (await note()).Authorization.split(".");
    changed[1] = packed({ ...JSON.parse(Buffer.from(changed[1], "base64url")), extra: 1 });
    wrong.push({ Authorization: changed.join(".") });
    for (const headers of wrong) {
        for (const method of ["GET", "DELETE"]) assert.equal((await ask(method, "/results?until=9", undefined, headers)).status, 403);
    }
    assert.equal((await (await ask("GET", "/results", undefined, await note())).json()).results.length, 1);
});

test("what is no result is not kept", async () => {
    for (const [body, status] of [["", 400], ["[]", 400], ["null", 400], ["{", 400], ['"disc"', 400], ['{"test":"other"}', 400],
        ['{"test":["disc"]}', 400], [JSON.stringify({ test: "disc", more: "x".repeat(LONGEST) }), 413]]) {
        const answer = await ask("POST", "/results", body);
        assert.equal(answer.status, status, body.slice(0, 40));
        assert.equal(typeof (await answer.json()).error, "string");
    }
    assert.deepEqual((await (await ask("GET", "/results", undefined, await note())).json()).results, []);
    assert.equal((await ask("PUT", "/results", "{}")).status, 405);
    assert.equal((await ask("POST", "/other", "{}")).status, 404);
    assert.equal((await ask("GET", "/")).status, 302);
});

test("one address can only send so much in an hour", async () => {
    const from = (address) => ask("POST", "/results", { test: "disc" }, { "CF-Connecting-IP": address });
    for (let n = 0; n < AN_HOUR; n++) assert.equal((await from("192.0.2.1")).status, 202);
    assert.equal((await from("192.0.2.1")).status, 429);
    assert.equal((await from("192.0.2.2")).status, 202);
});
