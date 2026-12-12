import { request } from "../web/node_modules/playwright/index.mjs";
import fs from "node:fs";
import assert from "node:assert/strict";
const client = await request.newContext({
  baseURL: "http://127.0.0.1:3000/api/",
  extraHTTPHeaders: { "x-quantein": "1" },
});
async function post(path, data) {
  const r = await client.post(path, { data, timeout: 60000 });
  if (!r.ok())
    throw Error(path + " " + r.status() + " " + (await r.text()).slice(0, 230));
  return r.json();
}
try {
  const { project } = await post("session", {});
  assert.ok(project);
  const { id } = await post("projects", {
    name: "Public API integration check",
  });
  const assets = {};
  for (const [db, query, code] of [
    ["rcsb", "181L", "181L"],
    ["uniprot", "P00720", "P00720"],
    ["pubchem", "benzene", "241"],
    ["chembl", "aspirin", "CHEMBL25"],
  ]) {
    try {
      const hits = await post("search", { db, query, authorized: true });
      assert.ok(hits.length);
      console.log(db, hits[0]);
    } catch (e) {
      console.error(db, e.message);
      process.exitCode = 1;
    }
    try {
      const p = await post("projects/" + id + "/retrieve", {
        db,
        query: code,
        authorized: true,
      });
      const a = p.assets.at(-1);
      console.log(
        db,
        "retrieved",
        a.code,
        a.name.slice(0, 36),
        a.atoms,
        a.activities?.length,
        a.pdb?.length,
        a.ready,
      );
      assert.equal(a.code, code);
      assets[db] = a;
    } catch (e) {
      console.error(db, e.message);
      process.exitCode = 1;
    }
  }
  // Compare only coordinate records. The archived text has normalized whitespace.
  for (const code of ["3PTB", "4W53"]) {
    const latest = await post("projects/" + id + "/retrieve", {
      db: "rcsb",
      query: code,
      authorized: true,
    });
    const a = latest.assets.at(-1);
    const data = await client.get("projects/" + id + "/files/" + a.sha);
    assert.ok(data.ok());
    const atoms = (text) =>
      text
        .split(/\r?\n/)
        .filter((line) => /^(ATOM  |HETATM)/.test(line))
        .map((line) => line.trimEnd());
    assert.deepEqual(
      atoms(await data.text()),
      atoms(fs.readFileSync("tests/data/" + code + ".pdb", "utf8")),
    );
    console.log("Verified experimental coordinates", code, a.atoms);
  }
  if (assets.rcsb && assets.pubchem) {
    const root = "projects/" + id;
    const protein = assets.rcsb.id,
      ligands = [assets.pubchem.id];
    const plan = {
      protein,
      ligands,
      center: [26.911, 6.126, 4.179],
      engines: ["afvs", "rigid"],
      modes: 3,
      effort: 2,
      seed: 41,
      prep: "meeko",
    };
    const agent = await post(root + "/agent", {
      protein,
      ligands,
      text: "Dock with both engines",
      center: plan.center,
    });
    assert.equal(agent.history.at(-1).action, "dock");
    let run = await post(root + "/jobs", { approved: true, plan });
    for (let i = 0; i < 120 && ["queued", "running"].includes(run.state); i++) {
      await new Promise((r) => setTimeout(r, 750));
      run = await (await client.get(root)).json();
    }
    const job = run.jobs[0];
    console.log(job.logs);
    assert.equal(run.state, "complete");
    assert.equal(job.comparisons.length, 1);
    assert.ok(job.results.every((r) => r.poses[0].validation.sanitization));
    console.log(
      "Direct RCSB x PubChem",
      job.results.map((r) => [r.engine, r.poses[0].score, r.unit]),
    );
  }
} finally {
  await client.dispose();
}
