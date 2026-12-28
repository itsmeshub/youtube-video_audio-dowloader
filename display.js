/** @param {number} n */
export function duration(n) {
  return n
    ? [Math.floor(n / 3600), Math.floor(n / 60) % 60, Math.floor(n % 60)]
        .slice(n >= 3600 ? 0 : 1)
        .map((x) => String(x).padStart(2, "0"))
        .join(":")
    : "—";
}
export function qualityName(x) {
  const names = {
    4320: "8K",
    2880: "5K",
    2160: "4K",
    1440: "2K (1440p)",
    1080: "Full HD (1080p)",
    720: "HD (720p)",
    480: "SD (480p)",
  };
  return (
    (names[x.height] || x.height + "p") +
    (x.fps ? " · " + Math.round(x.fps) + " FPS" : "")
  );
}
export function qualityGroups(list) {
  const groups = new Map();
  for (const x of list) {
    const key = qualityName(x);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(x);
  }
  return [...groups.values()];
}
export function supports(x, c) {
  return c === "WebM"
    ? ["vp9", "av1"].includes(x.family)
    : c === "MP4"
      ? x.family !== "vp9"
      : true;
}
