// Morten sprite v4: big head with big white eyes, chunky front paws on two big 3D keys,
// body tucked behind the keys. The pupils are drawn by the app so they follow the cursor.
var W = 40, H = 38, OX = 2, OY = 9;
var C = { w: '#FBF8F3', s: '#D9CEC2', t: '#C9803F', T: '#8E4F22', k: '#1E1412', o: '#FFFFFF', p: '#EF7C86', bl: '#F4A7B0',
  g: '#B4B4BB', h: '#E2E2E8', G: '#6E6E76', GD: '#55555C', out: '#2B1D16', stick: '#F4F1EC', red: '#FF4843', redHi: '#FF9A8F', spark: '#F5B83D',
  zz: '#9AA6AE', hot: '#FFD9CC', dot: '#501132', dotOff: '#B9AEB4' };
var EYE = 5, PUPIL = 2;
// top-left of each 5x5 eye white, in final grid coords
var EYES = [[6 + OX, 4 + OY], [15 + OX, 4 + OY]];
function grid() { var g = []; for (var y = 0; y < H; y++) g.push(new Array(W).fill(null)); return g; }
function put(g, x, y, c) { x += OX; y += OY; if (x >= 0 && y >= 0 && x < W && y < H) g[y][x] = c; }
function rect(g, x, y, w, h, c) { for (var j = 0; j < h; j++) for (var i = 0; i < w; i++) put(g, x + i, y + j, c); }
function ell(g, cx, cy, rx, ry, c) { for (var y = Math.floor(cy - ry); y <= Math.ceil(cy + ry); y++) for (var x = Math.floor(cx - rx); x <= Math.ceil(cx + rx); x++) { var a = (x + 0.5 - cx) / rx, b = (y + 0.5 - cy) / ry; if (a * a + b * b <= 1) put(g, x, y, c); } }
function ring(g, col) { var o = g.map(function (r) { return r.slice(); }); for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) { if (g[y][x]) continue; if ((y > 0 && g[y - 1][x]) || (y < H - 1 && g[y + 1][x]) || g[y][x - 1] || g[y][x + 1]) o[y][x] = col; } return o; }
function over(d, s) { for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) if (s[y][x]) d[y][x] = s[y][x]; }
function lay(dst, g) { over(dst, ring(g, C.out)); }

// paw foot bottom row for each pose
var FOOT = { down: 21, up: 17, rest: 19 };

// s: {mode: idle|typing|working|done|alert|sleep, hot, paw: 0|1, t, look: [dx,dy] (0..3) or null}
function drawMorten(s) {
  var m = s.hot ? 'hot' : s.mode, t = s.t || 0, fur = m === 'hot' ? C.hot : C.w;
  var typing = m === 'typing' || m === 'hot';
  var poseL = typing ? (s.paw === 0 ? 'down' : 'up') : (m === 'done' ? 'down' : 'rest');
  var poseR = typing ? (s.paw === 1 ? 'down' : 'up') : (m === 'done' ? 'down' : 'rest');
  var nod = m === 'sleep' ? 1 : 0;
  var out = grid();

  // body behind: rump, hind leg, tail
  var b = grid();
  ell(b, 25, 15, 8.5, 6, fur);
  ell(b, 29, 12, 2.4, 1.6, C.t);
  rect(b, 29, 19, 4, 6, fur); rect(b, 28, 24, 5, 1, fur);
  var wag = (m === 'done' || typing) ? t % 2 : 0;
  rect(b, 32 + wag, 3, 3, 7, fur); rect(b, 32 + wag, 3, 3, 2, C.t);
  lay(out, b);

  // front legs (chunky), with chest between
  var legs = grid();
  rect(legs, 9, 12, 8, 5, fur);
  function leg(x, pose) {
    var foot = FOOT[pose];
    rect(legs, x, 12, 4, foot - 13, fur);
    rect(legs, x - 1, foot - 1, 6, 2, fur);          // big paw
    put(legs, x + 1, foot, C.s); put(legs, x + 3, foot, C.s);   // toes
  }
  leg(6, poseL); leg(16, poseR);
  lay(out, legs);
  [[10, poseL], [15, poseR]].forEach(function (p) { for (var y = 15; y < FOOT[p[1]] - 1; y++) put(out, p[0], y, C.s); });

  // two big 3D keys in front of the body
  var keys = grid();
  function key(x, pose) {
    var w = 13;
    if (pose === 'down') { rect(keys, x, 22, w, 1, C.h); rect(keys, x, 23, w, 1, C.g); rect(keys, x, 24, w, 1, C.G); }
    else { rect(keys, x, 20, w, 1, C.h); rect(keys, x, 21, w, 1, C.g); rect(keys, x, 22, w, 2, C.G); rect(keys, x, 24, w, 1, C.GD); }
  }
  key(1, poseL); key(15, poseR);
  lay(out, keys);
  // paws that sit on a key are drawn over its top edge
  var pw = grid();
  [[6, poseL], [16, poseR]].forEach(function (p) {
    if (p[1] === 'up') return;
    var foot = FOOT[p[1]];
    rect(pw, p[0] - 1, foot - 1, 6, 2, fur); rect(pw, p[0], foot - 2, 4, 1, fur);
    put(pw, p[0] + 1, foot, C.s); put(pw, p[0] + 3, foot, C.s);
  });
  lay(out, pw);

  // head
  var hd = grid(), y0 = nod;
  ell(hd, 12.5, 7 + y0, 10, 7.6, fur);
  [[3, 0, 6], [2, 1, 7], [2, 2, 6], [2, 3, 5], [2, 4, 3]].forEach(function (r) { for (var x = r[0]; x < r[0] + r[2]; x++) { var c = r[1] <= 1 ? C.T : C.t; put(hd, x, r[1] - 1 + y0, c); put(hd, 24 - x, r[1] - 1 + y0, c); } });
  ell(hd, 8.5, 6.5 + y0, 4.4, 4.2, C.t); ell(hd, 17.5, 6.5 + y0, 4.4, 4.2, C.t);
  rect(hd, 12, 0 + y0, 2, 9, fur);
  var blink = (m === 'idle' || m === 'typing' || m === 'working' || m === 'alert') && t > 0 && t % 36 < 2;
  EYES.forEach(function (e, i) {
    var x = e[0] - OX, y = e[1] - OY + y0;
    if (m === 'sleep' || blink) { rect(hd, x, y + 3, 5, 1, C.k); put(hd, x - 1, y + 2, C.k); put(hd, x + 5, y + 2, C.k); }
    else if (m === 'done') { put(hd, x, y + 3, C.k); put(hd, x + 1, y + 2, C.k); put(hd, x + 2, y + 1, C.k); put(hd, x + 3, y + 2, C.k); put(hd, x + 4, y + 3, C.k); }
    else if (m === 'hot') { var a = i === 0 ? x : x + 4, d = i === 0 ? 1 : -1; put(hd, a, y, C.k); put(hd, a + d, y + 1, C.k); put(hd, a + 2 * d, y + 2, C.k); put(hd, a + d, y + 3, C.k); put(hd, a, y + 4, C.k); }
    else {
      rect(hd, x, y, 5, 5, C.o);
      put(hd, x, y, C.t); put(hd, x + 4, y, C.t); put(hd, x, y + 4, C.t); put(hd, x + 4, y + 4, C.t);  // round it
      if (s.look) rect(hd, x + s.look[0], y + s.look[1], 2, 2, C.k);
    }
  });
  rect(hd, 11, 11 + y0, 3, 1, C.k); put(hd, 12, 12 + y0, C.k);
  if (m === 'done' || m === 'hot') { rect(hd, 11, 13 + y0, 3, 1, C.k); put(hd, 12, 14 + y0, C.p); }
  else if (m === 'alert') { put(hd, 12, 13 + y0, C.k); put(hd, 12, 14 + y0, C.k); }
  else if (m !== 'sleep') { put(hd, 11, 13 + y0, C.k); put(hd, 13, 13 + y0, C.k); }
  var bl = m === 'hot' || m === 'done' ? C.p : C.bl;
  rect(hd, 3, 11 + y0, 2, 1, bl); rect(hd, 20, 11 + y0, 2, 1, bl);
  lay(out, hd);
  return out;
}
function overlay(g, s) {
  var m = s.hot ? 'hot' : s.mode, t = s.t || 0;
  function bubble() { var wb = grid(); rect(wb, 23, -4, 12, 6, C.o); rect(wb, 24, -5, 10, 1, C.o); rect(wb, 24, 2, 10, 1, C.o); put(wb, 24, 3, C.o); over(g, ring(wb, C.out)); }
  if (m === 'alert') { bubble(); rect(g, 28, -4, 2, 4, C.red); rect(g, 28, 1, 2, 1, C.red); }
  else if (m === 'working') { bubble(); [25, 28, 31].forEach(function (x, i) { var up = Math.floor((t % 6) / 2) === i; rect(g, x, up ? -3 : -2, 2, 2, up ? C.dot : C.dotOff); }); }
  else if (m === 'sleep') { var f = Math.floor(t / 4) % 2; [[24, 1 - f], [28, -3 - f]].forEach(function (p) { rect(g, p[0], p[1] + 1, 3, 1, C.zz); put(g, p[0] + 1, p[1] + 2, C.zz); rect(g, p[0], p[1] + 3, 3, 1, C.zz); }); }
  else if (m === 'done' && t % 4 < 2) { [[0, 2], [25, -2], [36, 8]].forEach(function (p) { put(g, p[0], p[1], C.spark); put(g, p[0] - 1, p[1], C.spark); put(g, p[0] + 1, p[1], C.spark); put(g, p[0], p[1] - 1, C.spark); put(g, p[0], p[1] + 1, C.spark); }); }
  if (m === 'hot') {
    [[5, -2], [13, -3]].forEach(function (p, i) { put(g, p[0] + ((t + i) % 2), p[1] + ((t + i) % 2), C.zz); });
    // big shaking "!!" beside his head, sticker-outlined
    var ex = grid(), j = t % 2;
    [[25, j], [31, 1 - j]].forEach(function (p) {
      rect(ex, p[0], p[1] - 8, 4, 7, C.red);      // bar
      rect(ex, p[0], p[1] + 0, 4, 3, C.red);      // dot
      rect(ex, p[0], p[1] - 8, 1, 6, C.redHi);    // highlight
    });
    over(g, ring(ex, C.out));
  }
  return g;
}
function render(s) {
  var g = overlay(ring(drawMorten(s), C.stick), s);
  if (s.mode === 'done' && Math.floor((s.t || 0) / 2) % 2 === 0) { g = g.slice(2).concat([new Array(W).fill(null), new Array(W).fill(null)]); }
  return g;
}
if (typeof module !== 'undefined') module.exports = { render: render, W: W, H: H, EYES: EYES, EYE: EYE, PUPIL: PUPIL };
