// Run only the locally bundled functions, one short-lived process per poll.
const [app, name] = process.argv.slice(2);
if (!["adsb", "ogn"].includes(name)) process.exit(1);
const fn = require(require("node:path").join(app, name + ".cjs"));
const args = new URLSearchParams(require("node:fs").readFileSync(0, "utf8"));
const queryStringParameters = Object.fromEntries(
  ["lat", "lon", "dist", "km"]
    .filter((k) => args.has(k))
    .map((k) => [k, args.get(k)]),
);
fn.handler({ httpMethod: "GET", headers: {}, queryStringParameters })
  .then((result) => {
    if (result.statusCode !== 200) process.exitCode = 1;
    else process.stdout.write(result.body);
  })
  .catch(() => {
    process.exitCode = 1;
  });
