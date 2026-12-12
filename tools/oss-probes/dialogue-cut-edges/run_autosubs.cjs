const fs = require("node:fs");
const { WASI } = require("node:wasi");

async function main() {
  const [wasmPath, inputPath, outputPath, ...args] = process.argv.slice(2);
  const stdin = fs.openSync(inputPath, "r");
  const stdout = fs.openSync(outputPath, "w");
  try {
    const wasi = new WASI({ version: "preview1", args: [wasmPath, ...args], stdin, stdout, returnOnExit: true });
    const module = await WebAssembly.compile(fs.readFileSync(wasmPath));
    const instance = await WebAssembly.instantiate(module, wasi.getImportObject());
    process.exitCode = wasi.start(instance);
  } finally {
    fs.closeSync(stdout);
    fs.closeSync(stdin);
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
