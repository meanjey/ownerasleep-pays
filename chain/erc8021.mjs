/**
 * ERC-8021 transaction attribution, Schema 0 (canonical code list).
 *
 * Every transaction this project sends carries the hackathon-issued code
 * so the activity counts. The suffix is appended to the calldata; EVM
 * contracts ignore bytes past their arguments, so execution is unchanged.
 *
 * Layout (parsed backwards from the end of calldata):
 *   [calldata][codes as ASCII, comma-separated][1-byte length of codes]
 *   [1-byte schema id = 0x00][16-byte marker 0x8021 repeated]
 *
 * The code is issued per project at registration time — never invent one.
 * Set ATTRIBUTION_CODE in the environment; the default below is the code
 * issued for this project by the hackathon platform.
 */

export const ATTRIBUTION_CODE =
  process.env.ATTRIBUTION_CODE || "celo_321711289da4";

const MARKER = "80218021802180218021802180218021";

/** Build the data suffix (hex, no 0x) for one or more attribution codes. */
export function attributionSuffix(codes = [ATTRIBUTION_CODE]) {
  const joined = codes.join(",");
  if (!/^[a-z0-9_,-]{1,255}$/.test(joined)) {
    throw new Error(`invalid attribution code(s): ${joined}`);
  }
  const codesHex = Buffer.from(joined, "ascii").toString("hex");
  const lengthByte = Buffer.from([joined.length]).toString("hex");
  return `${codesHex}${lengthByte}00${MARKER}`;
}

/** Append the attribution suffix to existing calldata (0x-prefixed hex). */
export function withAttribution(calldata, codes) {
  if (!calldata.startsWith("0x")) throw new Error("calldata must be 0x hex");
  return calldata + attributionSuffix(codes);
}

/** Extract the codes from tagged calldata, or return null. */
export function parseAttribution(calldata) {
  const hex = calldata.startsWith("0x") ? calldata.slice(2) : calldata;
  if (!hex.endsWith(MARKER)) return null;
  const body = hex.slice(0, -MARKER.length);
  const schemaId = body.slice(-2);
  if (schemaId !== "00") return { schema: parseInt(schemaId, 16), codes: [] };
  const length = parseInt(body.slice(-4, -2), 16);
  const codesHex = body.slice(-4 - length * 2, -4);
  return { schema: 0, codes: Buffer.from(codesHex, "hex").toString("ascii").split(",") };
}

if (process.argv.includes("--selftest")) {
  // Published example (Base builder-code docs): code bc_b7k3p9da.
  const expected =
    "62635f62376b33703964610b0080218021802180218021802180218021";
  const got = attributionSuffix(["bc_b7k3p9da"]);
  if (got !== expected) {
    console.error(`SELFTEST FAIL\n got      ${got}\n expected ${expected}`);
    process.exit(1);
  }
  const roundtrip = parseAttribution("0xdeadbeef" + attributionSuffix());
  if (roundtrip.codes[0] !== ATTRIBUTION_CODE) {
    console.error("SELFTEST FAIL: roundtrip", roundtrip);
    process.exit(1);
  }
  console.log(`erc8021 selftest OK · code=${ATTRIBUTION_CODE} suffix=${attributionSuffix()}`);
}
