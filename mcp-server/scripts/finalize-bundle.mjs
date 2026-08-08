import { renameSync, rmSync } from "node:fs";

rmSync("dist/main.js", { force: true });
renameSync("dist/main.bundle.js", "dist/main.js");
