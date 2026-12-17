// Shortest rotation between two unit hemisphere projections, using the
// convention of dvz_arcball_rotate in Datoviz (src/controller/arcball.c).
export function project(x, y) {
  const r = Math.hypot(x, y);
  return r > 1 ? [x / r, y / r, 0] : [x, y, Math.sqrt(Math.max(0, 1 - r * r))];
}
function unit(q) {
  const n = Math.hypot(...q);
  return q.map((c) => c / n);
}
export function turn([x, y, z], [a, b, c], [i, j, k, w]) {
  let delta = [y * c - z * b, z * a - x * c, x * b - y * a, 1 + x * a + y * b + z * c];
  if (Math.hypot(...delta) < 1e-6) delta = Math.abs(x) < 0.9 ? [0, z, -y, 0] : [-z, 0, x, 0];
  const [u, v, s, t] = unit(delta);
  return unit([
    t * i + w * u + v * k - s * j,
    t * j + w * v + s * i - u * k,
    t * k + w * s + u * j - v * i,
    t * w - u * i - v * j - s * k,
  ]);
}
