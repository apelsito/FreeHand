const { spawnSync } = require("node:child_process");

const builder = require.resolve("electron-builder/cli.js");
const args = [builder, "--config", "scripts/windows-builder.cjs", "--win", "--x64", "--publish", "never"];
// Compress the bundled Git and Electron trees without the default 7-Zip level 9 build cost.
const env = { ...process.env, ELECTRON_BUILDER_COMPRESSION_LEVEL: "3" };
const result = spawnSync(process.execPath, args, { stdio: "inherit", env });
if (result.error) console.error(result.error.message);
process.exit(result.status ?? 1);
