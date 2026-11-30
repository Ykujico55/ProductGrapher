// Verify the archived multi-warehouse project using its original DeepSeek groups and source.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE || "playwright");

const root = path.resolve(__dirname, "..");
const returns = "method:dispatchdesk/store.py:Desk.return_goods";

function exportFixture(output) {
  const program = `
import sys
from pathlib import Path
from how2trust.claim_drift import SNAPSHOT_FIELDS
from how2trust.collaboration import collaboration_graph
from how2trust.execution_order import execution_order
from how2trust.outputs import export_data
from how2trust.project import digest, source_tree
from how2trust.semantics import validate_semantics
from how2trust.source_roles import source_role
from how2trust.web import standalone

archive = Path("audit/fulfillment-deepseek-improved")
graph = export_data((archive / "architecture.html").read_text(encoding="utf-8"))
assert digest({k: graph[k] for k in SNAPSHOT_FIELDS}) == graph["snapshot"]
sources = Path("audit/terra-fulfillment/project")
assert all((sources / f).read_text(encoding="utf-8-sig").splitlines() == text.splitlines()
           for f, text in graph["files"].items())
nodes = {n["id"]: n for n in graph["nodes"]}
graph["fileRoles"] = {f: source_role(f) for f in graph["files"]}
graph["sourceTree"] = source_tree(graph["tree"], nodes, graph["fileRoles"])
graph["executionOrder"] = execution_order(graph)
guide = graph.pop("semantics")
graph["semantics"] = validate_semantics(graph, guide)
graph["collaboration"] = collaboration_graph(graph, guide)
Path(sys.argv[1]).write_bytes(standalone(graph))
`;
  execFileSync(process.env.PYTHON || "python", ["-B", "-X", "utf8", "-c", program, output],
    {cwd:root, windowsHide:true});
}

async function run() {
  const keep = !!process.argv[2];
  const folder = keep ? path.resolve(process.argv[2]) : fs.mkdtempSync(path.join(os.tmpdir(), "business-flow-"));
  fs.mkdirSync(folder, {recursive:true});
  const output = path.join(folder, "fulfillment.html");
  let browser;
  try {
    exportFixture(output);
    browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || "chrome", headless:true});
    const page = await browser.newPage({viewport:{width:1600,height:1000}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const url = pathToFileURL(output).href;
    await page.goto(url + "#view=business");
    const toggle = page.locator("#business-flow-toggle");
    await toggle.click();
    const board = page.locator("#business-flow");
    const picker = page.locator("#flow-start");
    const option = await picker.locator("option").evaluateAll(options =>
      options.find(o => o.textContent.includes("return →"))?.value);
    assert.ok(option, "The CLI return entry must be selectable on the production business diagram");
    await picker.selectOption(option);
    await board.locator(".flow-entry").click();
    assert.match(await page.locator("#inspect-content .flow-evidence .proof[open]").first().innerText(),
      /desk\.return_goods\(/);
    const step = (line, kind="call") => board.locator(`.flow-step[data-line="${line}"][data-kind="${kind}"]`);
    for (const [line, title] of [[162,"订单读取"],[186,"等待订单重试"],[187,"订单处理"]]) {
      assert.ok((await step(line).innerText()).includes(title), `line ${line} should reach ${title}`);
    }
    const calls = await board.locator('.flow-step[data-kind="call"]').evaluateAll(items => items.map(i => Number(i.dataset.line)));
    assert.ok(calls.indexOf(162) < calls.indexOf(186) && calls.indexOf(186) < calls.indexOf(187));
    const guarded = step(185, "if").locator("..").locator(".flow-branch");
    assert.match(await step(185, "if").innerText(), /quality\s*==\s*["']sellable["']/);
    assert.equal(await guarded.locator('[data-line="186"][data-kind="call"]').count(), 1);
    assert.equal(await guarded.locator('[data-line="187"][data-kind="call"]').count(), 0);
    await step(186).click();
    const evidence = page.locator("#inspect-content .flow-evidence");
    assert.match(await evidence.locator(".proof[open]").first().innerText(), /self\.retry\(\)/);
    if (keep) await page.screenshot({path:path.join(folder,"return-flow.png")});
    await page.locator("#flow-enter").click();
    assert.match(await step(91).innerText(), /订单处理/);
    assert.match(await board.innerText(), /循环|每个|每行|每次/);
    await page.locator("#flow-back").click();
    assert.equal(await step(186).count(), 1);
    await toggle.click();
    assert.equal(await board.isVisible(), false);
    await page.goto(url + "#" + new URLSearchParams({view:"business-flow",node:returns}));
    await board.waitFor();
    assert.equal(await step(186).count(), 1);
    await page.goto(url + "#view=collaboration");
    await toggle.click();
    assert.match(await toggle.innerText(), /返回协作图/);
    await toggle.click();
    assert.equal(await board.isVisible(), false);
    assert.deepEqual(errors, []);
    console.log("Verified return entry, ordered business groups, sellable guard, source, retry loop, drilldown, return and link.");
  } finally {
    if (browser) await browser.close();
    if (!keep) fs.rmSync(folder, {recursive:true,force:true});
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
