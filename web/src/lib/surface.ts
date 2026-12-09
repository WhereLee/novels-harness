export type SurfaceMode = "reader" | "lab";

/**
 * Reader is the default product surface. The lab surface is opt-in with
 * `?lab=1` so internal knowledge/evaluation tools never leak into a normal
 * reading session.
 */
export function readSurfaceMode(search?: string): SurfaceMode {
  const query =
    search ?? (typeof window === "undefined" ? "" : window.location.search);
  return new URLSearchParams(query).get("lab") === "1" ? "lab" : "reader";
}
