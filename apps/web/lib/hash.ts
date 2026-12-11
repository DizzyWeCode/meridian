// Client-side SHA-256 hashing via WebCrypto (used for observation source_hash
// and local evidence file hashing). Runs entirely in the browser: for evidence
// registration only the digest is ever sent to the API — file bytes stay local.

/** JSON.stringify with stable key order so the same payload always hashes alike. */
export function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  const record = value as Record<string, unknown>;
  const keys = Object.keys(record).sort();
  const parts = keys.map((key) => `${JSON.stringify(key)}:${canonicalJson(record[key])}`);
  return `{${parts.join(",")}}`;
}

function toHex(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let hex = "";
  for (const byte of bytes) hex += byte.toString(16).padStart(2, "0");
  return hex;
}

/** SHA-256 (lowercase hex) of a UTF-8 string. */
export async function sha256Hex(text: string): Promise<string> {
  const data = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", data);
  return toHex(digest);
}

/** SHA-256 of the canonical JSON encoding of an arbitrary payload. */
export async function sha256Json(value: unknown): Promise<string> {
  return sha256Hex(canonicalJson(value));
}

/** SHA-256 of a local file's bytes. The bytes never leave the browser. */
export async function sha256File(file: File): Promise<string> {
  const buffer = await file.arrayBuffer();
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return toHex(digest);
}
