export function bytes(n) {
  if (!Number.isFinite(n)) return "—";
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(1)} GB`;
}
export function duration(n) {
  if (n == null) return "—";
  return [Math.floor(n / 3600), Math.floor(n / 60) % 60, Math.floor(n) % 60]
    .map((x) => String(x).padStart(2, "0"))
    .join(":");
}
export function validateFile(file, limit) {
  if (!/\.(mp4|mkv|mov)$/i.test(file.name))
    return "Seleciona um ficheiro MP4, MKV ou MOV.";
  if (!file.size) return "O ficheiro está vazio.";
  if (file.size > limit)
    return `O ficheiro excede o limite de ${bytes(limit)}.`;
  return null;
}
